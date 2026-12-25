pricing = {
    "ordinary input": 0.1,
    "cached input": 0.01,
    "cache writes": 0.125,
    "output": 0.5
}

def calculate_cost(metrics):
    counts = {
        "ordinary_input_cost": (metrics.get("ordinary_input_tokens"), pricing["ordinary input"]),
        "cached_input_cost": (metrics.get("cached_tokens"), pricing["cached input"]),
        "cache_write_cost": (metrics.get("cache_write_tokens"), pricing["cache writes"]),
        "output_cost": (metrics.get("output_tokens"), pricing["output"]),
    }
    costs = {
        name: None if tokens is None else tokens * rate / 1_000_000
        for name, (tokens, rate) in counts.items()
    }
    costs["total_cost"] = None if None in costs.values() else sum(costs.values())
    return costs
