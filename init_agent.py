import json
import time
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv
from openai import APITimeoutError, OpenAI, OpenAIError

import database
from context_manager import build_context, compact_search
from metrics import calculate_cost
from read_policy import ADAPTIVE, OUTLINE, STRUCTURAL, AdaptivePolicy, ReadPolicy
from outline_read import OutlinePolicy, RangePolicy
from tool_registry import execute_tool, outline_schemas, range_schemas, structural_schemas, tool_schemas

MODEL = "gpt-6-luna"
EXPERIMENTS = Path(__file__).resolve().parent / "experiments"


@dataclass
class TaskResult:
    task_id: int
    status: str
    response: object = None
    success: int | None = None
    error: str | None = None
    hidden_on_arrival: list[str] = field(default_factory=list)
    selections: list[dict] = field(default_factory=list)


def send_prompt(client, history, strategy="baseline", model=MODEL, *, batch_size=0, read_positions=()):
    start = time.perf_counter()
    context = build_context(history, strategy, batch_size=batch_size, read_positions=read_positions)
    if strategy == "keep-reads" and any(context[i] != history[i] for i in read_positions):
        raise RuntimeError("Successful file read hidden from outgoing request")
    sent = time.perf_counter()
    schemas = structural_schemas if strategy in STRUCTURAL else tool_schemas
    if strategy == "r8":
        schemas = outline_schemas
    elif strategy == "r9a":
        schemas = range_schemas
    response = client.responses.create(model=model, input=context, tools=schemas)
    elapsed = time.perf_counter() - sent
    # Compare the actual outgoing payload with the raw batch, including empty results.
    hidden = [history[i]["call_id"] for i in range(-batch_size, 0)
              if context[i]["output"] != history[i]["output"]]
    return response, sent - start, elapsed, hidden


def extract_metrics(usage):
    details = getattr(usage, "input_tokens_details", None)
    cached = getattr(details, "cached_tokens", None)
    writes = getattr(details, "cache_write_tokens", None)
    inputs = getattr(usage, "input_tokens", None)
    ordinary = None
    if None not in (inputs, cached, writes):
        ordinary = inputs - cached - writes

    metrics = {
        "input_tokens": inputs,
        "cached_tokens": cached,
        "cache_write_tokens": writes,
        "ordinary_input_tokens": ordinary,
        "output_tokens": getattr(usage, "output_tokens", None),
        "reasoning_tokens": getattr(getattr(usage, "output_tokens_details", None), "reasoning_tokens", None),
        "total_tokens": getattr(usage, "total_tokens", None),
    }
    costs = calculate_cost(metrics)
    # This project's price table covers short-context Luna requests only.
    if inputs is not None and inputs > 272_000:
        costs = dict.fromkeys(costs)
    return metrics, costs


def display_metrics(metrics, cost_dict, context_latency, response_latency, total_latency):
    print("---------- Usage Report ---------\n")
    for name, value in metrics.items():
        label = name.replace("_", " ").capitalize().replace("Cache write", "Cache-write")
        print(f"{label}: {value if value is not None else 'unavailable'}")
    print("-------- Latency Report --------\n")
    print(f"Context latency: {context_latency * 1000:.4f} ms")
    print(f"Response latency: {response_latency:.2f} s")
    print(f"Total latency: {total_latency:.2f} s")
    print("---------- Cost Report ---------\n")
    for name, amount in cost_dict.items():
        label = name.replace("_", " ").capitalize()
        formatted = "unavailable" if amount is None else f"${amount:.9f}"
        print(f"{label}: {formatted}")
    print("--------------------------------")


