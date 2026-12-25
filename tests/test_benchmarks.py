import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace as Item
from unittest.mock import Mock, patch

from benchmarks.__main__ import MAX_TURNS, matches_protocol, run_suite, schedule
from benchmarks.cases import AGENT, LEROBOT, STUDY, SUITES
from benchmarks.report import aggregate, compare, summarize
from benchmarks.snapshot import snapshot
from context_manager import build_context
from database import initialize_database
from init_agent import run_task
from tools import read_file


def call(key, path="src/orders.py"):
    return Item(type="function_call", name="read_file", call_id=key,
                arguments=json.dumps({"path": path}))


def reply(*calls, text="done", status="completed"):
    usage = Item(input_tokens=200, output_tokens=50, total_tokens=250,
                 input_tokens_details=Item(cached_tokens=20, cache_write_tokens=10))
    return Item(output=list(calls), output_text=text, usage=usage, status=status)


class LoggedTaskTests(unittest.TestCase):
    def setUp(self):
        self.conn = initialize_database(":memory:")
        self.addCleanup(self.conn.close)
        self.client = Mock()
        self.create = self.client.responses.create

    def test_multiple_calls_cost_and_fresh_history(self):
        self.create.side_effect = [reply(call("a"), call("b", "./src/orders.py")), reply(), reply()]
        first = run_task(self.conn, self.client, "one", grader=lambda t: t == "done")
        second = run_task(self.conn, self.client, "two", grader=lambda t: False)
        row = summarize(self.conn, first.task_id)
        self.assertEqual((row["input_tokens"], row["output_tokens"]), (400, 100))
        self.assertEqual((row["requested"], row["rereads"], row["turns"]), (2, 1, 2))
        self.assertAlmostEqual(row["total_cost"], 2 * (170 * .1 + 20 * .01 + 10 * .125 + 50 * .5) / 1e6)
        self.assertEqual(row["success"], 1)
        self.assertEqual(summarize(self.conn, second.task_id)["success"], 0)
        self.assertEqual(self.create.call_args.kwargs["input"], [{"role": "user", "content": "two"}])

    def test_limit_and_tool_error(self):
        self.create.return_value = reply(call("a", "absent"), call("b"))
        result = run_task(self.conn, self.client, "limit", max_tool_calls=1)
        row = summarize(self.conn, result.task_id)
        self.assertEqual(row["status"], "tool_limit")
        self.assertEqual((row["calls_error"], row["calls_blocked"]), (1, 1))
        self.assertIsNone(row["success"])
        error, blocked = row["tool_calls"]
        self.assertGreaterEqual(error["execution_seconds"], 0)
        self.assertIsNone(blocked["execution_seconds"])
        self.assertEqual(row["tool_totals"]["timed"], 1)
        self.assertEqual(row["tool_totals"]["sized"], 2)

    def test_tool_measurements_follow_exact_output_before_masking(self):
        self.create.side_effect = [reply(call("a"), call("b"), call("c")), reply()]
        history = []
        values = ["caf\u00e9", {"text": "\u65e5"}, ""]
        with patch("init_agent.execute_tool", side_effect=values):
            result = run_task(self.conn, self.client, "measure", strategy="mask-2", history=history)
        row = summarize(self.conn, result.task_id)
        sizes = [len(item["output"].encode("utf-8")) for item in history[4:]]
        self.assertEqual(sizes, [5, len(json.dumps(values[1])), 0])
        self.assertEqual([c["observation_bytes"] for c in row["tool_calls"]], sizes)
        self.assertIn("omitted", self.create.call_args.kwargs["input"][4]["output"])
        self.assertEqual(row["by_tool"]["read_file"]["observation_bytes"], sum(sizes))
        totals = aggregate([row])["tool_totals"]
        self.assertEqual(totals["timed"], 3)
        self.assertEqual(totals["max_observation_bytes"], max(sizes))
        self.assertGreaterEqual(totals["execution_seconds"], 0)
        self.assertLessEqual(totals["execution_seconds"], row["elapsed_time"])

    def test_final_answer_allowed_on_request_twelve(self):
        self.create.side_effect = [reply(call(str(i))) for i in range(11)] + [reply()]
        result = run_task(self.conn, self.client, "long task", max_turns=MAX_TURNS)
        self.assertEqual(result.status, "completed")
        self.assertEqual(self.create.call_count, 12)
        self.create.side_effect = [reply(call(str(i))) for i in range(12)] + [reply()]
        result = run_task(self.conn, self.client, "over budget", max_turns=MAX_TURNS)
        self.assertEqual(result.status, "turn_limit")
        self.assertEqual(self.create.call_count, 24)

    def test_failure_after_commit_retains_only_previous_turn(self):
        self.create.side_effect = [reply(call("ok")), reply(call("a"), call("b"), call(None))]
        with self.assertRaises(sqlite3.IntegrityError):
            run_task(self.conn, self.client, "failure")
        task, = self.conn.execute("SELECT * FROM tasks")
        self.assertEqual(task["status"], "error")
        row = summarize(self.conn, task["task_id"])
        self.assertEqual((row["turns"], row["requested"]), (1, 1))
        self.assertFalse(self.conn.in_transaction)

    def test_timeout_no_fake_cost_or_success(self):
        self.create.side_effect = TimeoutError()
        result = run_task(self.conn, self.client, "timeout")
        row = summarize(self.conn, result.task_id)
        self.assertEqual(row["status"], "timeout")
        self.assertIsNone(row["total_cost"])
        self.assertIsNone(row["success"])

    def test_unknown_price_tier_preserves_counts(self):
        response = reply()
        response.usage.input_tokens = 272001
        response.usage.total_tokens = 272051
        self.create.return_value = response
        result = run_task(self.conn, self.client, "long input")
        row = summarize(self.conn, result.task_id)
        self.assertEqual(row["input_tokens"], 272001)
        self.assertIsNone(row["total_cost"])

    def test_incomplete_and_interrupted(self):
        self.create.side_effect = [reply(call("a"), status="incomplete"), KeyboardInterrupt()]
        with patch("init_agent.execute_tool") as execute:
            result = run_task(self.conn, self.client, "truncated")
            execute.assert_not_called()
        self.assertEqual(result.status, "incomplete")
        row = summarize(self.conn, result.task_id)
        self.assertIsNone(row["tool_calls"][0]["execution_seconds"])
        self.assertIsNone(row["tool_calls"][0]["observation_bytes"])
        with self.assertRaises(KeyboardInterrupt):
            run_task(self.conn, self.client, "cancel")
        self.assertEqual(self.conn.execute("SELECT status FROM tasks WHERE prompt='cancel'").fetchone()[0],
                         "interrupted")

    def test_replay_isolated_and_unscored(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(StringIO()):
            with snapshot(Path(__file__).resolve().parents[1], SUITES["agent"]):
                self.assertIn("error", read_file("benchmarks/cases.py"))
                self.assertIn("error", read_file(".env"))
                report = run_suite(self.conn, Path(directory), "agent", "paired", 1, 42)
        self.assertIn("return sum", read_file("src/orders.py"))
        self.assertEqual(report["comparison"]["pairs"], 3)
        self.assertEqual(report["comparison"]["masking_active"], 2)
        self.assertTrue(all(r["success"] is None and r["total_cost"] is None for r in report["tasks"]))
        self.assertIsNone(report["totals"]["baseline"]["solved_per_attempt"])

    def test_live_path_with_mocked_model_only(self):
        cases = {case.prompt: case for case in AGENT}
        def answer(**kwargs):
            case = cases[kwargs["input"][0]["content"]]
            return reply(text=json.dumps(case.expected))
        self.create.side_effect = answer
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(StringIO()):
            report = run_suite(self.conn, Path(directory), "agent", "paired", 1, 42, self.client)
        self.assertEqual(report["comparison"]["solved_by"], {"both": 3})
        self.assertEqual(report["comparison"]["total_cost"]["reduction_fraction"], 0)
        rows = report["tasks"]
        rows[0]["total_cost"] = None
        self.assertIsNone(aggregate(rows)["total_cost"])
        self.assertIsNone(compare(rows)["total_cost"]["reduction_fraction"])


class ControlsTests(unittest.TestCase):
    def test_frozen_protocol_rejects_drift(self):
        self.assertEqual(MAX_TURNS, 12)
        self.assertFalse(matches_protocol("lerobot", "baseline", 1, 43))
        with patch("benchmarks.__main__.MAX_TURNS", 6):
            self.assertFalse(matches_protocol("lerobot", "baseline", 1, 42))

    def test_study_is_separate_and_replay_fits_pilot_limits(self):
        from benchmarks.__main__ import MAX_TURNS
        cases = LEROBOT + STUDY
        self.assertEqual(len({case.name for case in cases}), 27)
        self.assertEqual(len({case.prompt for case in cases}), 27)
        self.assertEqual(SUITES["lerobot"].revision, SUITES["lerobot-study"].revision)
        for group, sizes in (("single", {1}), ("two-file", {2}), ("multi", {3, 4, 5})):
            group_cases = [case for case in STUDY if case.group == group]
            self.assertEqual(len(group_cases), 8)
            for case in group_cases:
                self.assertIn(len(set(case.reads)), sizes)
        for case in cases:
            self.assertEqual(len(case.anchors), len(case.reads))
            self.assertLessEqual(len(case.reads) + 1, MAX_TURNS)
            self.assertFalse(any(anchor in case.prompt for anchor in case.anchors))

    def test_mask_only_old_outputs(self):
        history = [{"role": "user", "content": "task"}, call("a")]
        history.extend({"type": "function_call_output", "call_id": str(i), "output": str(i)}
                       for i in range(4))
        masked = build_context(history, "mask-2")
        self.assertEqual(masked[:2], history[:2])
        self.assertEqual(masked[-2:], history[-2:])
        self.assertEqual([m["call_id"] for m in masked[2:]], ["0", "1", "2", "3"])
        self.assertEqual([m["output"] for m in history[2:]], ["0", "1", "2", "3"])
        self.assertTrue(all("omitted" in m["output"] for m in masked[2:4]))

    def test_pairs_swap_order_and_reproduce(self):
        plan = list(schedule(LEROBOT, 2, "paired", 10))
        self.assertEqual(plan, list(schedule(LEROBOT, 2, "paired", 10)))
        for case in LEROBOT:
            arms = [arm for _, task, arm in plan if task == case]
            self.assertEqual(arms[:2], arms[2:][::-1])
            self.assertEqual(set(arms), {"baseline", "mask-2"})

    def test_large_case_does_not_dominate_median(self):
        rows = [
            dict(case=i, repetition=1, strategy=arm, request_bytes=value, status="completed",
                 masked_requests=0, model="scripted-replay")
            for i, pair in enumerate([(10, 10), (10, 10), (100, 40)])
            for arm, value in zip(("baseline", "mask-2"), pair)
        ]
        sizes = compare(rows)["request_bytes"]
        self.assertEqual(sizes["reduction_fraction"], 0.5)
        self.assertEqual(sizes["median_pair_reduction"], 0)

    def test_grader_rejects_wrong_types_and_extra_keys(self):
        for case in (*AGENT, *LEROBOT, *STUDY):
            self.assertTrue(case.grade(json.dumps(case.expected)))
            self.assertFalse(case.grade("no answer"))
            self.assertFalse(case.grade(json.dumps(dict(case.expected, extra=True))))
            for key in case.expected:
                self.assertFalse(case.grade(json.dumps({**case.expected, key: None})))
        self.assertFalse(LEROBOT[2].grade(json.dumps(dict(LEROBOT[2].expected, scheduler=0))))
