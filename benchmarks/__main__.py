"""Run a pinned suite. Offline by default. Live requests require --live."""
import argparse
import hashlib
import json
import random
from contextlib import closing, nullcontext
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI, __version__ as sdk_version

from context_manager import STRATEGIES, WINDOW
from database import initialize_database
from init_agent import EXPERIMENTS, MODEL, run_task
from metrics import pricing
from .cases import SUITES
from .replay import Replay
from .report import aggregate, compare, summarize
from .snapshot import snapshot

ROOT = Path(__file__).resolve().parents[1]
MAX_TURNS = 12
MAX_CALLS = 12
TIMEOUT_SECONDS = 60
MAX_RETRIES = 0
PROTOCOL = ROOT / "benchmarks" / "phase_a_v1.json"


def code_fingerprint():
    files = [ROOT / name for name in ("init_agent.py", "tools.py", "tool_registry.py",
                                     "context_manager.py", "database.py", "metrics.py")]
    files.extend(sorted((ROOT / "benchmarks").glob("*.py")))
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


def protocol_config():
    return {
        "id": "phase_a_v1", "runner_sha256": code_fingerprint(),
        "model": MODEL, "openai_sdk": sdk_version, "max_turns": MAX_TURNS,
        "max_tool_calls": MAX_CALLS, "timeout_seconds": TIMEOUT_SECONDS,
        "max_retries": MAX_RETRIES, "window_outputs": WINDOW,
        "pricing_usd_per_million": pricing,
        "tool_time": "perf_counter seconds around execute_tool",
        "observation_size": "UTF-8 bytes of original function_call_output.output",
        "runs": {
            name: dict(revision=SUITES[name].revision, files=SUITES[name].files,
                       cases=[c.name for c in SUITES[name].cases], strategy=arm,
                       repeats=reps, seed=42)
            for name, arm, reps in (("lerobot", "baseline", 1), ("lerobot-study", "paired", 2))
        },
    }


def matches_protocol(name, strategy, repeats, seed):
    frozen = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    spec = frozen["runs"].get(name)
    return (spec is not None and (strategy, repeats, seed) ==
            (spec["strategy"], spec["repeats"], spec["seed"]) and frozen == protocol_config())


def schedule(cases, repetitions, strategy, seed):
    rng = random.Random(seed)
    order = list(cases)
    rng.shuffle(order)
    for repetition in range(repetitions):
        for index, case in enumerate(order):
            arms = STRATEGIES if strategy == "paired" else (strategy,)
            if (index + repetition + seed) % 2:
                arms = arms[::-1]
            for arm in arms:
                yield repetition + 1, case, arm


def run_suite(conn, directory, suite_name, strategy, repeats, seed, client=None):
    suite = SUITES[suite_name]
    live = client is not None
    model = MODEL if live else "scripted-replay"
    config = dict(mode="live" if live else "offline", model=model, sdk=sdk_version,
                  suite=suite_name, revision=suite.revision, files=suite.files, strategy=strategy,
                  repeats=repeats, seed=seed, max_turns=MAX_TURNS, max_calls=MAX_CALLS,
                  runner_sha256=code_fingerprint(), timeout_seconds=TIMEOUT_SECONDS, max_retries=MAX_RETRIES,
                  protocol="phase_a_v1" if matches_protocol(suite_name, strategy, repeats, seed) else None,
                  pricing_usd_per_million=pricing if live else None)
    results = []
    plan = list(schedule(suite.cases, repeats, strategy, seed))
    config["planned"] = len(plan)
    config["order"] = [(rep, case.name, arm) for rep, case, arm in plan]
    report_path = directory / "report.json"
    for rep, case, arm in plan:
        driver = client if live else Replay(case)
        result = run_task(conn, driver, case.prompt, strategy=arm, model=model,
                          max_turns=MAX_TURNS, max_tool_calls=MAX_CALLS,
                          grader=case.grade if live else None)
        row = summarize(conn, result.task_id)
        row.update(case=case.name, group=case.group, repetition=rep, error_type=result.error)
        if live:
            row["answer"] = result.response.output_text if result.response is not None else None
            row["served_model"] = getattr(result.response, "model", None)
            if result.status in ("api_error", "timeout"):
                row["total_cost"] = None
            detail = f"{result.status} score={result.success} USD={row['total_cost']}"
        else:
            if result.status != "completed" or row["calls_executed"] != len(case.reads):
                raise RuntimeError(f"Replay failed for {case.name}")
            row["request_bytes"] = sum(driver.sizes)
            row["bytes_by_turn"] = driver.sizes
            detail = f"{row['request_bytes']:,} bytes (offline)"
        results.append(row)
        tools = row["tool_totals"]
        print(f"{rep} {case.name:12} {arm:9} {detail} | {tools['timed']} calls, "
              f"{tools['execution_seconds']:.3f}s, {tools['observation_bytes']:,} observation bytes", flush=True)
        totals = {key: aggregate([r for r in results if r["strategy"] == key])
                  for key in dict.fromkeys(r["strategy"] for r in results)}
        report = dict(config=config, totals=totals, tasks=results)
        if strategy == "paired":
            report["comparison"] = compare(results)
            report["by_group"] = {
                group: compare([r for r in results if r["group"] == group])
                for group in sorted({r["group"] for r in results})
            }
        pending = report_path.with_suffix(".tmp")
        pending.write_text(json.dumps(report, indent=2), encoding="utf-8")
        pending.replace(report_path)
        if result.status in ("api_error", "timeout"):
            print(f"Stopped: {result.error or result.status}. Partial results only.")
            break
    if not live and strategy == "paired":
        full = totals["baseline"]["request_bytes"]
        masked = totals["mask-2"]["request_bytes"]
        print(f"Scripted request size: {full:,} vs {masked:,} bytes ({1 - masked/full:.1%} reduction).")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=SUITES, default="agent")
    parser.add_argument("--repo", type=Path, help="Local Git checkout containing the pinned revision")
    parser.add_argument("--live", action="store_true", help="Use the paid API instead of replay")
    parser.add_argument("--frozen", action="store_true", help="Require the pinned Phase A settings and code")
    parser.add_argument("--strategy", choices=(*STRATEGIES, "paired"))
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    if args.suite != "agent" and not args.repo:
        parser.error("Specify --repo for this suite")
    strategy = args.strategy or ("baseline" if args.live else "paired")
    if args.frozen and not matches_protocol(args.suite, strategy, args.repeats, args.seed):
        parser.error("Settings, source files or SDK differ from benchmarks/phase_a_v1.json")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    mode = "live" if args.live else "offline"
    directory = EXPERIMENTS / f"{mode}-{args.suite}-{stamp}"
    with snapshot(args.repo or ROOT, SUITES[args.suite]):
        if args.live:
            load_dotenv(ROOT / ".env")
        session = OpenAI(max_retries=MAX_RETRIES, timeout=TIMEOUT_SECONDS) if args.live else nullcontext(None)
        directory.mkdir(parents=True)
        print(f"{mode.upper()} | {directory}")
        with session as client, closing(initialize_database(directory / "runs.db")) as conn:
            report = run_suite(conn, directory, args.suite, strategy, args.repeats, args.seed, client)
        if any(r["status"] in ("api_error", "timeout") for r in report["tasks"]):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
