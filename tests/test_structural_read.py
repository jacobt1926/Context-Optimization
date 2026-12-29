import tempfile
import unittest
from pathlib import Path

from structural_read import read_symbol, select_source
from tools import repository


PAD = "# irrelevant\n" * 60


class StructuralReadTests(unittest.TestCase):
    def test_recursive_dependencies_and_cycle(self):
        code = ("BITS = 8\nMAX = 2 ** BITS - 1\n"
                "def a(x): return b(x) / MAX\n"
                "def b(x): return a(x - 1) if x else MAX\n")
        result = select_source(code + PAD, "a")
        self.assertEqual(result.text, code)
        self.assertEqual(result.reason, "selected")

    def test_class_decorators_alias_and_annotation(self):
        code = ("from __future__ import annotations\n"
                "from external import decorator as wrap\n"
                "N: int = 5\n@wrap(N)\nclass A:\n    def run(self): return N\n")
        self.assertEqual(select_source(code + PAD, "A").text, code)

    def test_async_and_unicode(self):
        code = "async def café():\n    return '☕'\n"
        self.assertEqual(select_source(PAD + code, "café").text, code)

    def test_fallbacks(self):
        code = "def f(): return N\n"
        for src, reason in [(code, "budget"), (code * 2, "target"), ("def :", "parse"),
                            ("N=1\nN=2\n" + code, "ambiguous"),
                            ("from x import *\n" + code, "wildcard"), (PAD, "target")]:
            with self.subTest(reason=reason):
                result = select_source(src, "f")
                self.assertEqual((result.text, result.reason), (src, reason))

    def test_byte_threshold(self):
        code = "def f(): return '☕'\n"
        source = code + "#" * 10
        ratio = len(code.encode()) / len(source.encode())
        self.assertEqual(select_source(source, "f", ratio).text, code)
        self.assertEqual(select_source(source, "f", ratio - .001).text, source)

    def test_tool_boundary(self):
        code = "def f(): return 1\n"
        with tempfile.TemporaryDirectory() as root, repository(root):
            for path in ("a.py", "a.txt"):
                Path(root, path).write_text(code + PAD, encoding="utf-8")
            self.assertEqual(read_symbol("a.py"), code + PAD)
            self.assertEqual(read_symbol("a.py", "f"), code)
            self.assertEqual(read_symbol("a.txt", "f"), code + PAD)
            self.assertIn("error", read_symbol("../outside.py", "f"))

    def test_conditional_dependency_falls_back(self):
        src = "if flag:\n    from x import N\nelse:\n    N = 0\ndef f(): return N\n" + PAD
        self.assertEqual(select_source(src, "f").text, src)

    def test_long_chain(self):
        code = "N0 = 1\n" + "".join(f"N{i} = N{i-1}\n" for i in range(1, 1100))
        code += "def f(): return N1099\n"
        self.assertEqual(select_source(code + PAD * 20, "f").text, code)

    def test_shared_dependency_and_unused_import(self):
        code = "N = 42\ndef a(): return N\ndef b(): return N\ndef f(): return a()+b()\n"
        src = "import unused\n" + code + PAD
        self.assertEqual(select_source(src, "f").text, code)
