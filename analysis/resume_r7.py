"""Resume the December R7 spending checkpoint. Offline unless --live is specified."""
import argparse
import json
import sqlite3
from contextlib import closing
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

from analysis.experiment_07 import audit, verify
from benchmarks import __main__ as runner, validation as v
from benchmarks.replay import Replay
from benchmarks.report import aggregate, compare, summarize
from database import initialize_database

SOURCE = runner.EXPERIMENTS / "live-r7-20261226T201505373578Z"
DEST = SOURCE.with_name(SOURCE.name + "-continued")
STOP_USD = 0.15
START = 332


def checkpoint():
    if not runner.matches_protocol("r7", "r7", 2, 42):
        raise ValueError("Frozen R7 runner, cases or SDK changed")
    report, plan = verify(SOURCE, checkpoint=True)
    rows = report["tasks"]
    if (len(rows) != START or len(plan) != 360
            or not sum(r["total_cost"] for r in rows[:-1]) < runner.STOP_USD
            <= sum(r["total_cost"] for r in rows)):
        raise ValueError("Unexpected spending checkpoint")
    return report, plan


def write_report(directory, report, reason=None):
    rows = report["tasks"]
    report["totals"] = {arm: aggregate([r for r in rows if r["strategy"] == arm])
                        for arm in v.ARMS}
    report["comparisons"] = {
        f"{b}_vs_{a}": compare([r for r in rows if r["strategy"] in (a, b)], a, b)
        for a, b in combinations(v.ARMS, 2)}
    for field in ("repository", "group"):
        report["by_" + field] = v.breakdown(rows, field)
    report.pop("stop_reason", None)
    if reason:
        report["stop_reason"] = reason
    pending = directory / "report.tmp"
    pending.write_text(json.dumps(report, indent=2), encoding="utf-8")
    pending.replace(directory / "report.json")


def run_remaining(conn, roots, plan, report, directory, client=None):
    rows = report["tasks"]
    start = len(rows)
    spent = 0.0
    meta = report["continuation"] = dict(source=SOURCE.name, completed_before=start,
                                        possible_cache_discontinuity=True,
                                        stop_after_attempt_usd=STOP_USD)
    for index, (rep, case, arm) in enumerate(plan[start:], start):
        driver = client
        if client is None:
            driver = Replay(case, search_first=True)
            driver.search = v.probe_word(case.question)
        with v.scope(roots, case):
            result = runner.run_task(conn, driver, case.prompt, strategy=arm,
                                     model=runner.MODEL if client is not None else "scripted-replay",
                                     max_turns=runner.MAX_TURNS, max_tool_calls=runner.MAX_CALLS,
                                     grader=case.grade if client is not None else None)
        row = summarize(conn, result.task_id)
        if (result.task_id != index + 1 or row["strategy"] != arm or row["prompt"] != case.prompt
                or result.hidden_on_arrival or row["masked_requests"]):
            raise ValueError(f"Schedule or context mismatch at {index+1}")
        if client is None:
            if (result.status != "completed" or row["calls_error"]
                    or row["calls_executed"] != 1 + len(case.reads)):
                raise ValueError(f"Failed replay at {index+1}")
            print(f"Replay {index+1} {case.name} {arm}", flush=True)
            continue

        row.update(case=case.name, group=case.group, repetition=rep, error_type=result.error,
                   repository=case.name.split("/")[0], position=index % 3 + 1,
                   hidden_on_arrival=result.hidden_on_arrival,
                   first_presentations=sum(c["turn_number"] < row["turns"] and c["status"] != "requested"
                                           for c in row["tool_calls"]),
                   answer=getattr(result.response, "output_text", None),
                   served_model=getattr(result.response, "model", None))
        if arm in runner.STRUCTURAL:
            row["selections"] = result.selections
        row["recovery_reads"] = v.recoveries(conn, row)
        reason = None
        if result.status in ("api_error", "timeout") or row["total_cost"] is None:
            reason = result.error or "Unknown cost or API failure"
            row["total_cost"] = row["uncached_cost"] = None
        else:
            row["uncached_cost"] = (row["input_tokens"] * runner.pricing["ordinary input"]
                                    + row["output_tokens"] * runner.pricing["output"]) / 1e6
            spent += row["total_cost"]
            if row["served_model"] not in (None, runner.MODEL):
                reason = "Unexpected served model"
            elif spent >= STOP_USD and index + 1 < len(plan):
                reason = "Continuation threshold reached"
        rows.append(row)
        meta["known_spend_usd"] = spent
        write_report(directory, report, reason)
        print(f"{index+1} {case.name} {arm} {result.status} solved={result.success} "
              f"additional USD={spent:.6f}", flush=True)
        if reason:
            raise SystemExit(f"Stopped: {reason}. Inspect {directory} before retrying.")


def run(live):
    report, plan = checkpoint()
    fastapi = runner.EXPERIMENTS / "r7-sources" / "fastapi"
    with v.sources(Path.home() / "lerobot", fastapi, None, not live) as roots, TemporaryDirectory() as tmp:
        directory = DEST if live else Path(tmp)
        if live:
            runner.load_dotenv(runner.ROOT / ".env")
            directory.mkdir()  # Refuse to replace a previous continuation.
        with closing(initialize_database(directory / "runs.db")) as conn:
            with closing(sqlite3.connect((SOURCE / "runs.db").as_uri() + "?mode=ro", uri=True)) as original:
                original.backup(conn)
            if live:
                with runner.OpenAI(max_retries=runner.MAX_RETRIES, timeout=runner.TIMEOUT_SECONDS) as client:
                    run_remaining(conn, roots, plan, report, directory, client)
            else:
                run_remaining(conn, roots, plan, report, directory)
            if conn.execute("SELECT count(*) FROM tasks").fetchone()[0] != len(plan):
                raise ValueError("Incomplete continuation")
    if not live:
        print("Verified remaining schedule offline. Temporary replay discarded.")
        return
    result = audit(directory)
    (directory / "analysis.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Verified {result['attempts']} live attempts in {directory}")
    for label, summary in result["comparisons"].items():
        print(f"{label}: {summary['total_cost']['reduction_fraction']:+.3%} estimated savings")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Send the remaining tasks to the paid API")
    run(parser.parse_args().live)
