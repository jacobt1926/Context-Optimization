"""Replay v1 batch boundaries or audit a frozen v2 live report, without API calls."""
import argparse
import json
import posixpath
import sqlite3
from collections import Counter
from contextlib import closing
from itertools import groupby
from pathlib import Path

from analysis.experiment_01 import audit, intervals
from benchmarks.__main__ import PROTOCOL_V2, TRIPLETS
from benchmarks.report import aggregate, compare
from context_manager import build_context

V2_ARMS = TRIPLETS["three-way"]


def presentations(row, strategy):
    """Rebuild requests with stand-ins, omitting batches without a next request."""
    history = []
    positions = set()
    for turn, calls in groupby(row["tool_calls"], key=lambda c: c["turn_number"]):
        if turn >= row["turns"]:
            break
        batch = [c for c in calls if c["status"] != "requested"]
        if not batch:
            continue
        for c in batch:
            if c["tool_name"] == "read_file" and c["status"] == "executed":
                positions.add(len(history))
            history.append(dict(type="function_call_output", call_id=c["call_id"], output=c["call_id"]))
        sent = build_context(history, strategy, batch_size=len(batch), read_positions=positions)
        yield batch, {i for i, item in enumerate(sent) if item != history[i]}


def trace(row, strategy):
    hidden = []
    masked = count = 0
    for batch, omitted in presentations(row, strategy):
        masked += bool(omitted)
        hidden.extend(c["call_id"] for i, c in enumerate(batch, count) if i in omitted)
        count += len(batch)
    return count, hidden, masked


def replay_v1(rows):
    masked = [r for r in rows if r["strategy"] == "mask-2"]
    summary = {}
    for arm in V2_ARMS:
        results = [trace(r, arm) for r in masked]
        summary[arm] = dict(attempts=len(results), first_presentations=sum(n for n, _, _ in results),
                            hidden_on_arrival=sum(len(ids) for _, ids, _ in results),
                            affected_attempts=sum(bool(ids) for _, ids, _ in results),
                            masked_requests=sum(n for _, _, n in results))
    return summary


def totals(rows, arms):
    return {arm: aggregate([r for r in rows if r["strategy"] == arm]) for arm in arms}


def repeat_requests(calls, strategy, window):
    """Count requests for files successfully read on a strictly earlier turn."""
    counts = Counter()
    last_read = {}
    outputs = previous = 0
    for _, group in groupby(calls, key=lambda c: c["turn_number"]):
        batch = list(group)
        keep = {"baseline": outputs, "mask-2": window,
                "mask-2-batch": max(window, previous)}[strategy]
        # All calls in a batch were chosen before any of their results arrived.
        new_reads = {}
        for offset, call in enumerate(batch):
            if call["tool_name"] != "read_file" or call["status"] not in ("executed", "blocked"):
                continue
            args = json.loads(call["arguments"] or "{}")
            if not isinstance(args, dict) or not isinstance(args.get("path"), str):
                continue
            path = posixpath.normpath(args["path"].replace("\\", "/"))
            if path in last_read:
                visibility = "hidden" if last_read[path] < outputs - keep else "visible"
                counts[call["status"] + "_" + visibility] += 1
            if call["status"] == "executed":
                new_reads[path] = outputs + offset
        last_read.update(new_reads)
        previous = len(batch)
        outputs += previous
    return counts


def repeat_audit(directory, rows, protocol=PROTOCOL_V2):
    """Exploratory follow-up. Don't read the live database during collection."""
    uri = (directory / "runs.db").resolve().as_uri() + "?mode=ro"
    lock = json.loads(protocol.read_text(encoding="utf-8"))
    window = lock["window_outputs"]
    results = {arm: Counter(executed_hidden=0, executed_visible=0, blocked_hidden=0,
                            blocked_visible=0, attempts=0, limit_attempts=0) for arm in lock["strategies"]}
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        for row in rows:
            calls = db.execute("""
                SELECT turn_number, tool_name, arguments, c.status
                FROM turns JOIN tool_calls c USING(turn_id)
                WHERE task_id=? ORDER BY turn_number, tool_call_id
            """, (row["task_id"],))
            counts = repeat_requests(calls, row["strategy"], window)
            if counts:
                arm = results[row["strategy"]]
                arm.update(counts)
                arm["attempts"] += 1
                arm["limit_attempts"] += row["status"] in ("tool_limit", "turn_limit")
    return results


def analyze(rows, planned, arms=V2_ARMS):
    """Use the same complete triplets for every comparison, retaining limit hits."""
    for index, row in enumerate(rows):
        actual = row["first_presentations"], row["hidden_on_arrival"], row["masked_requests"]
        if row["position"] != index % 3 + 1 or trace(row, row["strategy"]) != actual:
            raise ValueError(f"Position or visibility mismatch for task {row['task_id']}")
    valid = {"completed", "tool_limit", "turn_limit", "incomplete"}
    matched = []
    for i in range(0, len(rows), 3):
        block = rows[i:i+3]
        if len(block) == 3 and all(r["status"] in valid for r in block):
            matched.extend(block)
    summary = dict(attempts=len(rows), planned=planned, matched_triplets=len(matched) // 3,
                   statuses=dict(Counter(r["status"] for r in rows)),
                   unmatched_attempts=len(rows) - len(matched))
    if not matched:
        return summary
    summary["totals"] = totals(matched, arms)
    for key in ("group", "position", "repetition"):
        summary["by_" + key] = {k: totals([r for r in matched if r[key] == k], arms)
                                for k in sorted({r[key] for r in matched})}
    candidate = arms[-1]
    for control in arms[:-1]:
        controls = [r for r in matched if r["strategy"] == control]
        candidates = [r for r in matched if r["strategy"] == candidate]
        pairs = list(zip(controls, candidates))
        out = compare(controls + candidates, control, candidate)
        out["solve_rate_delta"] = (summary["totals"][candidate]["solved_per_attempt"]
                                   - summary["totals"][control]["solved_per_attempt"])
        out["lost_solves"] = [
            dict(case=c["case"], repetition=c["repetition"], control_id=c["task_id"],
                 candidate_id=m["task_id"], status=m["status"])
            for c, m in pairs if c["success"] == 1 and m["success"] != 1
        ]
        if len(matched) == planned:
            out["bootstrap_95"] = intervals(pairs)
        summary["vs_" + control] = out
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--replay-v1", action="store_true")
    args = parser.parse_args()
    if args.replay_v1:
        result = replay_v1(audit(args.directory)[0])
    else:
        rows, planned = audit(args.directory, PROTOCOL_V2)
        result = analyze(rows, planned)
        if len(rows) == planned:
            result["repeat_requests"] = repeat_audit(args.directory, rows)
    print(json.dumps(result, indent=2))
