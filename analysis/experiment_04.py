"""Audit the R4 database and summarize complete, priced pairs offline."""
import argparse
import json
from collections import Counter
from pathlib import Path

from analysis.experiment_01 import audit, cost_components, intervals
from benchmarks.__main__ import PAIRS, PROTOCOL_V4
from benchmarks.report import aggregate, compare

ARMS = PAIRS["compaction"]
VALID = {"completed", "tool_limit", "turn_limit", "incomplete"}


def search_stats(rows):
    """Count a search once if a subsequent model request could see the result."""
    stats = Counter(searches=0, changed=0, raw_bytes=0, formatted_bytes=0, attempts_changed=0)
    for row in rows:
        changed = False
        for call in row["tool_calls"]:
            if call["status"] == "requested":
                continue
            raw, formatted = call["observation_bytes"], call["formatted_bytes"]
            if raw is None or formatted is None:
                raise ValueError("Missing observation measurements")
            search = call["tool_name"] == "search_files" and call["status"] == "executed"
            if search and row["strategy"] == "compact-search" and raw > 2:
                if formatted >= raw:
                    raise ValueError("Nonempty search was not compacted")
            elif raw != formatted:
                raise ValueError("Unexpected size change")
            if search and call["turn_number"] < row["turns"]:
                stats.update(searches=1, changed=int(raw != formatted),
                             raw_bytes=raw, formatted_bytes=formatted)
                changed |= raw != formatted
        stats["attempts_changed"] += int(changed)
    return dict(stats)


def study(directory):
    rows, planned = audit(directory, PROTOCOL_V4)
    lock = json.loads(PROTOCOL_V4.read_text(encoding="utf-8"))
    for i, row in enumerate(rows):
        if row["position"] != i % 2 + 1 or row["masked_requests"] or row["hidden_on_arrival"]:
            raise ValueError("Invalid order or masked observation")
    pairs = []
    for a, b in zip(rows[::2], rows[1::2]):
        if all(r["status"] in VALID and r["total_cost"] is not None for r in (a, b)):
            pairs.append((a, b) if a["strategy"] == "baseline" else (b, a))
    result = dict(planned=planned, attempts=len(rows), matched_pairs=len(pairs),
                  unmatched_attempts=len(rows) - 2 * len(pairs), complete=2 * len(pairs) == planned)
    if not pairs:
        return result
    matched = [r for pair in pairs for r in pair]
    result["comparison"] = compare(matched, *ARMS)
    result["totals"] = {}
    for arm in ARMS:
        subset = [r for r in matched if r["strategy"] == arm]
        totals = aggregate(subset)
        totals["searches_shown"] = search_stats(subset)
        totals["cost_components_usd"] = cost_components(totals, lock["pricing_usd_per_million"])
        result["totals"][arm] = totals
    for key in ("group", "repetition"):
        result["by_" + key] = {v: compare([r for r in matched if r[key] == v], *ARMS)
                               for v in sorted({r[key] for r in matched})}
    result["by_first"] = {}
    for arm in ARMS:
        position = ARMS.index(arm)
        subset = [r for pair in pairs if pair[position]["position"] == 1 for r in pair]
        result["by_first"][arm] = compare(subset, *ARMS)
    result["changed_solves"] = [
        dict(case=b["case"], repetition=b["repetition"], baseline=b["task_id"],
             compact=c["task_id"], winner=b["strategy"] if b["success"] == 1 else c["strategy"])
        for b, c in pairs if (b["success"] == 1) != (c["success"] == 1)]
    result["solve_rate_delta"] = (result["totals"][ARMS[1]]["solved"] -
                                  result["totals"][ARMS[0]]["solved"]) / len(pairs)
    if result["complete"]:
        result["bootstrap_95"] = intervals(pairs)
    return result


def save_analysis(directory):
    summary = study(directory)
    (directory / "analysis.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Matched pairs: {summary['matched_pairs']}. Complete: {summary['complete']}.")
    for arm, totals in summary.get("totals", {}).items():
        print(f"{arm}: {totals['solved']}/{totals['attempts']} solved, "
              f"estimated ${totals['total_cost']:.6f}, {totals['input_tokens']:,} input tokens")
    if summary["complete"]:
        reduction = summary["comparison"]["total_cost"]["reduction_fraction"]
        if reduction is not None:
            print(f"Cost reduction {reduction:+.1%}, solve-rate change {100*summary['solve_rate_delta']:+.1f} pp")
        print("95% intervals (fractions):", summary["bootstrap_95"])
    print(directory / "analysis.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    save_analysis(parser.parse_args().directory)
