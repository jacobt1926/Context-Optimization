"""Check a complete R7 schedule against SQLite and report paired uncertainty."""
import argparse
import json
import sqlite3
from contextlib import closing
from itertools import combinations
from math import isclose
from pathlib import Path

from analysis.experiment_01 import intervals
from benchmarks import validation as v
from benchmarks.__main__ import PROTOCOL_R7
from benchmarks.report import aggregate, compare, summarize
from metrics import calculate_cost


def verify(directory, *, checkpoint=False):
    """Validate raw records before resuming or computing complete-run statistics."""
    report = json.loads((directory / "report.json").read_text(encoding="utf-8"))
    config = report["config"]
    lock = json.loads(PROTOCOL_R7.read_text(encoding="utf-8"))
    if (config["protocol"] != lock["id"] or config["runner_sha256"] != lock["runner_sha256"]
            or config["suite"] != "r7" or config["repositories"] != lock["repositories"]):
        raise ValueError("Not a frozen R7 run")
    plan = list(v.schedule(v.ALL, lock["repeats"], lock["seed"]))
    rows = report["tasks"]
    live = config["mode"] == "live"
    required = {k: lock[k] for k in ("sdk", "seed", "repeats", "max_calls", "max_turns",
                                    "timeout_seconds", "max_retries", "selector")}
    required.update(strategy="r7", read_threshold=lock["threshold"], planned=len(plan),
                    order=[[rep, case.name, arm] for rep, case, arm in plan],
                    packages={k: list(val) for k, val in v.PACKAGES.items()})
    if live:
        required.update(model=lock["model"], pricing_usd_per_million=lock["pricing_usd_per_million"],
                        stop_after_attempt_usd=lock["stop_after_attempt_usd"], offline_search_memoized=False)
    if any(config.get(k) != val for k, val in required.items()):
        raise ValueError("Schedule or settings differ from frozen configuration")
    if checkpoint:
        if (not live or not 0 < len(rows) < len(plan)
                or report.get("stop_reason") != "Estimated spend threshold reached"):
            raise ValueError("Expected a live spending checkpoint")
    elif report.get("stop_reason") or len(rows) != len(plan):
        raise ValueError("Incomplete schedule. Use the partial report for diagnostics only.")
    if live and "continuation" in report:
        meta = report["continuation"]
        split = meta["completed_before"]
        if (not 0 < split < len(rows)
                or not sum(r["total_cost"] for r in rows[:split-1]) < lock["stop_after_attempt_usd"]
                <= sum(r["total_cost"] for r in rows[:split])
                or not isclose(sum(r["total_cost"] for r in rows[split:]), meta["known_spend_usd"],
                               rel_tol=0, abs_tol=1e-12)
                or sum(r["total_cost"] for r in rows[split:-1]) >= meta["stop_after_attempt_usd"]):
            raise ValueError("Continuation spending does not reconcile")
    uri = (directory / "runs.db").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        ids = [row[0] for row in conn.execute("SELECT task_id FROM tasks ORDER BY task_id")]
        if (ids != [r["task_id"] for r in rows] or conn.execute("PRAGMA quick_check").fetchone()[0] != "ok"
                or conn.execute("PRAGMA foreign_key_check").fetchone()):
            raise ValueError("Database integrity or task list mismatch")
        if live:
            for turn in conn.execute("SELECT * FROM turns"):
                ordinary = turn["input_tokens"] - turn["cached_tokens"] - turn["cache_write_tokens"]
                if (ordinary < 0 or ordinary != turn["ordinary_input_tokens"]
                        or calculate_cost(dict(turn))["total_cost"] != turn["total_cost"]):
                    raise ValueError(f"Turn {turn['turn_id']}: pricing mismatch")
        for i, ((rep, case, arm), row) in enumerate(zip(plan, rows)):
            expected = (rep, case.name, arm, case.group, case.name.split("/")[0], i % 3 + 1, case.prompt)
            actual = tuple(row[k] for k in ("repetition", "case", "strategy", "group",
                                           "repository", "position", "prompt"))
            stored = summarize(conn, row["task_id"])
            if (actual != expected or any(row[k] != val for k, val in stored.items())
                    or row["masked_requests"] or row["hidden_on_arrival"]
                    or v.recoveries(conn, row) != row["recovery_reads"]):
                raise ValueError(f"Task {i + 1}: trace or schedule mismatch")
            if live:
                rates = lock["pricing_usd_per_million"]
                cost = (row["input_tokens"] * rates["ordinary input"]
                        + row["output_tokens"] * rates["output"]) / 1e6
                if (row["status"] not in ("completed", "tool_limit", "turn_limit", "incomplete")
                        or row["model"] != lock["model"] or row["served_model"] not in (None, lock["model"])
                        or row["total_cost"] is None or row["uncached_cost"] != cost):
                    raise ValueError(f"Task {i + 1}: invalid pricing")
                if row["status"] == "completed" and case.grade(row["answer"]) != row["success"]:
                    raise ValueError(f"Task {i + 1}: inconsistent grade")
            elif (row["status"] != "completed" or row["calls_error"] or row["success"] is not None
                  or row["request_bytes"] != sum(row["bytes_by_turn"])):
                raise ValueError(f"Task {i + 1}: invalid replay")
    totals = {arm: aggregate([r for r in rows if r["strategy"] == arm]) for arm in v.ARMS}
    if totals != report["totals"]:
        raise ValueError("Aggregate mismatch")
    for field in ("repository", "group"):
        if v.breakdown(rows, field) != report["by_" + field]:
            raise ValueError(f"Incorrect breakdown by {field}")
    return report, plan


