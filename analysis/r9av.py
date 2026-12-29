"""Compare full history with R9a on development or held-out questions."""
import argparse
import hashlib
import json
from contextlib import closing, nullcontext
from datetime import datetime, timezone
from pathlib import Path

from analysis import resume_r9a as resume
from analysis.experiment_08 import VALIDATIONS, audit, dataset, paired_plan
from benchmarks import __main__ as runner, validation as v
from database import initialize_database


def protocol(suite="r9av"):
    # The original benchmark code and task manifests retain their R9a fingerprint.
    digest = hashlib.sha256()
    for name in ("r9av.py", "resume_r9a.py", "experiment_08.py", "experiment_01.py", "experiment_07.py"):
        data = Path(__file__).with_name(name).read_bytes().replace(b"\r\n", b"\n")
        digest.update(name.encode() + b"\0" + data + b"\0")
    data = dataset(suite)
    if suite == "r9ah":
        for path in [data.DATA / "__init__.py", *sorted(data.DATA.glob("*.json"))]:
            digest.update(path.name.encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return dict(runner.r9a_config(), id=VALIDATIONS[suite].stem, strategies=["baseline", "r9a"],
                repositories=data.REVISIONS,
                validation_sha256=digest.hexdigest())


def validate_protocol(suite="r9av"):
    if (not runner.matches_protocol("r9a", "r9a", 2, 42)
            or json.loads(VALIDATIONS[suite].read_text(encoding="utf-8")) != protocol(suite)):
        raise ValueError("Frozen validation runner, SDK, cases or settings changed")


def fresh(live, suite="r9av"):
    data = dataset(suite)
    plan = paired_plan(suite, 2, 42)
    spec = protocol(suite)
    config = dict(suite=suite, strategy=suite, protocol=spec["id"],
                  mode="live" if live else "offline", model=runner.MODEL if live else "scripted-replay",
                  revision=data.SUITE.revision, files=data.SUITE.files, packages=data.PACKAGES,
                  read_threshold=runner.THRESHOLD, offline_search_memoized=not live and suite != "r9ah",
                  replay_batch_size=None if live else 1, planned=len(plan),
                  order=[[rep, case.name, arm] for rep, case, arm in plan],
                  pricing_usd_per_million=runner.pricing if live else None,
                  stop_after_attempt_usd=runner.STOP_USD if live else None)
    for key in ("sdk", "runner_sha256", "validation_sha256", "seed", "repeats", "max_calls",
                "max_turns", "timeout_seconds", "max_retries", "repositories", "selector",
                "min_bytes", "max_outline_bytes"):
        config[key] = spec[key]
    return dict(config=config, tasks=[]), plan, 0.0


def prepare(live, suite="r9av"):
    validate_protocol(suite)
    if not live:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        return None, runner.EXPERIMENTS / f"offline-{suite}-{stamp}", fresh(False, suite)
    # A single paid study. Repeated invocations can only resume verified connection failures.
    dest = runner.EXPERIMENTS / f"live-{suite}"
    source = None
    while dest.exists():
        if not (dest / "report.json").is_file():
            raise ValueError(f"Run starting or missing checkpoint. Inspect {dest} before retrying")
        source = dest
        dest = source.with_name(source.name + "-continued")
    study = resume.checkpoint(source, suite=suite) if source else fresh(True, suite)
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


def run(live=False, suite="r9av"):
    source, dest, (report, plan, paid) = prepare(live, suite)
    fastapi = runner.EXPERIMENTS / "r7-sources" / "fastapi"
    snapshots = (dataset(suite).sources() if suite == "r9ah" else
                 v.sources(Path.home() / "lerobot", fastapi, None, not live, index_probes=not live))
    with snapshots as roots:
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
    parser.add_argument("--held-out", action="store_true", help="Use the independent R9a-H study")
    args = parser.parse_args()
    run(args.live, "r9ah" if args.held_out else "r9av")
