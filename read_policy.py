"""R5 selection uses task-local evidence from completed, earlier turns."""
import ast
import posixpath
import re
from collections import defaultdict

from structural_read import DEFINITIONS, Selection, select_source

THRESHOLD = .70
EXCERPT = "# Partial file (R5)\n"


def _excerpt(source, symbol, threshold):
    result = select_source(source, symbol, threshold)
    if result.reason != "selected":
        return result
    shown = EXCERPT + result.text
    if len(shown.encode()) > threshold * len(source.encode()):
        return Selection(source, "budget")
    return Selection(shown, "selected")


class ReadPolicy:
    def __init__(self, prompt):
        self.words = set(re.findall(r"\w+", prompt))
        self.lines = defaultdict(set)
        self.queries = defaultdict(set)

    def observe(self, query, hits):
        for path, matches in hits.items():
            path = posixpath.normpath(path)
            if query.strip():
                self.queries[path].add(query.strip())
            self.lines[path].update(m["line"] for m in matches)

    def choose(self, source, path, symbol=None, threshold=THRESHOLD):
        """Return the selected text and the source of the targeting decision."""
        if not path.endswith(".py") or symbol == "":
            return Selection(source, "full"), "full"
        if symbol is not None:
            return _excerpt(source, symbol, threshold), "explicit"
        try:
            definitions = [n for n in ast.parse(source).body if isinstance(n, DEFINITIONS)]
        except (ValueError, SyntaxError, RecursionError):
            return Selection(source, "parse"), "none"
        named = [n for n in definitions if n.name in self.words]
        if len(named) == 1:
            return _excerpt(source, named[0].name, threshold), "prompt"
        path = posixpath.normpath(path)
        lines = self.lines.get(path)
        if not named and lines and len(self.queries[path]) >= 2:
            lo, hi = min(lines), max(lines)
            for node in definitions:
                start = min([node.lineno] + [d.lineno for d in node.decorator_list])
                if start <= lo and hi <= node.end_lineno:
                    return _excerpt(source, node.name, threshold), "search"
        return Selection(source, "full"), "none"
