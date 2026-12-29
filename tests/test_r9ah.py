import json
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
from benchmarks import heldout, validation
from database import initialize_database
from tests.test_benchmarks import reply
from tools import list_directory, read_file


class HeldOutTests(unittest.TestCase):
    def test_frozen_schedule(self):
        study.validate_protocol("r9ah")
        report, plan, _ = study.fresh(True, "r9ah")
        cfg = report["config"]
        original = json.loads((heldout.DATA.parent / "phase_a_r9av.json").read_text())
        for field in ("model", "sdk", "runner_sha256", "max_turns", "max_calls", "seed", "repeats",
                      "pricing_usd_per_million", "stop_after_attempt_usd", "selector"):
            self.assertEqual(cfg[field], original[field])
        self.assertEqual(len(plan), 240)
        self.assertTrue(heldout.REVISIONS.keys().isdisjoint(validation.REVISIONS))
        self.assertTrue({c.prompt for c in heldout.ALL}.isdisjoint(c.prompt for c in validation.ALL))
        for name in heldout.REVISIONS:
            cases = [c for c in heldout.ALL if c.name.startswith(name + "/")]
            self.assertEqual(Counter(c.group for c in cases), {g: 5 for g in validation.GROUPS})
            first = Counter(arm for _, case, arm in plan[:120:2] if case in cases)
            self.assertEqual(first, {"baseline": 10, "r9a": 10})
        for i in range(0, 120, 2):
            self.assertEqual(plan[i][1], plan[i + 1][1])
            self.assertEqual(plan[i][1:], plan[i + 121][1:])
            self.assertEqual(plan[i + 1][1:], plan[i + 120][1:])

    def test_keys_are_typed_and_private(self):
        for case in heldout.ALL:
            with self.subTest(case=case.name):
                self.assertTrue(case.grade(json.dumps(case.expected)))
                self.assertFalse(case.grade("{}"))
                self.assertNotIn(json.dumps(case.expected), case.prompt)
                for path in case.reads:
                    self.assertNotIn(path, case.prompt)
                for key, value in case.expected.items():
                    self.assertIn(f"{key} ({heldout.TYPES[type(value)]})", case.prompt)
                    wrong = dict(case.expected, **{key: 0 if isinstance(value, str) else str(value)})
                    self.assertFalse(case.grade(json.dumps(wrong)))

    def test_source_rejects_drift_before_client(self):
        with TemporaryDirectory() as temp, patch.object(study.runner, "OpenAI") as client, \
                patch.object(study.runner, "EXPERIMENTS", Path(temp)), \
                patch.object(heldout, "distribution") as installed:
            installed.return_value.version = heldout.REVISIONS["click"]
            installed.return_value.locate_file.return_value = Path(temp)
            (Path(temp) / "fake.py").write_text("pass")
            with self.assertRaisesRegex(ValueError, "Source drift"):
                study.run(True, "r9ah")
            client.assert_not_called()
            self.assertFalse((Path(temp) / "live-r9ah").exists())

    def test_isolation_and_evidence(self):
        with heldout.sources() as roots:
            for case in heldout.ALL:
                with validation.scope(roots, case):
                    self.assertEqual(list_directory(), [case.name.split("/")[0]])
                    self.assertIn("error", read_file("../benchmarks/heldout/click.json"))
                    for path, anchor in zip(case.reads, case.anchors):
                        self.assertIn(anchor, read_file(path))

    def test_interrupted_pair_is_repeated_and_audited(self):
        with TemporaryDirectory() as tmp, patch.object(study.runner, "EXPERIMENTS", Path(tmp)), \
                redirect_stdout(StringIO()):
            roots = dict.fromkeys(heldout.REVISIONS, Path(tmp))
            _, dest, (report, plan, paid) = study.prepare(True, "r9ah")
            self.assertEqual(dest.name, "live-r9ah")
            dest.mkdir()
            client = Mock()
            client.responses.create.side_effect = [
                reply(), reply(), reply(), APIConnectionError(request=Mock(headers={}))]
            with closing(initialize_database(dest / "runs.db")) as db, self.assertRaises(SystemExit):
                study.resume.remaining(db, roots, dest, report, plan, paid, client)
            with self.assertRaisesRegex(ValueError, "Expected r9av checkpoint"):
                study.resume.checkpoint(dest, suite="r9av")
            source, dest, (report, plan, paid) = study.prepare(True, "r9ah")
            self.assertEqual(len(report["tasks"]), 2)
            self.assertGreater(paid, sum(row["total_cost"] for row in report["tasks"]))
            dest.mkdir()
            client.responses.create.side_effect = [reply(text=json.dumps(c.expected)) for _, c, _ in plan[2:]]
            with closing(initialize_database(dest / "runs.db")) as db:
                study.resume.copy_prefix(source, db, 2)
                study.resume.remaining(db, roots, dest, report, plan, paid, client)
            result = audit(dest)
            self.assertEqual(result["comparison"]["pairs"], 120)
            self.assertEqual(result["by_baseline_position"]["1"]["pairs"], 60)
            self.assertEqual(result["totals"]["r9a"]["solved"], 119)
            self.assertEqual(result["totals"]["baseline"]["solved"], 119)
            with self.assertRaisesRegex(ValueError, "complete or still active"):
                study.prepare(True, "r9ah")
            report["config"]["protocol"] = "phase_a_r9av"
            (dest / "report.json").write_text(json.dumps(report))
            with self.assertRaisesRegex(ValueError, "Frozen run"):
                audit(dest)
