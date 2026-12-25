"""Run tools against disposable fixtures only."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class ToolTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        project = base / "demo"
        self.repo = project / "test_repository"
        source = Path(__file__).resolve().parents[1]
        shutil.copytree(source / "test_repository", self.repo)
        script = project / "tools.py"
        shutil.copyfile(source / "tools.py", script)
        self.outside = base / "outside.txt"
        self.outside.write_text("fixture_marker")
        (project / "private.txt").write_text("fixture_marker")
        (self.repo / "binary.bin").write_bytes(b"\xff\xfe\x00")
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(project)
        self.tools = {"__file__": str(script), "__name__": "tools"}
        with patch("builtins.print") as output:
            exec(compile(script.read_bytes(), str(script), "exec"), self.tools)
        self.printed = output.called
        os.chdir(self.repo)

    def test_import_quiet(self):
        self.assertFalse(self.printed)

    def test_list(self):
        self.assertIn("src", self.tools["list_directory"]("."))

    def test_read(self):
        self.assertIn("return sum", self.tools["read_file"]("src/orders.py"))

    def test_root_from_project(self):
        os.chdir(self.repo.parent)
        self.assertIn("return sum", self.tools["read_file"]("src/orders.py"))

    def test_parent(self):
        self.assertNotIn("fixture_marker", str(self.tools["read_file"]("../private.txt")))

    def test_missing(self):
        self.assertTrue(self.tools["read_file"]("missing.txt"))

    def test_binary(self):
        result = self.tools["read_file"]("binary.bin")
        self.assertNotIn("\x00", str(result))

    def test_recursive(self):
        hits = self.tools["search_files"]("calculate_total")
        self.assertEqual(sorted(h["line"] for group in hits.values() for h in group), [1, 1, 4])

    def test_scope(self):
        self.assertEqual(len(self.tools["search_files"]("calculate_total", "src")), 1)

    def test_external_search(self):
        self.assertNotIn("fixture_marker", str(self.tools["search_files"]("fixture_marker", self.outside)))

    def test_skips(self):
        (self.repo / ".env").write_text("fixture_marker")
        self.assertFalse(self.tools["search_files"]("fixture_marker"))

    def test_resolved_destination_outside_repository(self):
        with patch.object(Path, "resolve", return_value=self.outside):
            for name, args in [
                ("list_directory", ("src",)),
                ("read_file", ("src/orders.py",)),
                ("search_files", ("fixture_marker", "src")),
            ]:
                with self.subTest(tool=name):
                    self.assertIn("error", self.tools[name](*args))

    def test_link(self):
        try:
            (self.repo / "link.txt").symlink_to(self.outside)
        except OSError as exc:
            self.skipTest(str(exc))
        self.assertFalse(self.tools["search_files"]("fixture_marker"))


if __name__ == "__main__":
    unittest.main()
