import json
import tempfile
import unittest
from collections import Counter
from contextlib import closing, redirect_stdout
from io import StringIO
from itertools import permutations
from pathlib import Path
from unittest.mock import Mock, patch

from analysis.experiment_02 import analyze
from analysis.experiment_03 import ARMS, inspect, study, visibility
from benchmarks.__main__ import matches_protocol, run_suite, schedule
from benchmarks.cases import STUDY
from benchmarks.report import summarize
from context_manager import OMITTED
from database import initialize_database
from init_agent import run_task
from tests.test_benchmarks import call, reply


class RetentionTests(unittest.TestCase):
    def test_mixed_batch_and_errors_in_outgoing_requests(self):
        client = Mock()
        search = call("b")
        search.name = "search_files"
        listing = call("f")
        listing.name = "list_directory"
        client.responses.create.side_effect = [
            reply(call("a"), search, call("c"), call("d")),
            reply(call("e")), reply(listing), reply(), reply(),
        ]
        # File contents that look like errors are still successful reads.
        raw = '{"error": "text"}'
        outputs = [raw, "matches", {"error": "missing"}, "", "new", ["src"]]
        history = []
        with closing(initialize_database(":memory:")) as db, patch("init_agent.execute_tool", side_effect=outputs):
            result = run_task(db, client, "one", history=history, strategy="keep-reads")
            row = summarize(db, result.task_id)
            run_task(db, client, "two", strategy="keep-reads")
        requests = [args.kwargs["input"] for args in client.responses.create.call_args_list]
        bodies = [[x["output"] for x in items if isinstance(x, dict) and "output" in x]
                  for items in requests]
        self.assertEqual(bodies, [[], [raw, "matches", '{"error": "missing"}', ""],
                                  [raw, OMITTED, OMITTED, "", "new"],
                                  [raw, OMITTED, OMITTED, "", "new", '["src"]'], []])
        self.assertEqual(result.hidden_on_arrival, [])
        self.assertEqual(row["masked_requests"], 2)
        self.assertFalse(any(isinstance(x, dict) and x.get("output") == OMITTED for x in history))
        for item in requests[3]:
            if isinstance(item, dict) and "output" in item:
                self.assertEqual(set(item), {"type", "call_id", "output"})

    def test_visibility_uses_prior_turn_and_counts_blocked_repeats(self):
        def read(turn, path, status="executed"):
            return dict(turn_number=turn, call_id=f"{turn}-{path}", tool_name="read_file",
                        arguments=json.dumps({"path": path}), status=status, observation_bytes=100)
        calls = [read(1, "a"), read(1, "./a"), read(2, "b"), read(2, "c"),
                 read(3, "a", "blocked"), read(3, "b", "blocked")]
        row = dict(tool_calls=calls, turns=3)
        stats = visibility(row, "keep-reads")
        self.assertEqual((stats["repeat_requests"], stats["repeat_blocked"]), (2, 2))
        self.assertEqual((stats["hidden_repeats"], stats["body_bytes"]), (0, 600))
        self.assertEqual(visibility(row, "mask-2-batch")["hidden_repeats"], 1)

    def test_frozen_design_and_balance(self):
        self.assertEqual(ARMS, ("baseline", "mask-2-batch", "keep-reads"))
        self.assertFalse(matches_protocol("lerobot-study", "retention", 3, 42))
        self.assertFalse(matches_protocol("lerobot-study", "retention", 2, 42))
        with patch("benchmarks.__main__.STOP_USD", 1):
            self.assertFalse(matches_protocol("lerobot-study", "retention", 3, 42))
        plan = list(schedule(STUDY, 3, "retention", 42))
        self.assertEqual(len(plan), 216)
        for case in STUDY:
            arms = [a for _, c, a in plan if c == case]
            for pos in range(3):
                self.assertCountEqual(arms[pos::3], ARMS)
        for rep in (1, 2, 3):
            arms = [a for r, _, a in plan if r == rep]
            self.assertEqual(Counter(zip(*[iter(arms)] * 3)), {p: 4 for p in permutations(ARMS)})

    def test_mock_live_report_and_audit(self):
        client = Mock()
        answers = {c.prompt: json.dumps(c.expected) for c in STUDY}
        def answer(**kwargs):
            items = kwargs["input"]
            if len(items) == 1:
                return reply(call("a"), call("b"), call("c"))
            if len(items) == 7:
                return reply(call("d"))
            return reply(text=answers[items[0]["content"]])
        client.responses.create.side_effect = answer
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            directory = Path(folder)
            with closing(initialize_database(directory / "runs.db")) as db, patch(
                    "init_agent.execute_tool", return_value="ok"):
                report = run_suite(db, directory, "lerobot-study", "retention", 3, 42, client)
            self.assertIsNone(report["config"]["protocol"])
            # A fresh run on the v4 runner cannot pass the frozen v3 audit.
            with self.assertRaisesRegex(ValueError, "Unexpected protocol"):
                study(directory)
            self.assertEqual(report["comparisons"]["keep-reads_vs_baseline"]["pairs"], 72)
            with patch("analysis.experiment_02.intervals", return_value={}):
                summary = analyze(report["tasks"], report["config"]["planned"], ARMS)
            summary["visibility"] = inspect(directory, report["tasks"])
            self.assertEqual(summary["matched_triplets"], 72)
            self.assertEqual(summary["visibility"]["keep-reads"]["repeat_requests"], 72)
            self.assertEqual(summary["visibility"]["keep-reads"]["masked_requests"], 0)
            self.assertEqual(summary["visibility"]["mask-2-batch"]["masked_requests"], 72)
            self.assertEqual(summary["vs_mask-2-batch"]["solved_by"], {"both": 72})

    def test_spend_guard_and_partial_triplet(self):
        client = Mock()
        client.responses.create.return_value = reply()
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(StringIO()), closing(
                initialize_database(":memory:")) as db, patch("benchmarks.__main__.STOP_USD", .000001):
            report = run_suite(db, Path(folder), "agent", "retention", 1, 42, client)
        self.assertEqual(report["stop_reason"], "Estimated spend threshold reached")
        self.assertEqual(len(report["tasks"]), 1)
        self.assertEqual(report["comparisons"]["keep-reads_vs_baseline"]["pairs"], 0)
