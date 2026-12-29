import json
import unittest
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from openai import APIConnectionError

from analysis import resume_r9a as resume
from benchmarks import validation as v
from database import initialize_database
from tests.test_benchmarks import reply


class ResumeR9aTests(unittest.TestCase):
    def test_retry_pair_preserves_source_and_budget(self):
        plan = list(resume.runner.schedule(v.ALL, 2, "r9a", 42))[:6]
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            source = Path(tmp)
            dest = source / "copy"
            dest.mkdir()
            roots = dict.fromkeys(v.ROOTS, source)
            report = {"config": {"planned": len(plan)}, "tasks": []}
            client = Mock()
            client.responses.create.side_effect = [reply(), reply(), reply(),
                                                    APIConnectionError(request=Mock(headers={}))]
            with closing(initialize_database(source / "runs.db")) as db, self.assertRaises(SystemExit):
                resume.remaining(db, roots, source, report, plan, 0, client)
            before = (source / "runs.db").read_bytes()
            saved = json.loads((source / "report.json").read_text())
            self.assertEqual(saved["stop_reason"], "APIConnectionError")
            self.assertEqual(saved["comparison"]["pairs"], 1)
            with patch.object(resume, "verify", return_value=2):
                report, _, paid = resume.checkpoint(source)
            self.assertAlmostEqual(paid, saved["known_spend_usd"])
            self.assertEqual(len(report["tasks"]), 2)
            client.responses.create.side_effect = [reply() for _ in range(4)]
            with closing(initialize_database(dest / "runs.db")) as db:
                resume.copy_prefix(source, db, 2)
                resume.remaining(db, roots, dest, report, plan, paid, client)
            self.assertEqual((source / "runs.db").read_bytes(), before)
            self.assertEqual(report["tasks"][:2], saved["tasks"][:2])
            self.assertEqual([r["task_id"] for r in report["tasks"]], list(range(1, 7)))
            self.assertEqual(report["comparison"]["pairs"], 3)
            self.assertAlmostEqual(report["known_spend_usd"], paid + sum(
                r["total_cost"] for r in report["tasks"][2:]))
            with self.assertRaisesRegex(ValueError, "complete or still active"):
                resume.checkpoint(dest)

    def test_refuse_drift_before_live_request(self):
        with patch.object(resume.runner, "matches_protocol", return_value=False), \
                patch.object(resume.runner, "OpenAI") as api, self.assertRaises(ValueError):
            resume.run(resume.SOURCE, True)
        api.assert_not_called()
