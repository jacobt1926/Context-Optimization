"""Audit R8 and R9a comparisons against the paired schedule and SQLite without making model requests."""
import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from analysis.experiment_01 import intervals
from analysis.experiment_07 import observation_load
from benchmarks import validation as v
from benchmarks.__main__ import PROTOCOL_R8, PROTOCOL_R9A, schedule
from benchmarks.report import aggregate, compare, summarize
from metrics import calculate_cost


PROTOCOL_R9AV = PROTOCOL_R9A.with_name("phase_a_r9av.json")


VALIDATIONS = {"r9av": PROTOCOL_R9A.with_name("phase_a_r9av_v2.json"),
               "r9ah": PROTOCOL_R9A.with_name("phase_a_r9ah.json")}


def dataset(suite):
    if suite == "r9ah":
        from benchmarks import heldout
        return heldout
    return v


def paired_plan(suite, repeats, seed):
    if suite in VALIDATIONS:
        # Preserve the original within-stratum order and replace only the control.
        return [(rep, case, "baseline" if arm == "r8" else arm)
                for rep, case, arm in schedule(dataset(suite).ALL, repeats, "r9a", seed)]
    return list(schedule(v.ALL, repeats, suite, seed))


def audit(directory):
    report = json.loads((directory / "report.json").read_text(encoding="utf-8"))
    return verify(directory, report)


