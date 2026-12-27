"""Summarize one task at a time. Never multiply token counts by the number of calls."""
import json
import posixpath
from collections import Counter, defaultdict
from statistics import median

from context_manager import FULL_HISTORY, WINDOW


def tool_summary(calls):
    """Separate untimed blocked calls from real executions, including errors."""
    ran = [c for c in calls if c["status"] in ("executed", "error")]
    returned = [c for c in calls if c["status"] != "requested"]
    times = [c["execution_seconds"] for c in ran if c["execution_seconds"] is not None]
    sizes = [c["observation_bytes"] for c in returned if c["observation_bytes"] is not None]
    return {
        "executions": len(ran), "timed": len(times),
        "observations": len(returned), "sized": len(sizes),
        "execution_seconds": sum(times) if len(times) == len(ran) else None,
        "observation_bytes": sum(sizes) if len(sizes) == len(returned) else None,
        "max_observation_bytes": max(sizes, default=None),
    }


def tool_breakdown(calls):
    return {name: tool_summary([c for c in calls if c["tool_name"] == name])
            for name in sorted({c["tool_name"] for c in calls})}


def summarize(conn, task_id):
    task = dict(conn.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone())
    turns = conn.execute("SELECT * FROM turns WHERE task_id=? ORDER BY turn_number", (task_id,)).fetchall()
    calls = conn.execute("""
        SELECT c.*, t.turn_number FROM tool_calls c JOIN turns t USING (turn_id)
        WHERE t.task_id=? ORDER BY c.tool_call_id
    """, (task_id,)).fetchall()
    task["turns"] = len(turns)
    task["requested"] = len(calls)
    fields = ("turn_number", "call_id", "tool_name", "status", "execution_seconds", "observation_bytes")
    # Preserve the exact report shape when auditing pre-R4 databases.
    if calls and "formatted_bytes" in calls[0].keys():
        fields += ("formatted_bytes",)
    task["tool_calls"] = [{k: c[k] if k in c.keys() else None for k in fields} for c in calls]
    task["tool_totals"] = tool_summary(task["tool_calls"])
    task["by_tool"] = tool_breakdown(task["tool_calls"])
    # Benchmark history is fresh. Each completed call supplies one observation
    # starting on the next request, even if several arrived in the same turn.
    batches = defaultdict(list)
    for call in calls:
        if call["status"] != "requested":
            batches[call["turn_id"]].append(call)
    observations = []
    previous = 0
    task["masked_requests"] = 0
    for turn in turns:
        strategy = task["strategy"]
        keep = WINDOW if strategy == "mask-2" else max(WINDOW, previous)
        if strategy not in FULL_HISTORY and any(
            strategy != "keep-reads" or c["tool_name"] != "read_file" or c["status"] != "executed"
            for c in observations[:-keep]
        ):
            task["masked_requests"] += 1
        batch = batches[turn["turn_id"]]
        previous = len(batch)
        observations.extend(batch)
    for status in ("executed", "blocked", "error"):
        task["calls_" + status] = sum(c["status"] == status for c in calls)
    paths = [posixpath.normpath(json.loads(c["arguments"])["path"].replace("\\", "/"))
             for c in calls if c["tool_name"] == "read_file" and c["status"] == "executed"]
    task["rereads"] = len(paths) - len(set(paths))
    for key in ("input_tokens", "ordinary_input_tokens", "cached_tokens", "cache_write_tokens",
                "reasoning_tokens", "output_tokens", "total_tokens", "total_cost",
                "context_latency", "response_latency"):
        values = [turn[key] for turn in turns]
        task[key] = sum(values) if values and None not in values else None
    task["peak_input"] = max(t["input_tokens"] for t in turns) if task["input_tokens"] is not None else None
    task["priced_turns"] = sum(t["total_cost"] is not None for t in turns)
    return task


