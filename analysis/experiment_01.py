"""Audit a saved live study and summarize matched outcomes. No API requests."""
import argparse
import json
import math
import random
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from itertools import groupby
from pathlib import Path

from benchmarks.__main__ import PROTOCOL, schedule
from benchmarks.cases import STUDY
from benchmarks.report import aggregate, compare, summarize


def audit(directory, protocol=PROTOCOL):
    report = json.loads((directory / "report.json").read_text(encoding="utf-8"))
    cfg = report["config"]
    lock = json.loads(protocol.read_text(encoding="utf-8"))
    plan = lock["runs"]["lerobot-study"]
    required = dict(mode="live", suite="lerobot-study", protocol=lock["id"],
                    model=lock["model"], sdk=lock["openai_sdk"], max_turns=lock["max_turns"],
                    max_calls=lock["max_tool_calls"], runner_sha256=lock["runner_sha256"],
                    pricing_usd_per_million=lock["pricing_usd_per_million"],
                    **{k: plan[k] for k in ("strategy", "revision", "seed", "repeats", "files")})
    for key, value in required.items():
        if cfg.get(key) != value:
            raise ValueError(f"Unexpected {key} in {directory}")
    sequence = list(schedule(STUDY, cfg["repeats"], cfg["strategy"], cfg["seed"]))
    rows = report["tasks"]
    if len(rows) > len(sequence) or cfg["planned"] != len(sequence):
        raise ValueError("Unexpected attempt count")
    seen = set()
    for row, (rep, case, arm) in zip(rows, sequence):
        if (row["repetition"], row["case"], row["strategy"], row["group"], row["prompt"]) != (
                rep, case.name, arm, case.group, case.prompt):
            raise ValueError(f"Schedule or prompt mismatch at {case.name} / {rep}")
        if row["task_id"] in seen:
            raise ValueError("Duplicate task ID")
        seen.add(row["task_id"])
        score = int(case.grade(row["answer"])) if row["status"] == "completed" else None
        if row["success"] != score:
            raise ValueError(f"Score mismatch for {case.name} / {arm}")
        if row["served_model"] not in (None, cfg["model"]):
            raise ValueError(f"Unexpected served model {row['served_model']}")
    if len(rows) == len(sequence):
        # Avoid taking a database read lock while collecting a partial report.
        uri = (directory / "runs.db").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.row_factory = sqlite3.Row
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or db.execute(
                    "PRAGMA foreign_key_check").fetchall():
                raise ValueError("Database integrity failure")
            if db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] != len(rows):
                raise ValueError("Database and report task counts differ")
            for row in rows:
                expected = summarize(db, row["task_id"])
                if row["status"] in ("api_error", "timeout"):
                    expected["total_cost"] = None
                for key, value in expected.items():
                    if row[key] != value:
                        raise ValueError(f"Task {row['task_id']} differs from SQLite for {key}")
            for arm in lock.get("strategies", ("baseline", "mask-2")):
                if aggregate([r for r in rows if r["strategy"] == arm]) != report["totals"][arm]:
                    raise ValueError(f"Totals mismatch for {arm}")
            rates = lock["pricing_usd_per_million"]
            for turn in db.execute("SELECT * FROM turns WHERE total_cost IS NOT NULL"):
                ordinary = turn["input_tokens"] - turn["cached_tokens"] - turn["cache_write_tokens"]
                cost = (ordinary * rates["ordinary input"] + turn["cached_tokens"] * rates["cached input"]
                        + turn["cache_write_tokens"] * rates["cache writes"]
                        + turn["output_tokens"] * rates["output"]) / 1_000_000
                if ordinary < 0 or not math.isclose(cost, turn["total_cost"]):
                    raise ValueError(f"Cost mismatch for turn {turn['turn_id']}")
    return rows, len(sequence)


def intervals(pairs, draws=10000, seed=42):
    """Resample questions within evidence groups, keeping both repeats together."""
    grouped = defaultdict(lambda: defaultdict(list))
    for base, masked in pairs:
        grouped[base["group"]][base["case"]].append((base, masked))
    strata = [list(group.values()) for group in grouped.values()]
    priced = all(r["total_cost"] is not None for pair in pairs for r in pair)
    rng = random.Random(seed)
    deltas, savings = [], []
    for _ in range(draws):
        sample = [pair for group in strata for _ in group for pair in rng.choice(group)]
        deltas.append(sum((m["success"] == 1) - (b["success"] == 1) for b, m in sample) / len(sample))
        if priced:
            baseline = sum(b["total_cost"] for b, _ in sample)
            if baseline:
                savings.append(1 - sum(m["total_cost"] for _, m in sample) / baseline)

    def bounds(values):
        if len(values) != draws:
            return None
        values.sort()
        return [values[int(p * (draws - 1))] for p in (.025, .975)]

    return dict(draws=draws, seed=seed, solve_rate_delta=bounds(deltas), cost_reduction=bounds(savings))


