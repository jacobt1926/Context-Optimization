"""Run a pinned suite. Offline by default. Live requests require --live."""
import argparse
import hashlib
import json
import random
from collections import Counter
from contextlib import closing, nullcontext
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI, __version__ as sdk_version

from context_manager import STRATEGIES
from database import initialize_database
from init_agent import EXPERIMENTS, MODEL, run_task
from metrics import pricing
from read_policy import ADAPTIVE, STRUCTURAL, THRESHOLD
from .cases import SUITES
from .replay import Replay
from .report import aggregate, compare, summarize
from .snapshot import snapshot
from . import validation

ROOT = Path(__file__).resolve().parents[1]
MAX_TURNS = 12
MAX_CALLS = 12
TIMEOUT_SECONDS = 60
MAX_RETRIES = 0
PROTOCOL = ROOT / "benchmarks" / "phase_a_v1.json"
PROTOCOL_V2 = PROTOCOL.with_name("phase_a_v2.json")
PROTOCOL_V3 = PROTOCOL.with_name("phase_a_v3.json")
PROTOCOL_V4 = PROTOCOL.with_name("phase_a_v4.json")
PROTOCOL_R7 = PROTOCOL.with_name("phase_a_r7.json")
PAIRS = {"adaptive": ADAPTIVE, "paired": ("baseline", "mask-2"), "compaction": ("baseline", "compact-search"),
         "structural": ("compact-search", "structural-read")}
TRIPLETS = {
    "r7": validation.ARMS,
    "three-way": ("baseline", "mask-2", "mask-2-batch"),
    "retention": ("baseline", "mask-2-batch", "keep-reads"),
}
STOP_USD = 0.75
REPLAY_BATCH = 4


def code_fingerprint():
    files = [ROOT / name for name in ("init_agent.py", "tools.py", "tool_registry.py",
                                     "context_manager.py", "database.py", "metrics.py",
                                     "structural_read.py", "read_policy.py")]
    files.extend(sorted((ROOT / "benchmarks").glob("*.py")))
    files.extend(sorted(validation.DATA.glob("*.json")))
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


def protocol_config():
    study = SUITES["lerobot-study"]
    return {
        "id": "phase_a_v4", "runner_sha256": code_fingerprint(),
        "base_commit": "78df2e0d0e59c3a2ef911b0aef7e2897d271a26c",
        "strategies": list(PAIRS["compaction"]), "offline_batch_size": 1,
        "offline_search_first": True,
        "stop_after_attempt_usd": STOP_USD,
        "model": MODEL, "openai_sdk": sdk_version, "max_turns": MAX_TURNS,
        "max_tool_calls": MAX_CALLS, "timeout_seconds": TIMEOUT_SECONDS,
        "max_retries": MAX_RETRIES,
        "pricing_usd_per_million": pricing,
        "tool_time": "perf_counter seconds around execute_tool",
        "observation_size": "UTF-8 bytes of original function_call_output.output",
        "runs": {"lerobot-study": dict(revision=study.revision, files=study.files,
                                       cases=[c.name for c in study.cases], strategy="compaction",
                                       repeats=4, seed=42)},
    }


def r7_config():
    return dict(id="phase_a_r7", runner_sha256=code_fingerprint(), model=MODEL,
                sdk=sdk_version, strategies=list(validation.ARMS), seed=42, repeats=2,
                max_turns=MAX_TURNS, max_calls=MAX_CALLS, timeout_seconds=TIMEOUT_SECONDS,
                max_retries=MAX_RETRIES, pricing_usd_per_million=pricing,
                stop_after_attempt_usd=STOP_USD, selector="r6-v2-field-aware-first-read",
                threshold=THRESHOLD, repositories=validation.REVISIONS,
                target_cost_reduction=0.15, max_solve_rate_loss=0.05)


def matches_protocol(name, strategy, repeats, seed):
    if name == "r7":
        return ((strategy, repeats, seed) == ("r7", 2, 42)
                and PROTOCOL_R7.is_file()
                and json.loads(PROTOCOL_R7.read_text(encoding="utf-8")) == r7_config())
    frozen = json.loads(PROTOCOL_V4.read_text(encoding="utf-8"))
    spec = frozen["runs"].get(name)
    return (spec is not None and (strategy, repeats, seed) ==
            (spec["strategy"], spec["repeats"], spec["seed"]) and frozen == protocol_config())


