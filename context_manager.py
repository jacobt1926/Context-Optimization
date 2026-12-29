import json

FULL_HISTORY = ("baseline", "compact-search", "structural-read", "r6a", "r6b", "r8", "r9a")
STRATEGIES = (*FULL_HISTORY, "mask-2", "mask-2-batch", "keep-reads")
WINDOW = 2
OMITTED = "[older tool output omitted]"


def build_context(full_history, strategy="baseline", *, batch_size=0, read_positions=()):
    """The agent appends one contiguous batch of outputs after each response."""
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown strategy: {strategy}")
    context = full_history.copy()
    if strategy not in FULL_HISTORY:
        observations = [i for i, item in enumerate(context)
                        if isinstance(item, dict) and item.get("type") == "function_call_output"]
        keep = WINDOW if strategy == "mask-2" else max(WINDOW, batch_size)
        for i in observations[:-keep]:
            # Apply the window first. Retaining a read never promotes an older search.
            if strategy == "keep-reads" and i in read_positions:
                continue
            context[i] = {**context[i], "output": OMITTED}
    return context


def unpack_search(text):
    """Invert compact_search on search_files results, preserving whitespace and order."""
    if text == "{}":
        return {}
    result = {}
    for line in text.split("\n"):
        if line.startswith('"'):
            matches = []
            result[json.loads(line)] = matches
        else:
            number, body = line.split(":", 1)
            matches.append({"line": int(number), "match": body})
    return result


def compact_search(hits, original):
    """Format once before insertion. Paths are JSON strings, matches are single lines."""
    if not hits:
        return original
    lines = []
    for path, matches in hits.items():
        lines.append(json.dumps(path))
        lines.extend(f"{m['line']}:{m['match']}" for m in matches)
    text = "\n".join(lines)
    # Check exact JSON, including key order. Never send a lossy result.
    if json.dumps(unpack_search(text)) != original:
        raise ValueError("Search serialization failed its round trip")
    return text
