"""Replay first-batch eligibility on private R5 traces. Symbols were not logged."""
import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from itertools import groupby
from pathlib import Path

from benchmarks.cases import STUDY
from read_policy import AdaptivePolicy, _DEFINITION
from tools import read_file, repository


def replay(db):
    cases = {case.prompt: case for case in STUDY}
    outcomes, changed = Counter(), Counter()
    total = saved = attempts = affected = 0
    sql = """SELECT task_id, prompt, turn_number, tool_name, arguments, observation_bytes
             FROM tasks JOIN turns USING(task_id) JOIN tool_calls USING(turn_id)
             WHERE tool_calls.status='executed' ORDER BY task_id, turn_number, tool_call_id"""
    for _, task in groupby(db.execute(sql), key=lambda r: r[0]):
        focused = False
        for _, batch in groupby(task, key=lambda r: r[2]):
            calls = list(batch)
            reads = [r for r in calls if r[3] == "read_file"]
            if not reads:
                # An empty successful search is serialized as {}. Any definition
                # hit disables the early path in both arms for subsequent batches.
                focused |= any(tool == "search_files" and size > 2
                               and _DEFINITION.fullmatch(json.loads(raw)["query"].strip())
                               for _, _, _, tool, raw, size in calls)
                continue
            attempts += 1
            different = False
            for _, prompt, _, _, raw, size in reads:
                total += size
                candidate = AdaptivePolicy(prompt, early=True)
                if focused or not candidate.words:
                    outcomes["prior definition" if focused else "broad"] += 1
                    continue
                path = json.loads(raw)["path"]
                source = read_file(path)
                if not isinstance(source, str) or len(source.encode()) != size:
                    raise ValueError(f"Check source revision for {path}")
                result, _ = candidate.choose(source, path)
                control, _ = AdaptivePolicy(prompt).choose(source, path)
                outcomes[result.reason] += 1
                if result.text != control.text:
                    different = True
                    saved += size - len(result.text.encode())
                    case = cases[prompt]
                    changed[case.name] += 1
                    anchors = dict(zip(case.reads, case.anchors))
                    if path in anchors and anchors[path] not in result.text:
                        raise ValueError(f"Missing recorded anchor for {case.name}")
            affected += int(different)
            break
    return dict(attempts=attempts, affected=affected, outcomes=dict(outcomes),
                changed=dict(changed), first_batch_source_bytes=total, bytes_saved=saved)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("checkout", type=Path)
    args = parser.parse_args()
    with repository(args.checkout), closing(sqlite3.connect(
            args.database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        print(json.dumps(replay(db), indent=2))
