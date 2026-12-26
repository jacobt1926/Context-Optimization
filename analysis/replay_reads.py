"""R5 offline sensitivity check using only explicit names in the task prompt."""
import argparse
import ast
import re
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from benchmarks.study import GROUPS
from structural_read import DEFINITIONS, select_source
from tools import read_file, repository

SQL = """
SELECT strategy, task_id, prompt, json_extract(arguments, '$.path'), formatted_bytes,
       max_turn - turn_number
FROM tasks JOIN turns USING(task_id) JOIN tool_calls AS c USING(turn_id)
JOIN (SELECT task_id, MAX(turn_number) AS max_turn FROM turns GROUP BY task_id)
USING(task_id)
WHERE tool_name='read_file' AND c.status='executed'
"""


def target(source, prompt):
    words = set(re.findall(r'\w+', prompt))
    names = [n.name for n in ast.parse(source).body
             if isinstance(n, DEFINITIONS) and n.name in words]
    return names[0] if len(names) == 1 else None


def replay(rows, threshold):
    stats = {}
    for arm, task, prompt, path, size, later in rows:
        counts = stats.setdefault(arm, Counter())
        source = read_file(path)
        if not isinstance(source, str) or len(source.encode()) != size:
            raise ValueError(f"Snapshot mismatch for {path}")
        result = select_source(source, target(source, prompt), threshold)
        counts[result.reason] += 1
        counts["original_bytes"] += size
        counts["saved_bytes"] += size - len(result.text.encode())
        counts["carried_bytes"] += size * later
        counts["carried_saved"] += (size - len(result.text.encode())) * later
        # Grading information is consulted only after selection.
        anchors, = [a for group in GROUPS.values() for _, question, _, a in group
                    if question in prompt]
        anchor = anchors.get(path.removeprefix("src/lerobot/"))
        if anchor:
            if anchor not in source:
                raise ValueError(f"Missing original evidence for {path}")
            counts["anchored_reads"] += 1
            if result.reason == "selected":
                counts["selected_anchored"] += 1
            if anchor not in result.text:
                counts["lost"] += 1
                print("Lost anchor", arm, task, path)
    for arm, counts in stats.items():
        print(threshold, arm, dict(counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("db", type=Path)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute(SQL).fetchall()
    with repository(args.snapshot):
        for limit in (0.5, 0.7, 0.9):
            replay(rows, limit)
