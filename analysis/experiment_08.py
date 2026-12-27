"""Audit R8 against the paired schedule and SQLite without making model requests."""
import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from analysis.experiment_01 import intervals
from analysis.experiment_07 import observation_load
from benchmarks import validation as v
from benchmarks.__main__ import PROTOCOL_R8, schedule
from benchmarks.report import aggregate, compare, summarize
from metrics import calculate_cost


def audit(directory):
    report = json.loads((directory / "report.json").read_text(encoding="utf-8"))
    lock = json.loads(PROTOCOL_R8.read_text(encoding="utf-8"))
    cfg, rows = report["config"], report["tasks"]
    arms = lock["strategies"]
    live = cfg["mode"] == "live"
    plan = list(schedule(v.ALL, lock["repeats"], "r8", lock["seed"]))
    required = {k: lock[k] for k in ("sdk", "runner_sha256", "seed", "repeats", "selector", "repositories",
                                    "max_calls", "max_turns", "timeout_seconds", "max_retries",
                                    "min_bytes", "max_outline_bytes")}
    required.update(suite="r8", strategy="r8", protocol=lock["id"], read_threshold=lock["threshold"],
                    packages={k: list(val) for k, val in v.PACKAGES.items()},
                    planned=len(plan), order=[[rep, case.name, arm] for rep, case, arm in plan],
                    model=lock["model"] if live else "scripted-replay", offline_search_memoized=not live,
                    stop_after_attempt_usd=lock["stop_after_attempt_usd"] if live else None,
                    pricing_usd_per_million=lock["pricing_usd_per_million"] if live else None)
    if (cfg["mode"] not in ("live", "offline") or any(cfg[k] != val for k, val in required.items())
            or report.get("stop_reason") or len(rows) != len(plan)):
        raise ValueError("Expected a complete frozen R8 run")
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
            expected.update(repetition=rep, case=case.name, strategy=arm, group=case.group,
                            repository=case.name.split("/")[0], position=i % 2 + 1, prompt=case.prompt,
                            model=cfg["model"], recovery_reads=v.recoveries(db, row))
            events = row["selections"]
            calls = [c for c in expected["tool_calls"] if c["tool_name"] == "read_file" and c["status"] == "executed"]
            if [c["call_id"] for c in calls] != [s["call_id"] for s in events]:
                raise ValueError(f"Task {i+1}: inconsistent read log")
            counts = Counter(s["reason"] for s in events)
            expected.update(outlines=counts["outline"], sections=counts["section"],
                            outline_full_reads=counts["outline-full"], invalid_sections=counts["invalid-section"])
            if (any(row[k] != val for k, val in expected.items()) or row["hidden_on_arrival"]
                    or row["masked_requests"] or (arm == "r6b" and row["outlines"])):
                raise ValueError(f"Task {i+1}: schedule, context or trace mismatch")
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
    totals = {arm: aggregate([r for r in rows if r["strategy"] == arm]) for arm in arms}
    summary = compare(rows, *arms)
    if totals != report["totals"] or summary != report["comparison"] or summary["pairs"] != len(plan)//2:
        raise ValueError("Aggregate or paired comparison mismatch")
    for field in (["repository", "group"] if live else ["repository", "group", "scenario"]):
        if v.breakdown(rows, field, arms) != report["by_" + field]:
            raise ValueError(f"Invalid breakdown by {field}")
    result = dict(attempts=len(rows), mode=cfg["mode"])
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
            change = data["comparisons"]["r8_vs_r6b"]["request_bytes"]["reduction_fraction"]
            print(f"{name}: {change:+.2%} scripted request byte savings")
