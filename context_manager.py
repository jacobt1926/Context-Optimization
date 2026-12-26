STRATEGIES = ("baseline", "mask-2", "mask-2-batch", "keep-reads")
WINDOW = 2
OMITTED = "[older tool output omitted]"


def build_context(full_history, strategy="baseline", *, batch_size=0, read_positions=()):
    """The agent appends one contiguous batch of outputs after each response."""
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown strategy: {strategy}")
    context = full_history.copy()
    if strategy != "baseline":
        observations = [i for i, item in enumerate(context)
                        if isinstance(item, dict) and item.get("type") == "function_call_output"]
        keep = WINDOW if strategy == "mask-2" else max(WINDOW, batch_size)
        for i in observations[:-keep]:
            # Apply the window first. Retaining a read never promotes an older search.
            if strategy == "keep-reads" and i in read_positions:
                continue
            context[i] = {**context[i], "output": OMITTED}
    return context
