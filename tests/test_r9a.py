import json
import unittest
from collections import Counter
from unittest.mock import patch

from benchmarks import validation as v
from benchmarks.__main__ import matches_protocol, schedule
from outline_read import OutlinePolicy, RangePolicy
from tests import test_r8
from tests.test_benchmarks import call, reply
from tests.test_read_policy import read, search
from tool_registry import execute_tool, outline_schemas, range_schemas


class RangeTests(unittest.TestCase):
    run_script = test_r8.OutlineTests.run_script

    def test_physical_lines(self):
        policy = RangePolicy("x")
        for suffix in ("", "\n"):
            text = "one\fmore\n\nπ" + suffix
            for lo, hi, body in [(1, 1, "one\fmore\n"), (2, 2, "\n"), (3, 3, "π"+suffix),
                                 (2, 999, "\nπ"+suffix)]:
                result, origin = policy.choose(text, "notes.txt", start_line=lo, end_line=hi)
                self.assertEqual(origin, "range")
                self.assertEqual(result.text, f"# Partial file (lines {lo}-{min(hi,3)} of 3)\n" + body)
            full, _ = policy.choose(text, "x.py", start_line=1, end_line=9)
            self.assertEqual((full.text, full.reason), (text, "range-full"))
        for text in ("", "a\n"):
            self.assertEqual(policy.choose(text, "x.py", start_line=2, end_line=3)[0].reason,
                             "invalid-range")

    def test_reject_bad_args_before_io(self):
        with patch.dict("tool_registry.tool_registry", {"read_file": self.fail}):
            for low, high in [(0, 1), (-1, 1), (3, 2), (1, False), (True, 3), (1, 2.0),
                              (None, 3), ("1", 2), ([], 5)]:
                args = read("a", start_line=low, end_line=high).arguments
                self.assertIn("error", execute_tool("read_file", args, ranges=True))
            for a in (dict(start_line=1), dict(end_line=1), dict(start_line=1, end_line=2, symbol=""),
                      dict(start_line=1, end_line=2, symbol="Box"), dict(start_line=1, end_line=2, bad=1)):
                self.assertIn("error", execute_tool("read_file", read("x", **a).arguments, ranges=True))
            args = read("a", start_line=1, end_line=2).arguments
            self.assertIn("error", execute_tool("read_file", args, structural=True))
            self.assertIn("error", execute_tool("search_files", '{"query":1}', ranges=True))

    def test_first_read_batch_and_full_recovery(self):
        result, row, calls, outputs = self.run_script([
            reply(read("a", start_line=2, end_line=2), read("b", start_line=7, end_line=7)),
            reply(read("c", start_line=4, end_line=5)), reply(read("d")), reply()], "r9a")
        self.assertEqual(calls[0].kwargs["tools"], range_schemas)
        self.assertEqual(range_schemas[1:], outline_schemas[1:])
        self.assertEqual([s["reason"] for s in result.selections], ["range"] * 3 + ["recovery"])
        self.assertTrue(outputs["a"].endswith("\nSIZE = 4\n"))
        self.assertTrue(outputs["b"].endswith("\ndef total(): return 9\n"))
        self.assertEqual(outputs["d"], test_r8.LARGE)
        self.assertEqual(row["masked_requests"], 0)
        for c in row["tool_calls"]:
            self.assertEqual(c["observation_bytes"], test_r8.MIN_BYTES)
            self.assertEqual(c["formatted_bytes"], len(outputs[c["call_id"]].encode()))

    def test_outline_then_range_and_symbol(self):
        _, _, _, out = self.run_script([reply(read("a")), reply(read("b", start_line=4, end_line=6)),
                                       reply(read("c", symbol="Box.fetch")), reply(read("d", symbol="")),
                                       reply()], "r9a")
        self.assertNotIn("start-end", out["a"])
        self.assertIn("start_line=120", out["a"])
        self.assertEqual(out["b"], out["c"])
        self.assertEqual(out["d"], test_r8.LARGE)
        self.assertIn("start-end", OutlinePolicy("").choose(test_r8.LARGE, "a.py")[0].text)

    def test_budget_errors_and_isolation(self):
        outside = call("o")
        outside.arguments = json.dumps(dict(path="../outside.py", start_line=1, end_line=1))
        _, row, _, out = self.run_script([reply(outside, read("bad", start_line=1)),
                                          reply(read("x", start_line=100, end_line=100)),
                                          reply(read("y", start_line=2, end_line=2)), reply()],
                                         "r9a", max_turns=4, max_tool_calls=4)
        self.assertEqual(row["calls_error"], 2)
        self.assertIn("8 lines", out["x"])
        self.assertIn("SIZE = 4", out["y"])
        _, row, _, _ = self.run_script([reply(read("z", start_line=1, end_line=1)), reply()], "r8")
        self.assertEqual(row["calls_error"], 1)
        for strategy in ("r8", "r9a"):
            _, _, _, out = self.run_script([reply(search("s", "SIZE")), reply()], strategy)
            if strategy == "r8":
                control = out["s"]
            else:
                self.assertEqual(out["s"], control)

    def test_persist_only_numeric_range_fields(self):
        from contextlib import closing
        from database import initialize_database, create_task, log_tool_call
        with closing(initialize_database(":memory:")) as db:
            task = create_task(db, "prompt", "r9a", "mock")
            turn = db.execute("INSERT INTO turns (task_id,turn_number) VALUES (?,1)", (task,)).lastrowid
            for key, value in enumerate((3, "oops", True)):
                log_tool_call(db, turn, str(key), "read_file",
                              dict(path="a", start_line=value, end_line=7, unrelated="ignore"), "executed")
            rows = [json.loads(r[0]) for r in db.execute("SELECT arguments FROM tool_calls ORDER BY tool_call_id")]
            self.assertEqual(rows, [dict(path="a", start_line=3, end_line=7), dict(path="a", end_line=7),
                                    dict(path="a", end_line=7)])

    def test_plan(self):
        plan = list(schedule(v.ALL, 2, "r9a", 42))
        self.assertEqual(len(plan), 240)
        for repo in v.ROOTS:
            self.assertEqual(Counter(a for _, c, a in plan[:120:2] if c.name.startswith(repo + "/")),
                             {"r8": 10, "r9a": 10})
        for i in range(120):
            self.assertEqual(plan[i][1:], plan[120 + (i ^ 1)][1:])
        self.assertTrue(matches_protocol("r9a", "r9a", 2, 42))
        with patch("benchmarks.__main__.code_fingerprint", return_value="changed"):
            self.assertFalse(matches_protocol("r9a", "r9a", 2, 42))
