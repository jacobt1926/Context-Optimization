STRATEGIES = ("baseline", "mask-2")
WINDOW = 2


def build_context(full_history, strategy="baseline"):
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown strategy: {strategy}")
    context = full_history.copy()
    if strategy == "mask-2":
        observations = [i for i, item in enumerate(context)
                        if isinstance(item, dict) and item.get("type") == "function_call_output"]
        for i in observations[:-WINDOW]:
            context[i] = {**context[i], "output": "[older tool output omitted]"}
    return context
