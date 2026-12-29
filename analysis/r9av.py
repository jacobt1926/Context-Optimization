"""R9a-V. Compare plain full history with R9a on the frozen development cases."""
import argparse
import hashlib
import json
from contextlib import closing, nullcontext
from datetime import datetime, timezone
from pathlib import Path

from analysis import resume_r9a as resume
from analysis.experiment_08 import PROTOCOL_R9AV, audit, paired_plan
from benchmarks import __main__ as runner, validation as v
from database import initialize_database


def protocol():
    # The original benchmark code and task manifests retain their R9a fingerprint.
    digest = hashlib.sha256()
    for name in ("r9av.py", "resume_r9a.py", "experiment_08.py", "experiment_01.py", "experiment_07.py"):
        data = Path(__file__).with_name(name).read_bytes().replace(b"\r\n", b"\n")
        digest.update(name.encode() + b"\0" + data + b"\0")
    return dict(runner.r9a_config(), id="phase_a_r9av", strategies=["baseline", "r9a"],
                validation_sha256=digest.hexdigest())


def validate_protocol():
    if (not runner.matches_protocol("r9a", "r9a", 2, 42)
            or json.loads(PROTOCOL_R9AV.read_text(encoding="utf-8")) != protocol()):
        raise ValueError("Frozen R9a-V runner, SDK, cases or settings changed")


def fresh(live):
    plan = paired_plan("r9av", 2, 42)
    spec = protocol()
    config = dict(suite="r9av", strategy="r9av", protocol=spec["id"],
                  mode="live" if live else "offline", model=runner.MODEL if live else "scripted-replay",
                  revision=v.SUITE.revision, files=v.SUITE.files, packages=v.PACKAGES,
                  read_threshold=runner.THRESHOLD, offline_search_memoized=not live,
                  replay_batch_size=None if live else 1, planned=len(plan),
                  order=[[rep, case.name, arm] for rep, case, arm in plan],
                  pricing_usd_per_million=runner.pricing if live else None,
                  stop_after_attempt_usd=runner.STOP_USD if live else None)
    for key in ("sdk", "runner_sha256", "validation_sha256", "seed", "repeats", "max_calls",
                "max_turns", "timeout_seconds", "max_retries", "repositories", "selector",
                "min_bytes", "max_outline_bytes"):
        config[key] = spec[key]
    return dict(config=config, tasks=[]), plan, 0.0


def prepare(live):
    validate_protocol()
    if not live:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        return None, runner.EXPERIMENTS / f"offline-r9av-{stamp}", fresh(False)
    # A single paid study. Repeated invocations can only resume verified connection failures.
    dest = runner.EXPERIMENTS / "live-r9av"
    source = None
    while dest.exists():
        if not (dest / "report.json").is_file():
            raise ValueError(f"Run starting or missing checkpoint. Inspect {dest} before retrying")
        source = dest
        dest = source.with_name(source.name + "-continued")
    study = resume.checkpoint(source, suite="r9av") if source else fresh(True)
    return source, dest, study


def analyze(directory):
    result = audit(directory)
    (directory / "analysis.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Verified {result['attempts']} {result['mode']} attempts in {directory}")
    if result["mode"] == "live":
        for arm, totals in result["totals"].items():
            print(f"{arm}: {totals['solved']}/{totals['attempts']} solved, "
                  f"USD {totals['total_cost']:.6f}, {totals['input_tokens']:,} input tokens")
        comp = result["comparison"]
        print(f"Cost reduction {comp['total_cost']['reduction_fraction']:+.2%}, "
              f"solve-rate change {100*comp['solve_rate_delta']:+.2f} pp")
        print("Paired 95% intervals (fractions)", result["bootstrap_95"])
    else:
        for name, data in result["by_scenario"].items():
            change = data["comparisons"]["r9a_vs_baseline"]["request_bytes"]["reduction_fraction"]
            print(f"{name}: {change:+.2%} scripted request byte savings")


def run(live=False):
    source, dest, (report, plan, paid) = prepare(live)
    fastapi = runner.EXPERIMENTS / "r7-sources" / "fastapi"
    with v.sources(Path.home() / "lerobot", fastapi, None, not live, index_probes=not live) as roots:
        if live:
            runner.load_dotenv(runner.ROOT / ".env")
        session = runner.OpenAI(max_retries=runner.MAX_RETRIES, timeout=runner.TIMEOUT_SECONDS) if live else nullcontext()
        with session as client:
            dest.mkdir(parents=True, exist_ok=False)
            print(f"{report['config']['mode'].upper()} | {dest}", flush=True)
            with closing(initialize_database(dest / "runs.db")) as conn:
                if source:
                    resume.copy_prefix(source, conn, len(report["tasks"]))
                resume.remaining(conn, roots, dest, report, plan, paid, client)
    analyze(dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Start or resume the paid comparison")
    run(parser.parse_args().live)