def schedule(cases, repetitions, strategy, seed):
    if strategy == "r7":
        yield from validation.schedule(cases, repetitions, seed)
        return
    rng = random.Random(seed)
    order = list(cases)
    rng.shuffle(order)
    # Alternate rotation direction within each evidence group. In three passes
    # every arm occupies each position once per question.
    offsets = Counter()
    groups = {}
    rotations = []
    group_indices = []
    triplet = TRIPLETS.get(strategy, ())
    for case in order:
        group_offset = groups.setdefault(case.group, len(groups))
        i = offsets[case.group]
        offsets[case.group] += 1
        group_indices.append(i)
        rotations.append((group_offset + i // 2, triplet if i % 2 == 0 else triplet[::-1]))
    for repetition in range(repetitions):
        for index, case in enumerate(order):
            if triplet:
                offset, cycle = rotations[index]
                start = (offset + repetition) % len(cycle)
                arms = cycle[start:] + cycle[:start]
            elif strategy in PAIRS:
                arms = PAIRS[strategy]
                position = group_indices[index] if strategy in ("compaction", "structural", "adaptive") else index
                if (position + repetition + seed) % 2:
                    arms = arms[::-1]
            else:
                arms = (strategy,)
            for arm in arms:
                yield repetition + 1, case, arm


def run_suite(conn, directory, suite_name, strategy, repeats, seed, client=None, *, roots=None):
    r7 = suite_name == "r7"
    if r7 != (strategy == "r7") or (r7 and not roots):
        raise ValueError("R7 requires the three-arm strategy and pinned sources")
    suite = validation.SUITE if r7 else SUITES[suite_name]
    live = client is not None
    three_way = strategy in TRIPLETS
    batch = REPLAY_BATCH if three_way and not r7 else 1
    pair = PAIRS.get(strategy)
    width = 3 if three_way else 2 if pair else 1
    structural = strategy in ("structural", "adaptive", "r7", *STRUCTURAL)
    search_first = structural or strategy in ("compaction", "compact-search")
    guarded = live and (three_way or search_first)
    model = MODEL if live else "scripted-replay"
    config = dict(mode="live" if live else "offline", model=model, sdk=sdk_version,
                  suite=suite_name, revision=suite.revision, files=suite.files, strategy=strategy,
                  repeats=repeats, seed=seed, max_turns=MAX_TURNS, max_calls=MAX_CALLS,
                  runner_sha256=code_fingerprint(), timeout_seconds=TIMEOUT_SECONDS, max_retries=MAX_RETRIES,
                  protocol=None,
                  replay_batch_size=None if live else batch,
                  stop_after_attempt_usd=STOP_USD if guarded else None,
                  pricing_usd_per_million=pricing if live else None)
    if matches_protocol(suite_name, strategy, repeats, seed):
        config["protocol"] = "phase_a_r7" if r7 else "phase_a_v4"
    if structural:
        config["read_threshold"] = THRESHOLD
        config["selector"] = "explicit-or-prompt-or-two-queries"
    if strategy in ("adaptive", "r7", *ADAPTIVE):
        config["selector"] = "r6-v2-field-aware-first-read"
    if r7:
        config.update(repositories=validation.REVISIONS, packages=validation.PACKAGES,
                      offline_search_memoized=not live)
    results = []
    plan = list(schedule(suite.cases, repeats, strategy, seed))
    config["planned"] = len(plan)
    config["order"] = [(rep, case.name, arm) for rep, case, arm in plan]
    report_path = directory / "report.json"
    for index, (rep, case, arm) in enumerate(plan):
        driver = client if live else Replay(case, batch, search_first=search_first)
        if r7 and not live:
            driver.search = validation.probe_word(case.question)
        with validation.scope(roots, case) if r7 else nullcontext():
            result = run_task(conn, driver, case.prompt, strategy=arm, model=model,
                              max_turns=MAX_TURNS, max_tool_calls=MAX_CALLS,
                              grader=case.grade if live else None)
        row = summarize(conn, result.task_id)
        row.update(case=case.name, group=case.group, repetition=rep, error_type=result.error)
        if arm in STRUCTURAL:
            row["selections"] = result.selections
        if r7:
            row["repository"] = case.name.split("/")[0]
            row["recovery_reads"] = validation.recoveries(conn, row)
            row["uncached_cost"] = None
            if row["input_tokens"] is not None and row["output_tokens"] is not None:
                row["uncached_cost"] = (row["input_tokens"] * pricing["ordinary input"]
                                        + row["output_tokens"] * pricing["output"]) / 1_000_000
        row["position"] = index % width + 1
        row["hidden_on_arrival"] = result.hidden_on_arrival
        row["first_presentations"] = sum(c["turn_number"] < row["turns"] and c["status"] != "requested"
                                         for c in row["tool_calls"])
        if live:
            row["answer"] = result.response.output_text if result.response is not None else None
            row["served_model"] = getattr(result.response, "model", None)
            if result.status in ("api_error", "timeout"):
                row["total_cost"] = None
                if r7:
                    row["uncached_cost"] = None
            detail = f"{result.status} score={result.success} USD={row['total_cost']}"
        else:
            if (result.status != "completed" or row["calls_executed"] != len(case.reads) + int(search_first)
                    or (r7 and row["calls_error"])):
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
        if three_way:
            report["comparisons"] = {
                f"{candidate}_vs_{control}": compare(
                    [r for r in results if r["strategy"] in (control, candidate)], control, candidate)
                for control, candidate in combinations(TRIPLETS[strategy], 2)
            }
        if pair:
            report["comparison"] = compare(results, *pair)
            report["by_group"] = {
                group: compare([r for r in results if r["group"] == group], *pair)
                for group in sorted({r["group"] for r in results})
            }
        if result.status in ("api_error", "timeout"):
            report["stop_reason"] = result.error or result.status
        elif arm != "mask-2" and result.hidden_on_arrival:
            report["stop_reason"] = "Unexpected hidden output on first presentation"
        elif search_first and row["masked_requests"]:
            report["stop_reason"] = "Unexpected masking in full history"
        elif live and search_first and row["served_model"] not in (None, model):
            report["stop_reason"] = "Unexpected served model"
        elif guarded and row["total_cost"] is None:
            report["stop_reason"] = "Unknown cost"
        elif guarded and sum(r["total_cost"] for r in results) >= STOP_USD and len(results) < len(plan):
            report["stop_reason"] = "Estimated spend threshold reached"
        if r7 and ("stop_reason" in report or len(results) == len(plan)):
            report["by_repository"] = validation.breakdown(results, "repository")
            report["by_group"] = validation.breakdown(results, "group")
        pending = report_path.with_suffix(".tmp")
        pending.write_text(json.dumps(report, indent=2), encoding="utf-8")
        pending.replace(report_path)
        if "stop_reason" in report:
            print(f"Stopped: {report['stop_reason']}. Partial results only.")
            break
    if not live and pair and "stop_reason" not in report:
        full = totals[pair[0]]["request_bytes"]
        candidate = totals[pair[1]]["request_bytes"]
        print(f"Scripted request size: {full:,} vs {candidate:,} bytes ({1 - candidate/full:.1%} reduction).")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=(*SUITES, "r7"), default="agent")
    parser.add_argument("--fastapi", type=Path, help="R7 FastAPI package directory")
    parser.add_argument("--pandas", type=Path, help="R7 pandas package directory")
    parser.add_argument("--repo", type=Path, help="Local Git checkout containing the pinned revision")
    parser.add_argument("--live", action="store_true", help="Use the paid API instead of replay")
    parser.add_argument("--frozen", action="store_true", help="Require the pinned Phase A settings and code")
    parser.add_argument("--strategy", choices=(*STRATEGIES, *PAIRS, *TRIPLETS))
    parser.add_argument("--repeats", type=int)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    r7 = args.suite == "r7"
    if args.repeats is None:
        args.repeats = 2 if r7 else 1
    if r7:
        args.strategy = args.strategy or "r7"
        args.repo = args.repo or Path.home() / "lerobot"
        cached = EXPERIMENTS / "r7-sources" / "fastapi"
        if not args.fastapi and cached.exists():
            args.fastapi = cached
        if args.strategy != "r7" or args.repeats != 2 or args.seed != 42:
            parser.error("R7 requires strategy r7, two repetitions and seed 42")
    elif args.strategy == "r7" or args.fastapi or args.pandas:
        parser.error("These options require --suite r7")
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    if args.suite != "agent" and not args.repo:
        parser.error("Specify --repo for this suite")
    strategy = args.strategy or ("baseline" if args.live else "paired")
    if (args.frozen or (r7 and args.live)) and not matches_protocol(args.suite, strategy, args.repeats, args.seed):
        parser.error(f"Settings, source files or SDK differ from {PROTOCOL_R7 if r7 else PROTOCOL_V4}")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    mode = "live" if args.live else "offline"
    directory = EXPERIMENTS / f"{mode}-{args.suite}-{stamp}"
    source = (validation.sources(args.repo, args.fastapi, args.pandas, not args.live)
              if r7 else snapshot(args.repo or ROOT, SUITES[args.suite]))
    with source as roots:
        if args.live:
            load_dotenv(ROOT / ".env")
        session = OpenAI(max_retries=MAX_RETRIES, timeout=TIMEOUT_SECONDS) if args.live else nullcontext(None)
        directory.mkdir(parents=True)
        print(f"{mode.upper()} | {directory}")
        with session as client, closing(initialize_database(directory / "runs.db")) as conn:
            report = run_suite(conn, directory, args.suite, strategy, args.repeats, args.seed, client,
                               roots=roots if r7 else None)
        if "stop_reason" in report:
            raise SystemExit(1)
    if args.live and report["config"]["protocol"] == "phase_a_v4":
        from analysis.experiment_04 import save_analysis
        save_analysis(directory)


if __name__ == "__main__":
    main()
