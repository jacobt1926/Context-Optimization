STRATEGIES = ("baseline", "mask-2", "mask-2-batch")
WINDOW = 2


def build_context(full_history, strategy="baseline", *, batch_size=0):
    """The agent appends one contiguous batch of outputs after each response."""
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown strategy: {strategy}")
    context = full_history.copy()
    if strategy != "baseline":
        observations = [i for i, item in enumerate(context)
                        if isinstance(item, dict) and item.get("type") == "function_call_output"]
        keep = max(WINDOW, batch_size) if strategy == "mask-2-batch" else WINDOW
        for i in observations[:-keep]:
            context[i] = {**context[i], "output": "[older tool output omitted]"}
    return context
