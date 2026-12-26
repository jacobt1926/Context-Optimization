"""Replay Experiment 2's batch arm or audit a frozen Experiment 3 live run."""
import argparse
import json
import posixpath
import sqlite3
from collections import Counter
from contextlib import closing
from itertools import groupby
from pathlib import Path

from analysis.experiment_01 import audit
from analysis.experiment_02 import analyze, presentations
from benchmarks.__main__ import PROTOCOL_V2, PROTOCOL_V3, TRIPLETS
from context_manager import OMITTED

ARMS = TRIPLETS["retention"]


def visibility(row, strategy):
    """Measure body bytes and repeat requests against the reconstructed input."""
    stats = Counter(attempts=1, masked_requests=0, hidden_reads=0, hidden_on_arrival=0,
                    body_bytes=0, prefix_changes=0, repeat_requests=0, hidden_repeats=0)
    requests = iter(presentations(row, strategy))
    previous = set()
    history = []
    last_read = {}
    for turn, group in groupby(row["tool_calls"], key=lambda c: c["turn_number"]):
        # Decisions in this batch see only results from strictly earlier turns.
        new_reads = {}
        for i, call in enumerate(group, len(history)):
            if call["tool_name"] != "read_file":
                continue
            try:
                args = json.loads(call["arguments"])
            except (ValueError, TypeError):
                continue
            if not isinstance(args, dict) or not isinstance(args.get("path"), str):
                continue
            path = posixpath.normpath(args["path"].replace("\\", "/"))
            if path in last_read:
                stats["repeat_requests"] += 1
                stats["repeat_" + call["status"]] += 1
                stats["hidden_repeats"] += last_read[path] in previous
            if call["status"] == "executed":
                new_reads[path] = i
        last_read.update(new_reads)
        if turn >= row["turns"]:
            break
        batch, omitted = next(requests)
        stats["hidden_on_arrival"] += sum(i >= len(history) for i in omitted)
        stats["prefix_changes"] += bool((omitted - previous) & set(range(len(history))))
        stats["masked_requests"] += bool(omitted)
        history.extend(batch)
        for i, c in enumerate(history):
            if i in omitted:
                stats["hidden_reads"] += c["tool_name"] == "read_file" and c["status"] == "executed"
                stats["body_bytes"] += len(OMITTED.encode("utf-8"))
            else:
                stats["body_bytes"] += c["observation_bytes"]
        previous = omitted
    stats["attempts_with_repeats"] = int(stats["repeat_requests"] > 0)
    return stats


def inspect(directory, rows, replay=False):
    uri = (directory / "runs.db").resolve().as_uri() + "?mode=ro"
    results = {arm: Counter() for arm in ARMS}
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        for row in rows:
            if replay and row["strategy"] != "mask-2-batch":
                continue
            calls = db.execute("""
                SELECT c.*, t.turn_number FROM tool_calls c JOIN turns t USING(turn_id)
                WHERE t.task_id=? ORDER BY t.turn_number, c.tool_call_id
            """, (row["task_id"],)).fetchall()
            for arm in ARMS if replay else (row["strategy"],):
                stats = visibility(dict(row, tool_calls=calls), arm)
                if arm == row["strategy"] and stats["masked_requests"] != row["masked_requests"]:
                    raise ValueError(f"Masked request count mismatch on task {row['task_id']}")
                if stats["hidden_on_arrival"] or (arm == "keep-reads" and stats["hidden_reads"]):
                    raise ValueError(f"Visibility rule violated on task {row['task_id']}")
                results[arm].update(stats)
    return results


def study(directory, replay=False):
    rows, planned = audit(directory, PROTOCOL_V2 if replay else PROTOCOL_V3)
    if replay:
        if len(rows) != planned:
            raise ValueError("Replay needs a complete Experiment 2 run")
        analyze(rows, planned)
        return inspect(directory, rows, replay=True)
    result = analyze(rows, planned, ARMS)
    if len(rows) == planned and not result["unmatched_attempts"]:
        result["visibility"] = inspect(directory, rows)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--replay-v2", action="store_true")
    args = parser.parse_args()
    print(json.dumps(study(args.directory, args.replay_v2), indent=2))
