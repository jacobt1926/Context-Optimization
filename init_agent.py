import time

from dotenv import load_dotenv
from openai import OpenAI, OpenAIError


def send_prompt(client, prompt):
    start = time.perf_counter()
    response = client.responses.create(model="gpt-6-luna", input=prompt)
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


def prog_loop(client):
    while True:
        user_message = input("Type your prompt below, or type /bye to exit:\n").strip()
        if user_message == "/bye":
            break
        if not user_message:
            continue

        try:
            response, latency = send_prompt(client, user_message)
        except (OpenAIError, TimeoutError) as error:
            print(f"Request failed ({type(error).__name__}). Please try again.")
            continue

        print(f"Assistant:\n{response.output_text}")
        if response.usage is None:
            print(f"Token usage unavailable. Latency: {latency:.2f} s")
            continue
        display_metrics(extract_metrics(response.usage), latency)


def main():
    load_dotenv()
    try:
        client = OpenAI()
    except OpenAIError:
        print("Could not initialize OpenAI. Check OPENAI_API_KEY and client settings.")
        return
    with client:
        prog_loop(client)


if __name__ == "__main__":
    main()
