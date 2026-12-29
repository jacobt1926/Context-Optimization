"""Reconstruct per-path R4 search hits from prior successful substring searches."""
import argparse
import json
import posixpath
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from itertools import groupby
from pathlib import Path

from benchmarks.study import GROUPS
from read_policy import ReadPolicy
from tools import read_file, repository


SQL = """
SELECT strategy, task_id, prompt, turn_number, tool_name, arguments, formatted_bytes,
       last_turn - turn_number
FROM tasks JOIN turns USING(task_id) JOIN tool_calls c USING(turn_id)
JOIN (SELECT task_id, MAX(turn_number) last_turn FROM turns GROUP BY task_id) USING(task_id)
WHERE c.status='executed' AND tool_name IN ('read_file','search_files')
ORDER BY task_id, turn_number, tool_call_id
"""


def matches(source, path, searches):
    for args in searches:
        root = posixpath.normpath(args.get("path", "."))
        if root == "." or path == root or path.startswith(root + "/"):
            for i, line in enumerate(source.splitlines(), 1):
                if args["query"] in line:
                    yield {"line": i}


def replay(db, use_search=True):
    stats = defaultdict(Counter)
    for task, rows in groupby(db.execute(SQL), key=lambda row: row[1]):
        searches = []
        for arm, _, prompt, turn, tool, raw, size, later in rows:
            args = json.loads(raw)
            if tool == "search_files":
                searches.append((turn, args))
                continue
            path = posixpath.normpath(args["path"])
            source = read_file(path)
            if not isinstance(source, str) or len(source.encode()) != size:
                raise ValueError(f"Snapshot mismatch for {path}")
            policy = ReadPolicy(prompt)
            if use_search:
                for t, search in searches:
                    if t < turn:
                        hits = list(matches(source, path, [search]))
                        if hits:
                            policy.observe(search["query"], {path: hits})
            result, origin = policy.choose(source, path)
            counts = stats[arm]
            counts["reads"] += 1
            counts[result.reason] += 1
            counts["bytes"] += size
            saved = size - len(result.text.encode())
            counts["saved"] += saved
            counts["carried"] += size * later
            counts["carried_saved"] += saved * later
            if result.reason == "selected":
                counts[origin + "_selected"] += 1
                anchors, = [a for g in GROUPS.values() for _, question, _, a in g
                            if question in prompt]
                anchor = anchors.get(path.removeprefix("src/lerobot/"))
                if anchor is not None:
                    if anchor not in source:
                        raise ValueError(f"Missing original evidence in {path}")
                    counts["checked"] += 1
                    if anchor not in result.text:
                        counts["lost"] += 1
                        print("Lost anchor", task, path)
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("db", type=Path)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        with repository(args.snapshot):
            for enabled in (False, True):
                print("Prior searches:", enabled)
                print(json.dumps(replay(db, enabled), indent=2))