def aggregate(rows):
    """Report coverage along with each live arm. Incomplete totals stay unknown."""
    scored = [r for r in rows if r["success"] is not None]
    solved = sum(r["success"] for r in scored)
    calls = [call for row in rows for call in row["tool_calls"]]
    out = dict(attempts=len(rows), scored=len(scored), solved=solved,
               tool_totals=tool_summary(calls), by_tool=tool_breakdown(calls),
               accuracy_scored=solved / len(scored) if scored else None,
               solved_per_attempt=solved / len(rows) if rows else None)
    for key in ("total_cost", "input_tokens", "output_tokens", "turns", "requested", "rereads",
                "masked_requests", "priced_turns", "context_latency", "response_latency",
                "elapsed_time", "cached_tokens", "cache_write_tokens", "request_bytes"):
        values = [r.get(key) for r in rows]
        out[key] = sum(values) if values and None not in values else None
    if any(r["status"] in ("api_error", "timeout", "interrupted", "error") for r in rows):
        out["total_cost"] = None
    out["cost_per_solve"] = out["total_cost"] / solved if solved and out["total_cost"] is not None else None
    if rows and "hidden_on_arrival" in rows[0]:
        out["hidden_on_arrival"] = sum(len(r["hidden_on_arrival"]) for r in rows)
        out["first_presentations"] = sum(r["first_presentations"] for r in rows)
        out["limits"] = sum(r["status"] in ("tool_limit", "turn_limit") for r in rows)
    if rows and rows[0]["model"] == "scripted-replay":
        out["solved"] = out["solved_per_attempt"] = None
    if rows and "uncached_cost" in rows[0]:
        costs = [r["uncached_cost"] for r in rows]
        out["uncached_cost"] = sum(costs) if None not in costs else None
        selections = [s for r in rows for s in r.get("selections", [])]
        out["selected_reads"] = sum(s["reason"] == "selected" for s in selections)
        out["early_reads"] = sum(s["reason"] == "selected" and s["origin"] == "early"
                                 for s in selections)
        out["recovery_reads"] = sum(r["recovery_reads"] for r in rows)
        if "outlines" in rows[0]:
            for key in ("outlines", "sections", "outline_full_reads", "invalid_sections"):
                out[key] = sum(row[key] for row in rows)
        out["selection_reasons"] = dict(Counter(s["reason"] for s in selections))
    return out


def compare(rows, control="baseline", candidate="mask-2"):
    """Compare matched attempts. A missing or failed API request is not a zero-cost solve."""
    pairs = {}
    for row in rows:
        key = row["case"], row["repetition"]
        pairs.setdefault(key, {})[row["strategy"]] = row
    valid = [p for p in pairs.values() if set(p) == {control, candidate} and
             all(r["status"] in ("completed", "turn_limit", "tool_limit", "incomplete")
                 for r in p.values())]
    summary = dict(pairs=len(valid), excluded=len(pairs) - len(valid),
                   masking_active=sum(p[candidate]["masked_requests"] > 0 for p in valid))
    if rows and rows[0]["model"] != "scripted-replay":
        outcomes = Counter()
        for pair in valid:
            solved = [name for name in (control, candidate) if pair[name]["success"] == 1]
            outcomes["both" if len(solved) == 2 else solved[0] if solved else "neither"] += 1
        summary["solved_by"] = dict(outcomes)
    metrics = ["total_cost", "input_tokens", "request_bytes"]
    if rows and "uncached_cost" in rows[0]:
        metrics.append("uncached_cost")
        if rows[0]["model"] != "scripted-replay" and valid:
            summary["solve_rate_delta"] = sum((p[candidate]["success"] == 1) -
                                              (p[control]["success"] == 1) for p in valid) / len(valid)
    for key in metrics:
        known = [p for p in valid if all(r.get(key) is not None for r in p.values())]
        base = sum(p[control][key] for p in known)
        masked = sum(p[candidate][key] for p in known)
        complete = base > 0 and len(known) == len(valid)
        changes = [1 - p[candidate][key] / p[control][key] for p in known if p[control][key] > 0]
        summary[key] = {
            "covered_pairs": len(known),
            "reduction_fraction": 1 - masked / base if complete else None,
            "median_pair_reduction": median(changes) if complete and len(changes) == len(valid) else None,
        }
    return summary
