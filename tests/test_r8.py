import json
import tempfile
import unittest
from collections import Counter
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

from benchmarks import validation as v
from benchmarks.__main__ import matches_protocol, schedule
from benchmarks.report import summarize
from context_manager import unpack_search
from database import initialize_database
from init_agent import run_task
from outline_read import HEADER, MAX_OUTLINE_BYTES, MIN_BYTES, OutlinePolicy
from read_policy import AdaptivePolicy
from tests.test_benchmarks import call, reply
from tests.test_read_policy import read, search
from tool_registry import outline_schemas, structural_schemas, tool_schemas
from tools import repository

CODE = ("# initial\nSIZE = 4\nclass Box:\n    @staticmethod\n"
        "    async def fetch():\n        return 'sample'\n"
        "def total(): return 9\n")
LARGE = CODE + "#" * (MIN_BYTES - len(CODE.encode()))


class OutlineTests(unittest.TestCase):
    def test_threshold_and_fallback(self):
        p = OutlinePolicy("unknown")
        for src, path in [(LARGE[:-1], "x.py"), (LARGE, "x.txt"), ("!"+LARGE, "x.py"),
                          ("#"*MIN_BYTES, "x.py")]:
            self.assertEqual(p.choose(src, path)[0].text, src)
        self.assertEqual(p.choose(LARGE, "x.py", "")[0].text, LARGE)
        self.assertEqual(p.choose(LARGE, "x.py", can_expand=False)[0].text, LARGE)
        index = p.choose(LARGE, "x.py")[0]
        self.assertEqual(index.reason, "outline")
        self.assertIn("4-6 def Box.fetch", index.text)
        self.assertIn("2-2 var SIZE", index.text)
        self.assertNotIn("sample", index.text)

    def test_prioritize_r6b_and_recovery(self):
        p = OutlinePolicy("total")
        a = AdaptivePolicy("total", early=True)
        out = p.choose(LARGE, "x.py")
        self.assertEqual(out, a.choose(LARGE, "x.py"))
        self.assertEqual(out[0].reason, "selected")
        p.record_result("x.py", "selected")
        self.assertEqual(p.choose(LARGE, "./x.py")[0].reason, "recovery")
        p = OutlinePolicy("unknown")
        p.observe("def total", {"x.py": [{"line": 7}]})
        self.assertEqual(p.choose(LARGE, "x.py")[0].reason, "selected")

    def test_expansions_and_invalid_sections(self):
        p = OutlinePolicy("unknown")
        p.record_result("src\\x.py", "outline")
        def get(symbol):
            return p.choose(LARGE, "src/./x.py", symbol)[0]
        self.assertEqual(get("Box.fetch"), get("4-6"))
        self.assertTrue(get("Box.fetch").text.endswith("    @staticmethod\n    async def fetch():\n        return 'sample'\n"))
        self.assertTrue(get("1-1").text.endswith("# initial\n"))
        self.assertTrue(get("8-8").text.endswith(LARGE.split("\n")[-1]))
        for value in ("0-3", "4-3", "1-9", "-1", "missing", "9"*9000+"-2"):
            self.assertEqual(get(value).reason, "invalid-section")
        for value in ("", None, "1-8"):
            self.assertEqual(get(value).text, LARGE)
        self.assertEqual(p.choose(LARGE, "src/x.py", "missing", can_expand=False)[0].text, LARGE)
        self.assertEqual(p.choose(LARGE, "other.py", "4-6")[0].reason, "outline")

    def test_bounded_index_and_duplicate_names(self):
        p = OutlinePolicy("unknown")
        src = "def repeated(): pass\n" * 6000
        index = p.choose(src, "x.py")[0].text
        self.assertLessEqual(len(index.encode()), MAX_OUTLINE_BYTES)
        self.assertIn("truncated", index)
        p.record_result("x.py", "outline")
        self.assertEqual(p.choose(src, "x.py", "repeated")[0].reason, "invalid-section")
        self.assertEqual(p.choose(src, "x.py", "2-2")[0].reason, "section")

    def run_script(self, turns, strategy="r8", **kwargs):
        client = Mock()
        client.responses.create.side_effect = turns
        with tempfile.TemporaryDirectory() as tmp, repository(tmp), closing(
                initialize_database(":memory:")) as conn:
            Path(tmp, "sample.py").write_text(LARGE, encoding="utf-8")
            result = run_task(conn, client, "unknown", strategy=strategy, **kwargs)
            row = summarize(conn, result.task_id)
        calls = client.responses.create.call_args_list
        outputs = {o["call_id"]: o["output"] for o in calls[-1].kwargs["input"]
                   if isinstance(o, dict) and "output" in o}
        return result, row, calls, outputs

    def test_compact_search_and_multiple_followups(self):
        result, row, calls, outputs = self.run_script([
            reply(search("s", "SIZE")), reply(read("a")), reply(read("b", symbol="Box.fetch")),
            reply(read("c", symbol="2-2")), reply(read("d", symbol="")), reply()])
        self.assertEqual(calls[0].kwargs["tools"], outline_schemas)
        self.assertNotEqual(outline_schemas, structural_schemas)
        self.assertEqual(unpack_search(outputs["s"])["sample.py"][0]["line"], 2)
        self.assertEqual([s["reason"] for s in result.selections],
                         ["outline", "section", "section", "outline-full"])
        self.assertTrue(outputs["a"].startswith(HEADER))
        self.assertEqual(outputs["d"], LARGE)
        self.assertEqual(row["masked_requests"], 0)
        for c in row["tool_calls"][1:]:
            self.assertEqual(c["observation_bytes"], MIN_BYTES)
            self.assertEqual(c["formatted_bytes"], len(outputs[c["call_id"]].encode()))

    def test_batch_and_budget(self):
        result, _, _, _ = self.run_script([reply(read("a"), read("b", symbol="4-6")),
                                           reply(read("c", symbol="4-6")), reply()])
        self.assertEqual([s["reason"] for s in result.selections], ["outline", "outline", "section"])
        for opts in ({"max_tool_calls": 1}, {"max_turns": 2}):
            _, _, _, outputs = self.run_script([reply(read("a")), reply()], **opts)
            self.assertEqual(outputs["a"], LARGE)

    def test_isolation(self):
        for strategy, schema in (("baseline", tool_schemas), ("r6b", structural_schemas)):
            _, _, calls, outputs = self.run_script([reply(read("a")), reply()], strategy)
            self.assertEqual(calls[0].kwargs["tools"], schema)
            self.assertEqual(outputs["a"], LARGE)
        result, row, _, _ = self.run_script([reply(call("x", "../outside.py")), reply()])
        self.assertFalse(result.selections)
        self.assertEqual(row["calls_error"], 1)

    def test_balanced_frozen_plan(self):
        plan = list(schedule(v.ALL, 2, "r8", 42))
        self.assertEqual(len(plan), 240)
        self.assertEqual(Counter(a for _, _, a in plan[:120:2]), {"r6b": 30, "r8": 30})
        for i in range(0, 120, 2):
            self.assertEqual(plan[i][1], plan[i+1][1])
            self.assertEqual(plan[i][1], plan[i+120][1])
            self.assertEqual(plan[i][2], plan[i+121][2])
            self.assertNotEqual(plan[i][2], plan[i+120][2])
        self.assertFalse(matches_protocol("r8", "r8", 2, 42))
        with patch("benchmarks.__main__.code_fingerprint",
                   return_value="19c4fd8116939e7a1da354de07f436deecb8eb2e5a9ab8a48e069ab4707f483e"):
            self.assertTrue(matches_protocol("r8", "r8", 2, 42))
        with patch("benchmarks.__main__.code_fingerprint", return_value="different"):
            self.assertFalse(matches_protocol("r8", "r8", 2, 42))