def verify(directory, report, *, checkpoint=False):
    """Only the resume preflight accepts a stopped connection failure."""
    cfg, rows = report["config"], report["tasks"]
    suite = cfg["suite"]
    protocol = {"r8": PROTOCOL_R8, "r9a": PROTOCOL_R9A, **VALIDATIONS}.get(suite)
    # Keep the signed-off development reports bound to their original code fingerprint.
    if suite == "r9av" and cfg.get("protocol") == "phase_a_r9av":
        protocol = PROTOCOL_R9AV
    if protocol is None:
        raise ValueError("Unknown paired suite")
    lock = json.loads(protocol.read_text(encoding="utf-8"))
    arms = lock["strategies"]
    live = cfg["mode"] == "live"
    plan = paired_plan(suite, lock["repeats"], lock["seed"])
    required = {k: lock[k] for k in ("sdk", "runner_sha256", "seed", "repeats", "selector", "repositories",
                                    "max_calls", "max_turns", "timeout_seconds", "max_retries",
                                    "min_bytes", "max_outline_bytes")}
    required.update(suite=suite, strategy=suite, protocol=lock["id"], read_threshold=lock["threshold"],
                    packages={k: list(val) for k, val in dataset(suite).PACKAGES.items()},
                    planned=len(plan), order=[[rep, case.name, arm] for rep, case, arm in plan],
                    model=lock["model"] if live else "scripted-replay", offline_search_memoized=not live and suite != "r9ah",
                    stop_after_attempt_usd=lock["stop_after_attempt_usd"] if live else None,
                    pricing_usd_per_million=lock["pricing_usd_per_million"] if live else None)
    if suite in VALIDATIONS:
        required["validation_sha256"] = lock["validation_sha256"]
        if arms != ["baseline", "r9a"]:
            raise ValueError("Unexpected validation arms")
    if suite == "r9ah":
        data = dataset(suite)
        required.update(revision=data.SUITE.revision, files=data.SUITE.files,
                        replay_batch_size=None if live else 1)
    if cfg["mode"] not in ("live", "offline") or any(cfg[k] != val for k, val in required.items()):
        raise ValueError("Frozen run settings or schedule mismatch")
    if checkpoint:
        if (not live or suite not in ("r9a", *VALIDATIONS) or not 0 < len(rows) <= len(plan)
                or rows[-1]["status"] not in ("api_error", "timeout")
                or report.get("stop_reason") not in ("APIConnectionError", "APITimeoutError", "TimeoutError")
                or rows[-1]["error_type"] != report["stop_reason"]):
            raise ValueError("Expected a stopped live R9a connection or timeout checkpoint")
    elif report.get("stop_reason") or len(rows) != len(plan):
        raise ValueError(f"Expected a complete frozen {suite} run")
    range_stats = Counter()
    with closing(sqlite3.connect((directory / "runs.db").resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        if (db.execute("PRAGMA quick_check").fetchone()[0] != "ok"
                or db.execute("PRAGMA foreign_key_check").fetchone()
                or db.execute("SELECT count(*) FROM tasks").fetchone()[0] != len(rows)):
            raise ValueError("Invalid database or task count")
        if live:
            for turn in db.execute("SELECT * FROM turns"):
                if (turn["ordinary_input_tokens"] != turn["input_tokens"] - turn["cached_tokens"] - turn["cache_write_tokens"]
                        or turn["total_cost"] != calculate_cost(dict(turn))["total_cost"]):
                    raise ValueError("Incorrect turn pricing")
        for i, ((rep, case, arm), row) in enumerate(zip(plan, rows)):
            expected = summarize(db, i + 1)
            failed = checkpoint and i == len(rows) - 1
            if failed:
                # The runner withholds the attempt total even for priced earlier turns.
                expected["total_cost"] = None
                if row["uncached_cost"] is not None or row["success"] is not None:
                    raise ValueError("Unexpected cost or score on failed request")
            elif row["status"] not in ("completed", "turn_limit", "tool_limit", "incomplete"):
                raise ValueError(f"Unexpected status at task {i+1}")
            if (expected["strategy"], expected["prompt"], expected["model"]) != (arm, case.prompt, cfg["model"]):
                raise ValueError(f"Task {i+1}: wrong SQLite schedule")
            expected.update(repetition=rep, case=case.name, strategy=arm, group=case.group,
                            repository=case.name.split("/")[0], position=i % 2 + 1, prompt=case.prompt,
                            model=cfg["model"], recovery_reads=v.recoveries(db, row))
            events = row["selections"]
            calls = [c for c in expected["tool_calls"] if c["tool_name"] == "read_file" and c["status"] == "executed"]
            if arm == "baseline":
                # No selections, compact search, or modified output of any kind.
                if events or any(c["formatted_bytes"] != c["observation_bytes"]
                                 for c in expected["tool_calls"]):
                    raise ValueError(f"Task {i+1}: baseline output was modified")
                calls = []
            if [c["call_id"] for c in calls] != [s["call_id"] for s in events]:
                raise ValueError(f"Task {i+1}: inconsistent read log")
            counts = Counter(s["reason"] for s in events)
            if suite in ("r9a", *VALIDATIONS):
                arguments = dict(db.execute("""SELECT call_id, arguments FROM tool_calls JOIN turns USING(turn_id)
                    WHERE task_id=? AND tool_name='read_file' AND status='executed'""", (i+1,)))
                for event, call in zip(events, calls):
                    args = json.loads(arguments[event["call_id"]])
                    direct = event["reason"] in ("range", "range-full", "invalid-range")
                    if direct != ("start_line" in args or "end_line" in args):
                        raise ValueError(f"Task {i+1}: inconsistent range log")
                    if direct:
                        if (arm != "r9a" or "symbol" in args or type(args.get("start_line")) is not int
                                or type(args.get("end_line")) is not int
                                or not 1 <= args["start_line"] <= args["end_line"]):
                            raise ValueError(f"Task {i+1}: invalid dispatched range")
                        range_stats[event["reason"]] += 1
                        range_stats["remaining_turns_" + str(lock["max_turns"] - call["turn_number"])] += 1
                if not live:
                    wanted = len(case.reads) if arm == "r9a" and rep == 1 else 0
                    if counts["invalid-range"] or counts["range"] + counts["range-full"] != wanted:
                        raise ValueError(f"Task {i+1}: unexpected range count")
            expected.update(outlines=counts["outline"], sections=counts["section"],
                            outline_full_reads=counts["outline-full"], invalid_sections=counts["invalid-section"])
            if (any(row[k] != val for k, val in expected.items()) or row["hidden_on_arrival"]
                    or row["masked_requests"] or (arm == "r6b" and row["outlines"])):
                raise ValueError(f"Task {i+1}: schedule, context or trace mismatch")
            if failed:
                continue
            if live:
                rates = lock["pricing_usd_per_million"]
                cost = (row["input_tokens"] * rates["ordinary input"] + row["output_tokens"] * rates["output"]) / 1e6
                if (row["served_model"] not in (None, cfg["model"]) or row["total_cost"] is None
                        or row["uncached_cost"] != cost or row["success"] != (
                            int(case.grade(row["answer"])) if row["status"] == "completed" else None)):
                    raise ValueError(f"Task {i+1}: model, price or grade mismatch")
            elif (row["scenario"] != lock["offline_scenarios"][rep-1] or row["status"] != "completed"
                  or row["success"] is not None or row["calls_error"] or row["invalid_sections"]
                  or row["request_bytes"] != sum(row["bytes_by_turn"]) or row["turns"] != len(row["bytes_by_turn"])
                  or row["outlines"] != row["sections"] + row["outline_full_reads"]
                  or (rep == 2 and row["sections"])):
                raise ValueError(f"Task {i+1}: replay mismatch")
    totals = {arm: aggregate([r for r in rows if r["strategy"] == arm])
              for arm in arms if any(r["strategy"] == arm for r in rows)}
    summary = compare(rows, *arms)
    pairs_expected = (len(rows) - 1)//2 if checkpoint else len(plan)//2
    if totals != report["totals"] or summary != report["comparison"] or summary["pairs"] != pairs_expected:
        raise ValueError("Aggregate or paired comparison mismatch")
    for field in (["repository", "group"] if live else ["repository", "group", "scenario"]):
        if v.breakdown(rows, field, arms) != report["by_" + field]:
            raise ValueError(f"Invalid breakdown by {field}")
    if checkpoint:
        return pairs_expected * 2
    result = dict(attempts=len(rows), mode=cfg["mode"])
    if suite in ("r9a", *VALIDATIONS):
        result["direct_reads"] = dict(range_stats)
    if live:
        pairs = []
        for i in range(0, len(rows), 2):
            pair = {r["strategy"]: dict(r, group=r["repository"] + "/" + r["group"]) for r in rows[i:i+2]}
            pairs.append(tuple(pair[arm] for arm in arms))
        result.update(totals=totals, comparison=summary, bootstrap_95=intervals(pairs),
                      changed_solves=[[a["task_id"], b["task_id"]] for a, b in pairs
                                      if (a["success"] == 1) != (b["success"] == 1)],
                      formatted_output_bytes={arm: observation_load([r for r in rows if r["strategy"] == arm])
                                              for arm in arms})
        if suite in ("r9a", *VALIDATIONS):
            biggest = max(pairs, key=lambda pair: sum(r["total_cost"] for r in pair))[0]["case"]
            remaining = [r for r in rows if r["case"] != biggest]
            result["sensitivity"] = dict(excluded_question=biggest, comparison=compare(remaining, *arms))
        if suite in VALIDATIONS:
            result["cheaper_pairs"] = sum(b["total_cost"] < a["total_cost"] for a, b in pairs)
            result["by_baseline_position"] = {
                str(pos): compare([r for a, b in pairs if a["position"] == pos for r in (a, b)], *arms)
                for pos in (1, 2)}
            result["by_repetition"] = {str(rep): compare([r for r in rows if r["repetition"] == rep], *arms)
                                       for rep in (1, 2)}
            result["cost_target_observed"] = summary["total_cost"]["reduction_fraction"] >= lock["target_cost_reduction"]
            result["quality_within_margin"] = result["bootstrap_95"]["solve_rate_delta"][0] >= -lock["max_solve_rate_loss"]
            result["known_spend_usd"] = report["known_spend_usd"]
            result["continuations"] = report.get("continuations", [])
    else:
        result["by_scenario"] = report["by_scenario"]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    result = audit(args.directory)
    (args.directory / "analysis.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Verified {result['attempts']} {result['mode']} attempts.")
    if result["mode"] == "live":
        print(result["bootstrap_95"])
    else:
        for name, data in result["by_scenario"].items():
            change = next(iter(data["comparisons"].values()))["request_bytes"]["reduction_fraction"]
            print(f"{name}: {change:+.2%} scripted request byte savings")
