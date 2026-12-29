"""Continue a stopped R9a pair in a new directory. Default is an offline check."""
import argparse
import json
import sqlite3
import time
from collections import Counter
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from analysis.experiment_08 import VALIDATIONS, audit, paired_plan, verify
from benchmarks import __main__ as runner, validation as v
from benchmarks.report import aggregate, compare, summarize
from database import initialize_database

SOURCE = runner.EXPERIMENTS / "live-r9a-20261227T232523619235Z"
ARMS = runner.PAIRS["r9a"]


def checkpoint(source, *, suite="r9a"):
    if not runner.matches_protocol("r9a", "r9a", 2, 42):
        raise ValueError("Frozen R9a code, SDK or settings changed")
    report = json.loads((source / "report.json").read_text(encoding="utf-8"))
    if report["config"].get("suite", "r9a") != suite:
        raise ValueError(f"Expected {suite} checkpoint")
    if not report.get("stop_reason"):
        raise ValueError("Run complete or still active. Refusing to repeat any requests.")
    start = verify(source, report, checkpoint=True)
    plan = paired_plan(suite, 2, 42)
    previous = report.get("continuations", [])
    with closing(sqlite3.connect((source / "runs.db").as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("SELECT count(*) FROM turns WHERE total_cost IS NULL").fetchone()[0]:
            raise ValueError("Unpriced turn in checkpoint")
        excluded = db.execute("SELECT coalesce(sum(total_cost),0) FROM turns WHERE task_id>?",
                              (start,)).fetchone()[0]
    previous.append(dict(source=source.name, retained=start, excluded_attempts=len(report["tasks"])-start,
                         stop_reason=report["stop_reason"], excluded_known_usd=excluded,
                         possible_cache_discontinuity=True))
    report["continuations"] = previous
    report["tasks"] = report["tasks"][:start]
    report.pop("stop_reason")
    paid = sum(a["excluded_known_usd"] for a in previous) + sum(r["total_cost"] for r in report["tasks"])
    if not 0 <= paid < runner.STOP_USD:
        raise ValueError("Original estimated spend threshold reached")
    print(f"Verified {start//2} pairs. Resume at {start+1}/{len(plan)} "
          f"({len(plan)-start} attempts). Known spend USD {paid:.6f}.", flush=True)
    return report, plan, paid


def copy_prefix(source, conn, start):
    """Prune the interrupted pair only in the new SQLite copy."""
    with closing(sqlite3.connect((source / "runs.db").as_uri() + "?mode=ro", uri=True)) as original:
        original.backup(conn)
    with conn:
        conn.execute("DELETE FROM tool_calls WHERE turn_id IN (SELECT turn_id FROM turns WHERE task_id>?)",
                     (start,))
        conn.execute("DELETE FROM turns WHERE task_id>?", (start,))
        conn.execute("DELETE FROM tasks WHERE task_id>?", (start,))
        conn.execute("UPDATE sqlite_sequence SET seq=? WHERE name='tasks'", (start,))
        if conn.execute("SELECT count(*) FROM tasks").fetchone()[0] != start:
            raise ValueError("Invalid checkpoint prefix")


def save(directory, report, reason=None):
    rows = report["tasks"]
    arms = ("baseline", "r9a") if report["config"].get("suite") in VALIDATIONS else ARMS
    report["totals"] = {arm: aggregate([r for r in rows if r["strategy"] == arm])
                        for arm in arms if any(r["strategy"] == arm for r in rows)}
    report["comparison"] = compare(rows, *arms)
    if reason:
        report["stop_reason"] = reason
    if reason or len(rows) == report["config"]["planned"]:
        fields = ["repository", "group"]
        if report["config"].get("mode") == "offline":
            fields.append("scenario")
        for field in fields:
            report["by_" + field] = v.breakdown(rows, field, arms)
    pending = directory / "report.tmp"
    pending.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for delay in (.05, .1, .25, .5, 1, 2, None):
        try:
            pending.replace(directory / "report.json")
            break
        except PermissionError:
            if delay is None:
                raise
            time.sleep(delay)


def remaining(conn, roots, directory, report, plan, paid, client=None):
    rows = report["tasks"]
    start = len(rows)
    for field in ("by_repository", "by_group"):
        report.pop(field, None)
    for i, (rep, case, arm) in enumerate(plan[start:], start):
        driver = client
        if client is None:
            driver = runner.OutlineReplay(case, rep, direct=arm == "r9a")
            driver.search = v.probe_word(case.question)
        with v.scope(roots, case):
            result = runner.run_task(conn, driver, case.prompt, strategy=arm,
                                     model=runner.MODEL if client is not None else "scripted-replay",
                                     max_turns=runner.MAX_TURNS, max_tool_calls=runner.MAX_CALLS,
                                     grader=case.grade if client is not None else None)
        row = summarize(conn, result.task_id)
        if result.task_id != i+1 or row["masked_requests"] or result.hidden_on_arrival:
            raise ValueError(f"Schedule or context mismatch at {i+1}")
        if client is None:
            if result.status != "completed" or row["calls_error"] or (
                    row["calls_executed"] != 1 + len(case.reads) + driver.expansions):
                raise ValueError(f"Replay failed at {i+1}")
            if report["config"]["suite"] not in VALIDATIONS:
                continue
        counts = Counter(s["reason"] for s in result.selections)
        row.update(case=case.name, group=case.group, repetition=rep, error_type=result.error,
                   repository=case.name.split("/")[0], position=i % 2 + 1, selections=result.selections,
                   hidden_on_arrival=result.hidden_on_arrival, outlines=counts["outline"],
                   sections=counts["section"], outline_full_reads=counts["outline-full"],
                   invalid_sections=counts["invalid-section"],
                   first_presentations=sum(c["turn_number"] < row["turns"] and c["status"] != "requested"
                                           for c in row["tool_calls"]),
                   answer=getattr(result.response, "output_text", None),
                   served_model=getattr(result.response, "model", None), uncached_cost=None)
        row["recovery_reads"] = v.recoveries(conn, row)
        reason = None
        if client is None:
            row.update(scenario="direct-window" if rep == 1 else "full-recovery",
                       request_bytes=sum(driver.sizes), bytes_by_turn=driver.sizes)
            rows.append(row)
            if len(rows) == len(plan):
                save(directory, report)
            print(f"{i+1}/{len(plan)} {case.name} {arm} {row['request_bytes']:,} offline bytes", flush=True)
            continue
        # Include priced turns even if a later request in this attempt failed.
        paid += conn.execute("SELECT coalesce(sum(total_cost),0) FROM turns WHERE task_id=?", (i+1,)).fetchone()[0]
        if result.status in ("api_error", "timeout"):
            row["total_cost"] = None
            reason = result.error or result.status
        elif row["total_cost"] is None:
            reason = "Unknown cost"
        else:
            row["uncached_cost"] = (row["input_tokens"] * runner.pricing["ordinary input"]
                                    + row["output_tokens"] * runner.pricing["output"]) / 1e6
            if row["served_model"] not in (None, runner.MODEL):
                reason = "Unexpected served model"
            elif paid >= runner.STOP_USD and i+1 < len(plan):
                reason = "Estimated spend threshold reached"
        rows.append(row)
        report["known_spend_usd"] = paid
        save(directory, report, reason)
        print(f"{i+1}/{len(plan)} {case.name} {arm} {result.status} score={result.success} "
              f"known USD={paid:.6f}", flush=True)
        if reason:
            raise SystemExit(f"Stopped: {reason}. Partial results in {directory}")


def run(source, live=False):
    source = source.resolve()
    while (dest := source.with_name(source.name + "-continued")).exists():
        if not (dest / "report.json").is_file():
            raise ValueError(f"Check existing continuation before retrying: {dest}")
        source = dest
    report, plan, paid = checkpoint(source)
    fastapi = runner.EXPERIMENTS / "r7-sources" / "fastapi"
    with v.sources(Path.home() / "lerobot", fastapi, None, not live, index_probes=not live) as roots, \
            TemporaryDirectory() as tmp:
        directory = dest if live else Path(tmp)
        if live:
            runner.load_dotenv(runner.ROOT / ".env")
            directory.mkdir()
            print(f"LIVE | {directory}", flush=True)
        with closing(initialize_database(directory / "runs.db")) as conn:
            copy_prefix(source, conn, len(report["tasks"]))
            if live:
                with runner.OpenAI(max_retries=runner.MAX_RETRIES, timeout=runner.TIMEOUT_SECONDS) as client:
                    remaining(conn, roots, directory, report, plan, paid, client)
            else:
                remaining(conn, roots, directory, report, plan, paid)
                print("Offline replay passed. No paid calls or changes to the checkpoint.")
                return
    result = audit(directory)
    (directory / "analysis.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Verified {result['attempts']} live attempts in {directory}")
    print(result["comparison"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, nargs="?", default=SOURCE)
    parser.add_argument("--live", action="store_true", help="Send remaining pairs to the paid API")
    args = parser.parse_args()
    run(args.source, args.live)
