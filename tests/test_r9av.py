import json
import sqlite3
import unittest
from collections import Counter
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from openai import APIConnectionError

from analysis import r9av as study
from analysis.experiment_08 import audit
from benchmarks import validation as v
from database import initialize_database
from tests.test_benchmarks import reply
from tests.test_read_policy import read, search
from tool_registry import range_schemas, tool_schemas


class ValidationTests(unittest.TestCase):
    def test_balance_and_frozen_guards(self):
        study.validate_protocol()
        report, plan, _ = study.fresh(True)
        self.assertEqual(len(plan), 240)
        self.assertEqual(len({case.name for _, case, _ in plan}), 60)
        for repo in v.ROOTS:
            first = Counter(arm for _, case, arm in plan[:120:2] if case.name.startswith(repo + "/"))
            self.assertEqual(first, {"baseline": 10, "r9a": 10})
        for i in range(0, 120, 2):
            self.assertEqual(plan[i][1], plan[i+1][1])
            self.assertEqual(plan[i][1:], plan[i+121][1:])
            self.assertEqual(plan[i+1][1:], plan[i+120][1:])
        self.assertEqual(report["config"]["stop_after_attempt_usd"], .75)
        with patch.object(study, "protocol", return_value={}), patch.object(study.runner, "OpenAI") as api:
            with self.assertRaises(ValueError):
                study.run(True)
            api.assert_not_called()

    def test_same_prompt_and_different_tools(self):
        report, plan, _ = study.fresh(True)
        client = Mock()
        client.responses.create.side_effect = [
            reply(search("a", "needle")), reply(read("b", start_line=1, end_line=1)), reply(),
            reply(search("c", "needle")), reply(read("d")), reply()]
        with TemporaryDirectory() as tmp, closing(initialize_database(":memory:")) as db, redirect_stdout(StringIO()):
            root = Path(tmp)
            text = "needle\n" * 25
            (root / "sample.py").write_text(text)
            study.resume.remaining(db, dict.fromkeys(v.ROOTS, root), root, report, plan[:2], 0, client)
        requests = [c.kwargs for c in client.responses.create.call_args_list]
        self.assertEqual(requests[0]["input"], requests[3]["input"])
        self.assertEqual(len(requests[0]["input"]), 1)
        self.assertEqual(requests[0]["tools"], range_schemas)
        self.assertEqual(requests[3]["tools"], tool_schemas)
        self.assertEqual(requests[5]["input"][-1]["output"], text)
        self.assertIn("lines 1-1", requests[2]["input"][-1]["output"])
        self.assertEqual(len(json.loads(requests[4]["input"][-1]["output"])["sample.py"]), 25)
        self.assertNotEqual(requests[1]["input"][-1]["output"], requests[4]["input"][-1]["output"])

    def test_connection_resume_and_audit(self):
        with TemporaryDirectory() as tmp, patch.object(study.runner, "EXPERIMENTS", Path(tmp)), \
                redirect_stdout(StringIO()):
            roots = dict.fromkeys(v.ROOTS, Path(tmp))
            _, dest, (report, plan, paid) = study.prepare(True)
            dest.mkdir()
            client = Mock()
            client.responses.create.side_effect = [reply(), reply(), reply(), APIConnectionError(request=Mock(headers={}))]
            with closing(initialize_database(dest / "runs.db")) as db, self.assertRaises(SystemExit):
                study.resume.remaining(db, roots, dest, report, plan, paid, client)
            original = (dest / "runs.db").read_bytes()
            source, dest, (report, plan, paid) = study.prepare(True)
            self.assertEqual(len(report["tasks"]), 2)
            self.assertGreater(paid, sum(r["total_cost"] for r in report["tasks"]))
            dest.mkdir()
            client.responses.create.side_effect = [reply(text=json.dumps(case.expected)) for _, case, _ in plan[2:]]
            with closing(initialize_database(dest / "runs.db")) as db:
                study.resume.copy_prefix(source, db, 2)
                study.resume.remaining(db, roots, dest, report, plan, paid, client)
            result = audit(dest)
            self.assertEqual(result["comparison"]["pairs"], 120)
            self.assertEqual(result["totals"]["baseline"]["solved"], 119)
            self.assertEqual(result["totals"]["r9a"]["solved"], 119)
            self.assertEqual(result["by_baseline_position"]["1"]["pairs"], 60)
            self.assertEqual(original, (source / "runs.db").read_bytes())
            with self.assertRaises(ValueError):
                study.prepare(True)
            with closing(sqlite3.connect(dest / "runs.db")) as db, db:
                db.execute("UPDATE tasks SET strategy='r9a' WHERE task_id=2")
            with self.assertRaises(ValueError):
                audit(dest)
