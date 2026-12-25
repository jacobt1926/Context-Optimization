import json
import unittest
from types import SimpleNamespace as Item
from unittest.mock import Mock, patch

import init_agent as agent


def reply(*items, text=""):
    return Item(output=list(items), output_text=text, usage=None)


def listing(key):
    return Item(type="function_call", name="list_directory", arguments='{"path":"."}', call_id=key)


@patch("builtins.print")
class AgentTests(unittest.TestCase):
    def setUp(self):
        self.history = []
        self.client = Mock()
        self.create = self.client.responses.create

    def test_batch_and_followup(self, _):
        a, b = listing("a"), listing("b")
        b.name, b.arguments = "read_file", '{"path":"src/orders.py"}'
        answer = Item(type="message")
        self.create.side_effect = [reply(a, b), reply(answer, text="Done")]
        agent.run_agent(self.client, "inspect", self.history)
        first, second = self.create.call_args_list
        self.assertEqual(first.kwargs["tools"], agent.tool_schemas)
        self.assertEqual(len(first.kwargs["input"]), 1)
        _, x, y, left, right = second.kwargs["input"]
        self.assertEqual([x, y], [a, b])
        self.assertEqual([left["call_id"], right["call_id"]], ["a", "b"])
        self.assertIn("src", json.loads(left["output"]))
        self.assertIn("def calculate_total", right["output"])
        self.assertIs(self.history[-1], answer)

    def test_budget(self, _):
        self.create.return_value = reply(listing("a"), listing("b"))
        agent.run_agent(self.client, "inspect", self.history, max_tool_calls=1)
        self.assertIn("error", json.loads(self.history[-1]["output"]))
        self.assertEqual(self.create.call_count, 1)

    def test_turn_limit(self, _):
        self.create.return_value = reply(listing("a"))
        agent.run_agent(self.client, "inspect", self.history, max_turns=2)
        self.assertEqual(self.create.call_count, 2)

    def test_timeout(self, _):
        self.create.side_effect = TimeoutError()
        agent.run_agent(self.client, "inspect", self.history)
        self.assertEqual(self.create.call_count, 1)