def run_task(conn, client, prompt, *, history=None, strategy="baseline", model=MODEL,
             max_turns=10, max_tool_calls=20, grader=None, verbose=False):
    """Own one task and its transactions. Benchmarks omit history for a fresh run."""
    if history is None:
        history = []
    start = time.perf_counter()
    task_id = database.create_task(conn, prompt, strategy, model)
    result = TaskResult(task_id, "error")
    policy = ReadPolicy(prompt) if strategy == "structural-read" else None
    if strategy in ADAPTIVE:
        policy = AdaptivePolicy(prompt, early=strategy == "r6b")
    elif strategy == "r8":
        policy = OutlinePolicy(prompt)
    elif strategy == "r9a":
        policy = RangePolicy(prompt)
    calls_used = 0
    batch_size = 0
    read_positions = set()
    history.append({"role": "user", "content": prompt})
    try:
        for turn in range(1, max_turns + 1):
            response, context_time, api_time, hidden = send_prompt(
                client, history, strategy, model, batch_size=batch_size, read_positions=read_positions)
            result.hidden_on_arrival.extend(hidden)
            metrics, costs = extract_metrics(response.usage)
            if verbose:
                display_metrics(metrics, costs, context_time, api_time, context_time + api_time)
            calls = [item for item in response.output if item.type == "function_call"]
            # Leave room for both a follow-up tool request and a final answer.
            can_expand = turn + 2 <= max_turns and calls_used + len(calls) < max_tool_calls
            outputs = []
            pending_searches = []
            pending_reads = []
            limited = False
            state = getattr(response, "status", "completed")
            # Never keep a write transaction open across model requests.
            with conn:
                turn_id = database.log_turn(conn, task_id, turn, metrics, costs, context_time, api_time)
                for call in calls:
                    execution_seconds = observation_bytes = formatted_bytes = None
                    if state != "completed":
                        status = "requested"
                    elif calls_used >= max_tool_calls:
                        status = "blocked"
                        output = {"error": "Tool call limit reached."}
                        limited = True
                    else:
                        calls_used += 1
                        if verbose:
                            print(f"[Turn {turn}] Tool: {call.name}")
                        tool_start = time.perf_counter()
                        if policy and call.name == "read_file":
                            output = execute_tool(call.name, call.arguments, structural=True,
                                                  ranges=strategy == "r9a")
                        else:
                            output = execute_tool(call.name, call.arguments)
                        execution_seconds = time.perf_counter() - tool_start
                        failed = isinstance(output, dict) and isinstance(output.get("error"), str)
                        status = "error" if failed else "executed"
                    if status != "requested":
                        if strategy == "keep-reads" and call.name == "read_file" and status == "executed":
                            # Record original history positions locally, outside the API payload.
                            read_positions.add(len(history) + len(response.output) + len(outputs))
                        text = output if isinstance(output, str) else json.dumps(output)
                        observation_bytes = len(text.encode("utf-8"))
                        if status == "executed" and policy and call.name == "read_file":
                            args = json.loads(call.arguments)
                            options = {"can_expand": can_expand} if strategy in OUTLINE else {}
                            if strategy == "r9a" and "start_line" in args:
                                options.update(start_line=args["start_line"], end_line=args["end_line"])
                            selection, origin = policy.choose(text, args["path"], args.get("symbol"), **options)
                            text = selection.text
                            execution_seconds = time.perf_counter() - tool_start
                            result.selections.append(dict(call_id=call.call_id, origin=origin,
                                                          reason=selection.reason))
                            if strategy in ADAPTIVE or strategy in OUTLINE:
                                pending_reads.append((args["path"], selection.reason))
                                result.selections[-1]["symbol"] = args.get("symbol")
                        if status == "executed" and call.name == "search_files" and (
                                strategy == "compact-search" or policy):
                            text = compact_search(output, text)
                            if policy:
                                pending_searches.append((json.loads(call.arguments)["query"], output))
                        formatted_bytes = len(text.encode("utf-8"))
                        outputs.append({
                            "type": "function_call_output", "call_id": call.call_id,
                            "output": text,
                        })
                    database.log_tool_call(conn, turn_id, call.call_id, call.name, call.arguments, status,
                                           execution_seconds=execution_seconds, observation_bytes=observation_bytes,
                                           formatted_bytes=formatted_bytes)

            if state != "completed":
                result.status = "incomplete" if state == "incomplete" else "api_error"
                break
            # Other calls in this response cannot see these results yet.
            for path, reason in pending_reads:
                if strategy in OUTLINE:
                    policy.record_result(path, reason)
                else:
                    policy.record(path, reason == "selected")
            for query, hits in pending_searches:
                policy.observe(query, hits)
            history.extend(response.output)
            history.extend(outputs)
            batch_size = len(outputs)
            if limited:
                result.status = "tool_limit"
                break
            if not calls:
                if grader is not None:
                    result.success = int(grader(response.output_text))
                result.response = response
                result.status = "completed"
                break
        else:
            result.status = "turn_limit"
    except (TimeoutError, OpenAIError) as exc:
        result.error = type(exc).__name__
        result.status = "timeout" if isinstance(exc, (TimeoutError, APITimeoutError)) else "api_error"
    except KeyboardInterrupt:
        result.status = "interrupted"
        raise
    finally:
        database.finish_task(conn, task_id, result.status, time.perf_counter() - start, result.success)
    return result


def run_agent(client, prompt, history, max_turns=10, max_tool_calls=20, *, conn=None):
    """Interactive interface. Keep the original response return value."""
    if conn is None:
        with closing(database.initialize_database(":memory:")) as temporary:
            return run_agent(client, prompt, history, max_turns, max_tool_calls, conn=temporary)
    result = run_task(conn, client, prompt, history=history, verbose=True,
                      max_turns=max_turns, max_tool_calls=max_tool_calls)
    if result.response is not None:
        print(f"Assistant:\n{result.response.output_text}")
    else:
        print(f"Agent stopped: {result.status} {result.error or ''}")
    return result.response


def main():
    load_dotenv()
    try:
        client = OpenAI()
    except OpenAIError:
        print("Could not initialize OpenAI. Check OPENAI_API_KEY and client settings.")
        return
    EXPERIMENTS.mkdir(exist_ok=True)
    history = []
    print("Interactive prompts and tool arguments are logged locally in experiments/interactive.db")
    with client, closing(database.initialize_database(EXPERIMENTS / "interactive.db")) as conn:
        while True:
            prompt = input("Type your prompt below, or type /bye to exit:\n").strip()
            if prompt == "/bye":
                break
            run_agent(client, prompt, history, conn=conn)


if __name__ == "__main__":
    main()
