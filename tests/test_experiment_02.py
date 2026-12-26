import json
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from itertools import permutations
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from analysis.experiment_02 import analyze, repeat_requests, trace
from benchmarks.__main__ import PROTOCOL_V2, matches_protocol, run_suite, schedule
from benchmarks.cases import STUDY
from benchmarks.replay import Replay
from benchmarks.report import summarize
from context_manager import build_context
from database import initialize_database
from init_agent import run_task
from tests.test_benchmarks import reply

STRATEGIES = tuple(json.loads(PROTOCOL_V2.read_text(encoding="utf-8"))["strategies"])


class BatchTests(unittest.TestCase):
    def setUp(self):
        self.conn = initialize_database(":memory:")
        self.addCleanup(self.conn.close)

    def test_window_union_and_immutability(self):
        history = []
        for size in (0, 1, 2, 3, 4, 1, 2, 1):
            history.append({"role": "assistant", "content": "next"})
            for _ in range(size):
                history.append(dict(type="function_call_output", call_id=str(len(history)), output="value"))
            original = json.loads(json.dumps(history))
            for arm in STRATEGIES:
                sent = build_context(history, arm, batch_size=size)
                self.assertIsNot(sent, history)
                self.assertEqual(history, original)
                self.assertEqual([x.get("call_id") for x in sent], [x.get("call_id") for x in original])
                outputs = [x["output"] for x in sent if "output" in x]
                keep = {"mask-2": 2, "mask-2-batch": max(2, size), "baseline": len(outputs)}[arm]
                self.assertEqual(outputs, ["[older tool output omitted]"] * max(len(outputs) - keep, 0)
                                 + ["value"] * min(len(outputs), keep))
        self.assertEqual(build_context([], "mask-2-batch"), [])

    def test_four_then_one_through_real_loop(self):
        for arm in STRATEGIES:
            client = Replay(SimpleNamespace(reads="ABCDE"), batch_size=4)
            client.create = Mock(wraps=client.create)
            with patch("init_agent.execute_tool", side_effect=list("ABCDE")):
                result = run_task(self.conn, client, "example", strategy=arm)
            row = summarize(self.conn, result.task_id)
            visible = [[x["output"] for x in call.kwargs["input"]
                        if isinstance(x, dict) and x.get("output") in list("ABCDE")]
                       for call in client.create.call_args_list]
            self.assertEqual(visible[1], list("CD" if arm == "mask-2" else "ABCD"))
            self.assertEqual(visible[2], list("ABCDE" if arm == "baseline" else "DE"))
            hidden = ["read_1", "read_2"] if arm == "mask-2" else []
            self.assertEqual(result.hidden_on_arrival, hidden)
            self.assertEqual(trace(row, arm), (5, hidden, row["masked_requests"]))

    def test_terminal_batch_has_no_first_presentation(self):
        client = Replay(SimpleNamespace(reads="ABCD"), batch_size=4)
        with patch("init_agent.execute_tool", return_value="ok"):
            result = run_task(self.conn, client, "stop", strategy="mask-2", max_turns=1)
        self.assertEqual(trace(summarize(self.conn, result.task_id), "mask-2"), (0, [], 0))
        self.assertEqual(result.hidden_on_arrival, [])

    def test_repeats_require_an_earlier_successful_turn(self):
        def read(turn, path, status="executed"):
            return dict(turn_number=turn, tool_name="read_file", status=status,
                        arguments=json.dumps({"path": path}))

        calls = [read(1, "a"), read(1, "./a"), read(1, "b"), read(1, "c"),
                 read(2, "a"), read(2, "d", "error"), read(2, "e"),
                 read(3, "d"), read(3, "a", "blocked"), read(3, "c", "blocked")]
        self.assertEqual(repeat_requests(calls, "mask-2-batch", 2),
                         {"executed_visible": 1, "blocked_visible": 1, "blocked_hidden": 1})
        self.assertEqual(repeat_requests(calls, "mask-2", 2),
                         {"executed_hidden": 1, "blocked_hidden": 2})
        self.assertEqual(repeat_requests(calls, "baseline", 2),
                         {"executed_visible": 1, "blocked_visible": 2})

    def test_frozen_schedule(self):
        # The current runner must never mark a run as the original v2 study.
        self.assertFalse(matches_protocol("lerobot-study", "three-way", 3, 42))
        self.assertFalse(matches_protocol("lerobot-study", "three-way", 2, 42))
        with patch("benchmarks.__main__.STOP_USD", 1):
            self.assertFalse(matches_protocol("lerobot-study", "three-way", 3, 42))
        plan = list(schedule(STUDY, 3, "three-way", 42))
        self.assertEqual(len(plan), 216)
        for case in STUDY:
            arms = [arm for _, task, arm in plan if task == case]
            for pos in range(3):
                self.assertCountEqual(arms[pos::3], STRATEGIES)
        for rep in (1, 2, 3):
            arms = [arm for r, _, arm in plan if r == rep]
            orders = Counter(zip(*[iter(arms)] * 3))
            self.assertEqual(orders, {p: 4 for p in permutations(STRATEGIES)})

    def mock_study(self, responses):
        client = Mock()
        client.responses.create.side_effect = responses
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(StringIO()):
            return run_suite(self.conn, Path(directory), "agent", "three-way", 1, 42, client)

    def test_partial_study_and_limits(self):
        report = self.mock_study([reply(), reply(), reply(status="incomplete"), TimeoutError()])
        self.assertIn("stop_reason", report)
        summary = analyze(report["tasks"], report["config"]["planned"])
        self.assertEqual(summary["matched_triplets"], 1)
        self.assertEqual(summary["unmatched_attempts"], 1)
        self.assertNotIn("bootstrap_95", summary["vs_baseline"])

    def test_stops_after_budget_or_unpriced_usage(self):
        with patch("benchmarks.__main__.STOP_USD", .000001):
            report = self.mock_study([reply()])
        self.assertEqual(report["stop_reason"], "Estimated spend threshold reached")
        missing = reply()
        missing.usage = None
        self.assertEqual(self.mock_study([missing])["stop_reason"], "Unknown cost")
