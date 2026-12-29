import json
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import Mock

from benchmarks.__main__ import run_suite
from benchmarks.snapshot import snapshot
from benchmarks.cases import SUITES
from database import initialize_database
from init_agent import run_task
from read_policy import EXCERPT, ReadPolicy
from tests.test_benchmarks import call, reply
from tool_registry import execute_tool, structural_schemas, tool_schemas
from tools import repository

PART = "def total():\n    return 1234\n"
SOURCE = PART + "def other(): return 0\n" + "# padding\n" * 30


def search(key, query):
    item = call(key)
    item.name = "search_files"
    item.arguments = json.dumps({"query": query})
    return item


def read(key, **kwargs):
    item = call(key)
    item.arguments = json.dumps(dict(path="sample.py", **kwargs))
    return item


class PolicyTests(unittest.TestCase):
    def test_distinct_queries_one_region(self):
        p = ReadPolicy("compute")
        for _ in range(2):
            p.observe("total", {"sample.py": [{"line": 1}]})
        self.assertEqual(p.choose(SOURCE, "sample.py")[0].text, SOURCE)
        p.observe("1234", {"sample.py": [{"line": 2}]})
        self.assertEqual(p.choose(SOURCE, "./sample.py")[0].text, EXCERPT + PART)
        p.observe("other", {"sample.py": [{"line": 3}]})
        self.assertEqual(p.choose(SOURCE, "sample.py")[0].text, SOURCE)

    def test_schema_isolation(self):
        self.assertNotIn("symbol", tool_schemas[0]["parameters"]["properties"])
        self.assertIn("symbol", structural_schemas[0]["parameters"]["properties"])
        self.assertIn("error", execute_tool("read_file", read("a", symbol="total").arguments))
        for args in ({"symbol": 3}, {"symbol": None}, {"extra": "field"}):
            self.assertIn("error", execute_tool("read_file", read("a", **args).arguments,
                                                structural=True))

    def test_real_agent_batch_visibility_and_metrics(self):
        client = Mock()
        client.responses.create.side_effect = [
            reply(search("a", "total"), search("b", "1234"), read("c")),
            reply(read("d"), read("e", symbol=""), read("f", symbol="other")),
            reply(), reply(read("g")), reply()]
        with tempfile.TemporaryDirectory() as folder, repository(folder), closing(
                initialize_database(":memory:")) as db:
            Path(folder, "sample.py").write_text(SOURCE, encoding="utf-8")
            result = run_task(db, client, "compute", strategy="structural-read")
            self.assertEqual(result.status, "completed")
            self.assertEqual([s["origin"] for s in result.selections],
                             ["none", "search", "full", "explicit"])
            self.assertEqual(tuple(db.execute("SELECT observation_bytes, formatted_bytes FROM tool_calls "
                                        "WHERE call_id='d'").fetchone()), (len(SOURCE), len(EXCERPT + PART)))
            run_task(db, client, "compute", strategy="structural-read")
        calls = client.responses.create.call_args_list
        self.assertEqual(calls[0].kwargs["tools"], structural_schemas)
        history = calls[2].kwargs["input"]
        outputs = {i["call_id"]: i["output"] for i in history if isinstance(i, dict) and "output" in i}
        self.assertEqual(outputs["c"], SOURCE)
        self.assertEqual(outputs["d"], EXCERPT + PART)
        self.assertEqual(outputs["e"], SOURCE)
        self.assertEqual(outputs["f"], EXCERPT + "def other(): return 0\n")
        self.assertEqual(calls[4].kwargs["input"][-1]["output"], SOURCE)

    def test_prompt_ambiguity_and_parse(self):
        p = ReadPolicy("total other")
        self.assertEqual(p.choose(SOURCE, "a.py")[0].text, SOURCE)
        self.assertEqual(p.choose(SOURCE, "a.py", "total")[0].text, EXCERPT + PART)
        self.assertEqual(p.choose("def :", "a.py")[0].reason, "parse")
        self.assertEqual(ReadPolicy("total").choose(SOURCE, "a.py")[0].text, EXCERPT + PART)

    def test_paired_offline_run(self):
        with tempfile.TemporaryDirectory() as folder, closing(initialize_database(":memory:")) as db, \
                snapshot(Path(__file__).resolve().parents[1], SUITES["agent"]), redirect_stdout(StringIO()):
            report = run_suite(db, Path(folder), "agent", "structural", 2, 42)
        self.assertEqual(set(report["totals"]), {"compact-search", "structural-read"})
        self.assertEqual(report["comparison"]["pairs"], 6)
        self.assertIsNone(report["config"]["protocol"])
        self.assertTrue(all(not r["masked_requests"] for r in report["tasks"]))
