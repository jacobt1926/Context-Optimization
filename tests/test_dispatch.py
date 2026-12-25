import unittest

from tool_registry import execute_tool


class DispatchTests(unittest.TestCase):
    def test_read(self):
        self.assertIn("def calculate_total", execute_tool("read_file", '{"path":"src/orders.py"}'))

    def test_list(self):
        self.assertIn("src", execute_tool("list_directory", '{"path":"."}'))

    def test_search(self):
        hits = execute_tool("search_files", '{"query":"calculate_total","path":"src"}')
        self.assertEqual(set(hits), {"src/orders.py"})
        self.assertEqual(len(execute_tool("search_files", '{"query":"calculate_total"}')), 2)

    def test_invalid_calls(self):
        for name, args in [
            ("delete_file", "{}"), ("read_file", "{"), ("read_file", "[]"),
            ("read_file", "{}"), ("read_file", '{"path":null}'),
            ("search_files", '{"query":"x","limit":10}'),
        ]:
            with self.subTest(name=name, args=args):
                self.assertIn("error", execute_tool(name, args))