def observation_load(rows):
    """Count formatted output bytes in subsequent requests, excluding JSON framing."""
    result = {}
    for row in rows:
        for call in row["tool_calls"]:
            presentations = row["turns"] - call["turn_number"]
            if not presentations or call["status"] == "requested":
                continue
            size = call["formatted_bytes"]
            totals = result.setdefault(call["tool_name"], dict(
                outputs=0, presented_bytes=0, repeated_bytes=0, large_outputs=0, large_presented_bytes=0))
            totals["outputs"] += 1
            totals["presented_bytes"] += size * presentations
            totals["repeated_bytes"] += size * (presentations - 1)
            if size >= 100_000:
                totals["large_outputs"] += 1
                totals["large_presented_bytes"] += size * presentations
    return result


def sensitivity(rows, control, candidate, split):
    """Compare complete triples only. Keep every observation in the primary result."""
    windows = {"first_pass": rows[:len(v.ALL)*3]}
    if split:
        windows["before_pause"] = rows[:split - split % 3]
        windows["excluding_split_triple"] = rows[:split - split % 3] + rows[split + (-split % 3):]
    result = {}
    for label, subset in windows.items():
        selected = [r for r in subset if r["strategy"] in (control, candidate)]
        result[label] = compare(selected, control, candidate)
    return result


def audit(directory):
    report, plan = verify(directory)
    rows = report["tasks"]
    live = report["config"]["mode"] == "live"
    result = dict(mode=report["config"]["mode"], attempts=len(rows), totals=report["totals"], comparisons={})
    if "continuation" in report:
        result["continuation"] = report["continuation"]
    if live:
        result["formatted_output_bytes"] = {
            arm: observation_load([r for r in rows if r["strategy"] == arm]) for arm in v.ARMS}
        result["misses"] = [
            dict(task_id=r["task_id"], case=r["case"], strategy=r["strategy"], status=r["status"],
                 expected=case.expected, actual=r["answer"],
                 excerpt=any(s["reason"] == "selected" for s in r.get("selections", [])))
            for r, (_, case, _) in zip(rows, plan) if r["success"] != 1]
    for control, candidate in combinations(v.ARMS, 2):
        label = f"{candidate}_vs_{control}"
        summary = compare([r for r in rows if r["strategy"] in (control, candidate)], control, candidate)
        if summary != report["comparisons"][label] or summary["pairs"] != len(plan) // 3:
            raise ValueError(f"{label}: incomplete or mismatched pairs")
        if live:
            pairs = []
            for i in range(0, len(rows), 3):
                triple = {r["strategy"]: r for r in rows[i:i+3]}
                a, b = triple[control], triple[candidate]
                stratum = a["repository"] + "/" + a["group"]
                pairs.append((dict(a, group=stratum), dict(b, group=stratum)))
            summary["bootstrap_95"] = intervals(pairs)
            split = report.get("continuation", {}).get("completed_before")
            summary["sensitivity"] = sensitivity(rows, control, candidate, split)
            summary["cheaper_pairs"] = sum(b["total_cost"] < a["total_cost"] for a, b in pairs)
            summary["largest_cost_changes"] = sorted(
                [dict(case=a["case"], repetition=a["repetition"], change_usd=b["total_cost"] - a["total_cost"])
                 for a, b in pairs], key=lambda x: abs(x["change_usd"]), reverse=True)[:5]
            summary["changed_solves"] = [
                [a["task_id"], b["task_id"]] for a, b in pairs
                if (a["success"] == 1) != (b["success"] == 1)
            ]
        result["comparisons"][label] = summary
    if live:
        lock = json.loads(PROTOCOL_R7.read_text(encoding="utf-8"))
        for arm in v.ARMS[1:]:
            summary = result["comparisons"][f"{arm}_vs_baseline"]
            summary["cost_target_met"] = (summary["total_cost"]["reduction_fraction"]
                                          >= lock["target_cost_reduction"])
            summary["quality_within_margin"] = (summary["bootstrap_95"]["solve_rate_delta"][0]
                                                >= -lock["max_solve_rate_loss"])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    result = audit(args.directory)
    (args.directory / "analysis.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Verified {result['attempts']} {result['mode']} attempts.")
    for label, summary in result["comparisons"].items():
        key = "total_cost" if result["mode"] == "live" else "request_bytes"
        print(f"{label} | {key} reduction {summary[key]['reduction_fraction']:+.3%}")
