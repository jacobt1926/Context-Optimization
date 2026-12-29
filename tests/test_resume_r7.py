import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from openai import APIConnectionError

from analysis import resume_r7 as resume
from analysis.experiment_07 import observation_load, sensitivity
from benchmarks import validation as v
from database import initialize_database


class ResumeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.roots = {repo: self.root for repo in v.ROOTS}
        self.conn = initialize_database(self.root / "runs.db")
        self.addCleanup(self.conn.close)
        self.plan = list(v.schedule(v.ALL, 2, 42))[:6]
        self.client = Mock()
        self.report = {"tasks": [], "stop_reason": "Estimated spend threshold reached"}
        self.output = self.root / "report.json"

    def responses(self, start, end):
        usage = SimpleNamespace(input_tokens=100, output_tokens=10, total_tokens=110,
                                input_tokens_details=SimpleNamespace(cached_tokens=0, cache_write_tokens=0))
        return [SimpleNamespace(output=[], output_text=json.dumps(case.expected), usage=usage,
                                status="completed", model=resume.runner.MODEL)
                for _, case, _ in self.plan[start:end]]

    def execute(self, client):
        with redirect_stdout(StringIO()):
            resume.run_remaining(self.conn, self.roots, self.plan, self.report, self.root, client)

    def test_threshold_then_mid_triplet_continuation(self):
        self.client.responses.create.side_effect = self.responses(0, 6)
        with patch.object(resume, "STOP_USD", .000025), self.assertRaises(SystemExit):
            self.execute(self.client)
        before = json.loads(self.output.read_text())["tasks"]
        self.assertEqual(len(before), 2)
        self.execute(self.client)
        after = json.loads(self.output.read_text())
        self.assertNotIn("stop_reason", after)
        self.assertEqual(after["tasks"][:2], before)
        self.assertEqual([r["position"] for r in after["tasks"]], [1, 2, 3] * 2)
        self.assertEqual([r["task_id"] for r in after["tasks"]], list(range(1, 7)))
        self.assertEqual(self.client.responses.create.call_count, 6)
        self.assertAlmostEqual(after["continuation"]["known_spend_usd"], .000060)
        self.assertEqual(after["continuation"]["completed_before"], 2)
        self.assertTrue(all(c["pairs"] == 2 for c in after["comparisons"].values()))
        checks = sensitivity(after["tasks"], "baseline", "r6b", 2)
        self.assertEqual(checks["before_pause"]["pairs"], 0)
        self.assertEqual(checks["excluding_split_triple"]["pairs"], 1)

    def test_observation_load_excludes_unseen_outputs(self):
        calls = [dict(turn_number=turn, status="executed", formatted_bytes=size, tool_name="read_file")
                 for turn, size in ((1, 100_000), (3, 9), (4, 200_000))]
        loads = observation_load([dict(tool_calls=calls, turns=4)])
        self.assertEqual(loads["read_file"], dict(outputs=2, large_outputs=1, presented_bytes=300_009,
                                                large_presented_bytes=300_000, repeated_bytes=200_000))

    def test_stop_on_unpriced_failure(self):
        self.client.responses.create.side_effect = APIConnectionError(request=Mock(headers={}))
        with self.assertRaises(SystemExit):
            self.execute(self.client)
        report = json.loads(self.output.read_text())
        self.assertEqual(report["stop_reason"], "APIConnectionError")
        self.assertEqual(len(report["tasks"]), 1)
        self.assertIsNone(report["tasks"][0]["total_cost"])

    def test_refuse_settings_drift_before_copy_or_api(self):
        with patch.object(resume.runner, "matches_protocol", return_value=False), \
                patch.object(resume.runner, "OpenAI") as client, self.assertRaises(ValueError):
            resume.run(True)
        client.assert_not_called()

    def test_reject_wrong_checkpoint_length(self):
        with patch.object(resume, "verify", return_value=({"tasks": []}, self.plan)), \
                patch.object(resume.runner, "matches_protocol", return_value=True), self.assertRaises(ValueError):
            resume.checkpoint()