def cost_components(totals, rates):
    """Price inputs at the ordinary rate, then separate read savings and write premiums."""
    if any(totals[k] is None for k in ("input_tokens", "cached_tokens", "cache_write_tokens",
                                        "output_tokens", "total_cost")):
        return None
    ordinary = rates["ordinary input"]
    values = {
        "input_at_ordinary_rate": totals["input_tokens"] * ordinary,
        "read_discount": totals["cached_tokens"] * (rates["cached input"] - ordinary),
        "write_premium": totals["cache_write_tokens"] * (rates["cache writes"] - ordinary),
        "output": totals["output_tokens"] * rates["output"],
    }
    return {k: v / 1_000_000 for k, v in values.items()}


def hidden_on_arrival(rows, window):
    """Count outputs omitted on the first request that could have used them."""
    counts = Counter()
    affected = limits = size = 0
    for row in rows:
        if row["strategy"] != "mask-2":
            continue
        hidden = []
        for turn, batch in groupby(row["tool_calls"], key=lambda c: c["turn_number"]):
            if turn < row["turns"]:
                outputs = [c for c in batch if c["status"] != "requested"]
                hidden.extend(outputs[:-window])
        if hidden:
            affected += 1
            limits += row["status"] in ("turn_limit", "tool_limit")
            counts.update(c["tool_name"] for c in hidden)
            size += sum(c["observation_bytes"] for c in hidden)
    return dict(outputs=sum(counts.values()), by_tool=dict(counts), bytes=size,
                affected_attempts=affected, affected_hitting_limits=limits)


def analyze(rows, planned):
    # The frozen schedule puts both strategies adjacent and reverses them on repeat.
    valid = {"completed", "turn_limit", "tool_limit", "incomplete"}
    pairs = []
    by_first = defaultdict(list)
    for first, second in zip(rows[::2], rows[1::2]):
        if first["status"] in valid and second["status"] in valid:
            by_first[first["strategy"]].extend([first, second])
            pairs.append((first, second) if first["strategy"] == "baseline" else (second, first))
    summary = dict(attempts=len(rows), planned=planned, statuses=dict(Counter(r["status"] for r in rows)),
                   matched_pairs=len(pairs), unmatched_attempts=len(rows) - 2 * len(pairs))
    if not pairs:
        return summary
    matched = [r for pair in pairs for r in pair]
    summary["comparison"] = compare(matched)
    summary["by_first"] = {k: compare(v) for k, v in by_first.items()}
    summary["by_group"] = {g: compare([r for r in matched if r["group"] == g])
                           for g in sorted({r["group"] for r in matched})}
    summary["by_repeat"] = {i: compare([r for r in matched if r["repetition"] == i])
                            for i in sorted({r["repetition"] for r in matched})}
    summary["both_solved_only"] = compare([r for b, m in pairs
                                           if b["success"] == m["success"] == 1 for r in (b, m)])
    summary["matched_totals"] = {arm: aggregate([r for r in matched if r["strategy"] == arm])
                                 for arm in ("baseline", "mask-2")}
    lock = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    summary["hidden_on_arrival"] = hidden_on_arrival(matched, lock["window_outputs"])
    rates = lock["pricing_usd_per_million"]
    summary["cost_components_usd"] = {arm: cost_components(t, rates)
                                      for arm, t in summary["matched_totals"].items()}
    summary["changed_answers"] = []
    for b, m in pairs:
        if (b["success"] == 1) != (m["success"] == 1):
            winner, other = (b, m) if b["success"] == 1 else (m, b)
            summary["changed_answers"].append(dict(case=b["case"], repetition=b["repetition"],
                                                  winner=winner["strategy"], other_status=other["status"]))
    if len(matched) == planned:
        summary["bootstrap_95"] = intervals(pairs)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(analyze(*audit(args.directory)), indent=2))
