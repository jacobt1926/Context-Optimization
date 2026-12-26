import json
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import Mock

from benchmarks.__main__ import run_suite
from benchmarks.cases import SUITES
from benchmarks.snapshot import snapshot
from database import initialize_database
from init_agent import run_task
from read_policy import AdaptivePolicy
from tests.test_benchmarks import reply
from tests.test_read_policy import SOURCE, read, search
from tools import repository


class AdaptiveTests(unittest.TestCase):
    def test_first_read_is_the_only_difference(self):
        for early in (False, True):
            p = AdaptivePolicy("What does total return?", early=early)
            out, origin = p.choose(SOURCE, "sample.py", "total")
            self.assertEqual(out.reason == "selected", early)
            self.assertEqual(origin, "early" if early else "full")
            p.record("other.py", False)
            self.assertEqual(p.choose(SOURCE, "sample.py")[0].text, SOURCE)

    def test_references_and_definition(self):
        p = AdaptivePolicy("total")
        p.observe("total", {f"{i}.py": [{"line": 2}] for i in range(5)})
        self.assertEqual(p.choose(SOURCE, "sample.py")[0].reason, "insufficient")
        p.observe("def total", {"sample.py": [{"line": 1}]})
        self.assertEqual(p.choose(SOURCE, "./sample.py")[0].reason, "selected")
        self.assertEqual(p.choose(SOURCE, "sample.py", "other")[0].reason, "conflict")
        self.assertEqual(p.choose(SOURCE, "sample.py", "")[0].text, SOURCE)
        p.observe("def total", {"b.py": [{"line": 1}]})
        self.assertEqual(p.choose(SOURCE, "sample.py")[0].text, SOURCE)
        p.record("c.py", False)
        self.assertEqual(p.choose(SOURCE, "sample.py")[0].reason, "distributed")

    def test_first_read_vetoes(self):
        for prompt in ("Trace total", "total other", "What? Return only a JSON object with these exact keys: total"):
            self.assertEqual(AdaptivePolicy(prompt, early=True).choose(SOURCE, "x.py")[0].text, SOURCE)
        p = AdaptivePolicy("total", early=True)
        for src in ("class total(Base): pass", "def total(): return DEFAULT",
                    "def total(): return func()", "def total(): return 1", "def :"):
            self.assertEqual(p.choose(src, "x.py")[0].text, src)

    def test_batch_logging_and_recovery(self):
        client = Mock()
        client.responses.create.side_effect = [
            reply(search("a", "def total"), read("b")),
            reply(read("c", symbol="total")), reply(read("d")), reply()]
        with tempfile.TemporaryDirectory() as root, repository(root), closing(
                initialize_database(":memory:")) as db:
            Path(root, "sample.py").write_text(SOURCE, encoding="utf-8")
            result = run_task(db, client, "total", strategy="r6a")
            args, = db.execute("SELECT arguments FROM tool_calls WHERE call_id='c'").fetchone()
            self.assertEqual(json.loads(args)["symbol"], "total")
            self.assertEqual([s["reason"] for s in result.selections],
                             ["insufficient", "selected", "recovery"])
            self.assertEqual(client.responses.create.call_args.kwargs["input"][-1]["output"], SOURCE)

    def test_pair(self):
        with tempfile.TemporaryDirectory() as folder, closing(initialize_database(":memory:")) as db, \
                snapshot(Path(__file__).resolve().parents[1], SUITES["agent"]), redirect_stdout(StringIO()):
            report = run_suite(db, Path(folder), "agent", "adaptive", 2, 42)
        self.assertEqual(set(report["totals"]), {"r6a", "r6b"})
        self.assertEqual(report["comparison"]["pairs"], 6)
        self.assertTrue(all("selections" in r and not r["masked_requests"] for r in report["tasks"]))

    def test_field_alias_and_unrelated_call(self):
        src = ("BASE = 60\nDEFAULT = BASE\n@dataclass\nclass Camera:\n"
               "    max_fps: int = DEFAULT\n    timeout: float = fetch()\n" + "# pad\n" * 80)
        p = AdaptivePolicy("Camera max FPS?", early=True)
        result, origin = p.choose(src, "camera.py")
        self.assertEqual((result.reason, origin), ("selected", "early"))
        self.assertIn("BASE = 60\nDEFAULT = BASE", result.text)
        for question in ("Camera timeout", "Camera max_fps and timeout", "Camera fps"):
            self.assertEqual(AdaptivePolicy(question, early=True).choose(src, "x.py")[0].text, src)
        self.assertEqual(AdaptivePolicy("Camera max FPS").choose(src, "x.py")[0].text, src)

    def test_unresolved_or_rebound_defaults(self):
        p = AdaptivePolicy("Camera fps", early=True)
        for prefix in ("", "from other import RATE\n", "RATE = RATE\n",
                       "RATE = 60\nRATE = 30\n", "RATE = get_rate()\n"):
            src = prefix + "class Camera:\n    fps: int = RATE\n" + "# pad\n" * 80
            self.assertEqual(p.choose(src, "x.py")[0].reason, "dependency")

    def test_initialization(self):
        p = AdaptivePolicy("Camera fps", early=True)
        for action, expected in (("self.fps = 20", "initialization"),
                                 ("setattr(self, 'fps', 30)", "initialization"),
                                 ("self.configure()", "initialization"),
                                 ("self.color = 'RGB'", "selected"),
                                 ("assert self.fps > 0", "selected")):
            src = ("@dataclass\nclass Camera:\n    fps: int = 60\n"
                   "    def __post_init__(self):\n        " + action + "\n" + "# pad\n" * 80)
            self.assertEqual(p.choose(src, "x.py")[0].reason, expected)

    def test_annotated_function_and_budget(self):
        src = "def scale(x: float) -> float:\n    return x * 2\n" + "# pad\n" * 80
        p = AdaptivePolicy("What does scale do?", early=True)
        self.assertEqual(p.choose(src, "x.py")[0].reason, "selected")
        self.assertEqual(p.choose(src, "x.py", threshold=.01)[0].reason, "budget")
