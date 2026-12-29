import json
import tempfile
import unittest
from collections import Counter
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

from analysis.experiment_04 import ARMS, save_analysis, search_stats
from benchmarks.__main__ import PROTOCOL_V4, matches_protocol, run_suite, schedule
from benchmarks.cases import STUDY
from benchmarks.report import summarize
from context_manager import compact_search, unpack_search
from database import initialize_database
from init_agent import run_task
from tests.test_benchmarks import call, reply


def search(key):
    item = call(key)
    item.name = "search_files"
    item.arguments = json.dumps({"query": "calculate_total"})
    return item


V4_DIGEST = json.loads(PROTOCOL_V4.read_text(encoding="utf-8"))["runner_sha256"]


class CompactionTests(unittest.TestCase):
    def test_exact_roundtrip(self):
        hits = {'dir/é:\n"file.py': [
            {"line": 2, "match": '    foo("a:b")  '},
            {"line": 20, "match": '\t"π": 🐍\\path'},
            {"line": 21, "match": "   "},
        ], "error": [{"line": 7, "match": "x" * 10000}]}
        text = compact_search(hits, json.dumps(hits))
        self.assertGreater(len(text), 4096)
        self.assertEqual(json.dumps(unpack_search(text)), json.dumps(hits))
        self.assertEqual(compact_search({}, "{}"), "{}")
        with self.assertRaises(ValueError):
            compact_search(hits, "{}")

    def test_payload_is_append_only_and_changes_only_successful_searches(self):
        hits = {"a.py": [{"line": 42, "match": "  x:y  "}]}
        for arm in ARMS:
            with self.subTest(arm=arm), closing(initialize_database(":memory:")) as db:
                client = Mock()
                listing = call("c")
                listing.name = "list_directory"
                client.responses.create.side_effect = [
                    reply(search("a"), call("b"), listing), reply(search("d"), search("e")), reply()]
                values = [hits, "  original\n", ["a.py"], {}, {"error": "missing"}]
                with patch("init_agent.execute_tool", side_effect=values):
                    result = run_task(db, client, "test", strategy=arm)
                requests = [r.kwargs["input"] for r in client.responses.create.call_args_list]
                for prev, current in zip(requests, requests[1:]):
                    self.assertEqual(prev, current[:len(prev)])
                bodies = [x["output"] for x in requests[-1] if isinstance(x, dict) and "output" in x]
                expected = json.dumps(hits) if arm == "baseline" else '"a.py"\n42:  x:y  '
                self.assertEqual(bodies, [expected, "  original\n", '["a.py"]', '{}', '{"error": "missing"}'])
                row = summarize(db, result.task_id)
                self.assertEqual(row["masked_requests"], 0)
                self.assertEqual(result.hidden_on_arrival, [])
                self.assertEqual(row["tool_calls"][0]["observation_bytes"], len(json.dumps(hits)))
                self.assertEqual(row["tool_calls"][0]["formatted_bytes"], len(expected))
                self.assertEqual(search_stats([row])["changed"], int(arm == "compact-search"))

    def test_omit_unseen_terminal_batch(self):
        client = Mock()
        client.responses.create.return_value = reply(search("a"), search("b"))
        with closing(initialize_database(":memory:")) as db:
            result = run_task(db, client, "test", strategy="compact-search", max_tool_calls=1)
            self.assertEqual(result.status, "tool_limit")
            self.assertEqual(search_stats([summarize(db, result.task_id)])["searches"], 0)

    def test_protocol_and_balance(self):
        self.assertFalse(matches_protocol("lerobot-study", "compaction", 4, 42))
        with patch("benchmarks.__main__.code_fingerprint", return_value=V4_DIGEST):
            self.assertTrue(matches_protocol("lerobot-study", "compaction", 4, 42))
        self.assertFalse(matches_protocol("lerobot-study", "compaction", 3, 42))
        with patch("benchmarks.__main__.STOP_USD", 1):
            self.assertFalse(matches_protocol("lerobot-study", "compaction", 4, 42))
        plan = list(schedule(STUDY, 4, "compaction", 42))
        self.assertEqual(len(plan), 192)
        for (r, case, a), (s, peer, b) in zip(plan[::2], plan[1::2]):
            self.assertEqual((r, case), (s, peer))
            self.assertCountEqual((a, b), ARMS)
        first = plan[::2]
        self.assertEqual(set(Counter((r, c.group, a) for r, c, a in first).values()), {4})
        self.assertEqual(set(Counter((c.name, a) for _, c, a in first).values()), {2})

    # Exercise the historical auditor with a simulated v4 identity only in this test.
    @patch("benchmarks.__main__.code_fingerprint", new=lambda: V4_DIGEST)
    def test_mock_live_and_audit(self):
        client = Mock()
        answers = {c.prompt: json.dumps(c.expected) for c in STUDY}

        def answer(**kwargs):
            items = kwargs["input"]
            if len(items) == 1:
                return reply(search("a"))
            return reply(text=answers[items[0]["content"]])

        client.responses.create.side_effect = answer
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            directory = Path(folder)
            with closing(initialize_database(directory / "runs.db")) as db:
                report = run_suite(db, directory, "lerobot-study", "compaction", 4, 42, client)
            self.assertEqual(report["config"]["protocol"], "phase_a_v4")
            self.assertEqual(report["comparison"]["pairs"], 96)
            save_analysis(directory)
            summary = json.loads((directory / "analysis.json").read_text(encoding="utf-8"))
            self.assertTrue(summary["complete"])
            self.assertEqual(summary["matched_pairs"], 96)
            self.assertEqual(summary["bootstrap_95"]["cost_reduction"], [0, 0])
            self.assertEqual(summary["totals"]["compact-search"]["searches_shown"]["changed"], 96)

    def test_live_stops_and_saves_partial_pair(self):
        unpriced = reply()
        unpriced.usage = None
        for value, reason in [(reply(), "Estimated spend threshold reached"), (unpriced, "Unknown cost"),
                              (TimeoutError(), "TimeoutError")]:
            with tempfile.TemporaryDirectory() as folder, redirect_stdout(StringIO()), closing(
                    initialize_database(":memory:")) as db, patch("benchmarks.__main__.STOP_USD", .000001):
                client = Mock()
                client.responses.create.side_effect = [value]
                run_suite(db, Path(folder), "agent", "compaction", 1, 42, client)
                report = json.loads((Path(folder) / "report.json").read_text(encoding="utf-8"))
                self.assertEqual(report["stop_reason"], reason)
                self.assertEqual(report["comparison"]["pairs"], 0)
                self.assertEqual(len(report["tasks"]), 1)
