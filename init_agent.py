import json
import time

from dotenv import load_dotenv
from openai import OpenAI, OpenAIError
from tool_registry import tool_schemas, execute_tool

history = []


def send_prompt(client, history):
    start = time.perf_counter()
    response = client.responses.create(model="gpt-6-luna", input=history.copy(), tools=tool_schemas)
    return response, time.perf_counter() - start

def extract_metrics(usage):
    cached = usage.input_tokens_details.cached_tokens
    writes = getattr(usage.input_tokens_details, "cache_write_tokens", None)
    ordinary = None
    if cached is not None and writes is not None:
        ordinary = usage.input_tokens - cached - writes

    return {
        "input_tokens": usage.input_tokens,
        "cached_tokens": cached,
        "cache_write_tokens": writes,
        "ordinary_input_tokens": ordinary,
        "output_tokens": usage.output_tokens,
        "reasoning_tokens": usage.output_tokens_details.reasoning_tokens,
        "total_tokens": usage.total_tokens,
    }


def display_metrics(metrics, latency):
    print("---------- Usage Report ---------")
    for name, value in metrics.items():
        label = name.replace("_", " ").capitalize().replace("Cache write", "Cache-write")
        print(f"{label}: {value if value is not None else 'unavailable'}")
    print(f"Latency: {latency:.2f} s")
    print("--------------------------------")


def run_agent(client, prompt, history, max_turns=10, max_tool_calls=20):

    history.append({"role": "user", "content": prompt})

    calls_used = 0
    for turn in range(1, max_turns + 1):
        try:
            response, latency = send_prompt(client, history)
        except (OpenAIError, TimeoutError) as error:
            print(f"Request failed ({type(error).__name__}). Please try again.")
            return

        if response.usage is None:
            print(f"Token usage unavailable. Latency: {latency:.2f} s")
        else:
            display_metrics(extract_metrics(response.usage), latency)

        # Preserve each call and its ID before adding any tool results.
        history.extend(response.output)
        calls = [item for item in response.output if item.type == "function_call"]
        if not calls:
            print(f"Assistant:\n{response.output_text}")
            return response

        limit_hit = False
        for call in calls:
            if calls_used >= max_tool_calls:
                result = {"error": "Tool call limit reached."}
                limit_hit = True
            else:
                calls_used += 1
                print(f"[Turn {turn}] Tool: {call.name}")
                result = execute_tool(call.name, call.arguments)

            history.append({
                "type": "function_call_output",
                "call_id": call.call_id,
                "output": result if isinstance(result, str) else json.dumps(result),
            })

        if limit_hit:
            print("Tool call limit reached.")
            return

    print("Inference turn limit reached.")


def main():
    load_dotenv()
    try:
        client = OpenAI()
    except OpenAIError:
        print("Could not initialize OpenAI. Check OPENAI_API_KEY and client settings.")
        return
    with client:
        while True:
            user_message = input("Type your prompt below, or type /bye to exit:\n").strip()
            if user_message == "/bye":
                break
            else:
                run_agent(client, user_message, history)


if __name__ == "__main__":
    main()
