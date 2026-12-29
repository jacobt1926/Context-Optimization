"""Offline substitution of numeric R8 reads. No model calls or inferred grades."""
import argparse
import json
import posixpath
import re
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from analysis.experiment_08 import audit
from benchmarks import validation as v
from init_agent import EXPERIMENTS
from outline_read import RangePolicy
from tool_registry import execute_tool, outline_schemas, range_schemas
from tools import repository


def size(value):
    return len(json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode())


def replay(directory, roots):
    rows = json.loads((directory / "report.json").read_text(encoding="utf-8"))["tasks"]
    stats = Counter()
    attempts = set()
    records = []
    with closing(sqlite3.connect((directory / "runs.db").resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for row in rows:
            if row["strategy"] != "r8":
                continue
            stats["schema_overhead"] += (size(range_schemas) - size(outline_schemas)) * row["turns"]
            for c in row["tool_calls"]:
                if c["status"] != "requested":
                    stats["all_presented"] += c["formatted_bytes"] * (row["turns"] - c["turn_number"])
            reads = db.execute("""
                SELECT turn_number,call_id,arguments,observation_bytes,formatted_bytes
                FROM turns JOIN tool_calls USING(turn_id)
                WHERE task_id=? AND tool_name='read_file' AND status='executed'
                ORDER BY tool_call_id""", (row["task_id"],)).fetchall()
            events = {s["call_id"]: s for s in row["selections"]}
            for turn, call, raw, original, shown in reads:
                args = json.loads(raw)
                symbol = args.get("symbol", "")
                if not re.fullmatch("[0-9]+-[0-9]+", symbol):
                    stats["placeholders"] += symbol == "start-end"
                    continue
                start, end = map(int, symbol.split("-"))
                path = args["path"]
                candidate = dict(path=path, start_line=start, end_line=end)
                with repository(roots[row["repository"]]):
                    source = execute_tool("read_file", raw, structural=True)
                    retrieved = execute_tool("read_file", json.dumps(candidate), ranges=True)
                if not isinstance(source, str) or len(source.encode()) != original:
                    raise ValueError(f"Source mismatch for {path}")
                event = events[call]
                kind = event["reason"] if event["reason"] in ("section", "outline") else "full"
                if event["symbol"] != symbol or (kind == "full" and shown != original):
                    raise ValueError(f"Unexpected R8 result for {call}")
                attempts.add(row["task_id"])
                stats[kind] += 1
                times = row["turns"] - turn
                later = [t for t, _, a, *_ in reads if t > turn and
                         posixpath.normpath(json.loads(a)["path"]) == posixpath.normpath(path)]
                stats[kind + "_with_later_read"] += bool(later)
                lines = source.split("\n")
                if source.endswith("\n"):
                    lines.pop()
                outcome = "invalid"
                new = shown  # No credit for invalid requests.
                if 1 <= start <= end and start <= len(lines):
                    if retrieved != source:
                        raise ValueError(f"Dispatch rejected {candidate}")
                    result, _ = RangePolicy(row["prompt"]).choose(source, **candidate)
                    last = min(end, len(lines))
                    expected = "\n".join(lines[start-1:last])
                    if last < len(lines) or source.endswith("\n"):
                        expected += "\n"
                    body = result.text.partition("\n")[2] if result.reason == "range" else result.text
                    if body != expected or result.reason not in ("range", "range-full"):
                        raise ValueError(f"Wrong lines for {candidate}")
                    outcome = "capped" if end > last else "exact"
                    new = len(result.text.encode())
                    stats["argument_overhead"] += (size(candidate) - size(args)) * times
                elif retrieved == source and RangePolicy("").choose(source, **candidate)[0].reason != "invalid-range":
                    raise ValueError(f"Expected rejection for {candidate}")
                stats[outcome] += 1
                stats["before"] += shown
                stats["after"] += new
                stats["before_presented"] += shown * times
                stats["after_presented"] += new * times
                records.append(dict(task=row["task_id"], case=row["case"], turn=turn,
                                    later_turns=times, later_same_file_turns=sorted(set(later)),
                                    lines=len(lines), r8=kind, r9a=outcome, before=shown, after=new, **candidate))
    stats["attempts"] = len(attempts)
    stats["net_byte_proxy"] = (stats["before_presented"] - stats["after_presented"]
                               - stats["schema_overhead"] - stats["argument_overhead"])
    return dict(summary=dict(stats), reads=records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--repo", type=Path, default=Path.home() / "lerobot")
    parser.add_argument("--fastapi", type=Path, default=EXPERIMENTS / "r7-sources" / "fastapi")
    parser.add_argument("--pandas", type=Path)
    args = parser.parse_args()
    if json.loads((args.directory / "report.json").read_text(encoding="utf-8"))["config"]["suite"] != "r8" or audit(args.directory)["mode"] != "live":
        parser.error("Expected an audited live R8 run")
    with v.sources(args.repo, args.fastapi, args.pandas, offline=False) as roots:
        print(json.dumps(replay(args.directory, roots), indent=2))
