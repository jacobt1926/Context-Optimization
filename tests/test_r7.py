import json
import tempfile
import unittest
from collections import Counter
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from benchmarks import validation as v
from benchmarks.__main__ import matches_protocol, run_suite, schedule
from benchmarks.cases import LEROBOT, R6, STUDY, Suite
from database import initialize_database
from tools import read_file


class R7Tests(unittest.TestCase):
    def test_fresh_typed_cases(self):
        self.assertEqual(len({c.prompt for c in v.ALL}), 60)
        self.assertFalse({c.prompt for c in v.ALL} & {c.prompt for c in LEROBOT + R6 + STUDY})
        for repo in v.ROOTS:
            cases = v.cases_for(repo)
            self.assertEqual(Counter(c.group for c in cases), {g: 5 for g in v.GROUPS})
            for c in cases:
                self.assertTrue(c.grade(json.dumps(c.expected)))
                self.assertFalse(c.grade("{}"))
                self.assertTrue(c.anchors and all(c.anchors))
                self.assertLessEqual(len(c.reads) + 2, 12)
                self.assertTrue(all(p.startswith(v.ROOTS[repo] + "/") for p in c.reads))
                self.assertIn(v.probe_word(c.question), c.question)
                for k in c.expected:
                    self.assertFalse(c.grade(json.dumps({**c.expected, k: None})))

    def test_positions_and_carryover(self):
        plan = list(schedule(v.ALL, 2, "r7", 42))
        self.assertEqual(plan, list(schedule(v.ALL, 2, "r7", 42)))
        self.assertEqual(len(plan), 360)
        orders = Counter()
        cells = Counter()
        for i in range(0, len(plan), 3):
            triple = plan[i:i+3]
            self.assertEqual(len({(r, c.name) for r, c, _ in triple}), 1)
            arms = tuple(a for _, _, a in triple)
            self.assertEqual(set(arms), set(v.ARMS))
            orders[arms] += 1
            for pos, (_, case, arm) in enumerate(triple):
                cells[case.name.split("/")[0], case.group, pos, arm] += 1
        self.assertEqual(len(orders), 6)
        self.assertEqual(set(orders.values()), {20})
        self.assertEqual(len(cells), 108)
        self.assertEqual(set(cells.values()), {3, 4})
        for a, b in zip(plan[:180], plan[180:]):
            self.assertEqual(a[1], b[1])
            self.assertNotEqual(a[2], b[2])

    def test_source_isolation_and_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            roots = {}
            for name in v.ROOTS:
                folder = Path(tmp) / name
                folder.mkdir()
                roots[name] = folder
                (folder / "x.py").write_text(name)
            for name in v.ROOTS:
                with v.scope(roots, v.cases_for(name)[0]):
                    self.assertEqual(read_file("x.py"), name)
                    for other in roots:
                        if other != name:
                            self.assertIn("error", read_file(f"../{other}/x.py"))
            with self.assertRaises(ValueError):
                v.copy_package("fastapi", roots["fastapi"], Path(tmp) / "staging")

    def test_freeze(self):
        self.assertFalse(matches_protocol("r7", "r7", 1, 42))
        with patch("benchmarks.__main__.code_fingerprint", return_value="changed"):
            self.assertFalse(matches_protocol("r7", "r7", 2, 42))

    def test_live_reporting_with_fake_responses(self):
        case = v.cases_for("lerobot")[0]
        suite = Suite("fixture", (), 1, (case,))
        client = Mock()
        usage = SimpleNamespace(input_tokens=200, output_tokens=50, total_tokens=250,
                                input_tokens_details=SimpleNamespace(cached_tokens=20, cache_write_tokens=10))

        def response(*calls):
            return SimpleNamespace(output=list(calls), output_text=json.dumps(case.expected),
                                   usage=usage, status="completed")

        def call(number, explicit=False):
            args = {"path": case.reads[0]}
            if explicit:
                args["symbol"] = ""
            return SimpleNamespace(type="function_call", name="read_file", call_id=str(number),
                                   arguments=json.dumps(args))

        client.responses.create.side_effect = [
            response(call(1)), response(), response(call(2)), response(),
            response(call(3)), response(call(4, True)), response(),
        ]
        with tempfile.TemporaryDirectory() as tmp, closing(initialize_database(":memory:")) as conn:
            root = Path(tmp)
            src = root / case.reads[0]
            src.parent.mkdir(parents=True)
            src.write_text("class DAggerKeyboardConfig:\n    pause_resume = 'space'\n"
                           "    correction = 'tab'\n    upload = 'enter'\n" + "# other code\n" * 100)
            with patch.object(v, "SUITE", suite), redirect_stdout(StringIO()):
                report = run_suite(conn, root, "r7", "r7", 1, 42, client, roots={"lerobot": root})
        self.assertNotIn("stop_reason", report)
        totals = report["by_repository"]["lerobot"]["totals"]["r6b"]
        self.assertEqual(totals["early_reads"], 1)
        self.assertEqual(totals["recovery_reads"], 1)
        self.assertEqual(totals["solved"], 1)
        self.assertAlmostEqual(totals["uncached_cost"], 3 * (200 * .1 + 50 * .5) / 1e6)
        self.assertNotEqual(totals["total_cost"], totals["uncached_cost"])
        comparison = report["by_group"]["lookup"]["comparisons"]["r6b_vs_compact-search"]
        self.assertEqual(comparison["pairs"], 1)
        self.assertEqual(comparison["solve_rate_delta"], 0)
        self.assertAlmostEqual(comparison["uncached_cost"]["reduction_fraction"], -.5)
