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


ADAPTIVE = ("r6a", "r6b")
STRUCTURAL = ("structural-read", *ADAPTIVE)
_DEFINITION = re.compile(r"(?:async\s+)?(?:def|class)\s+([A-Za-z_]\w*)\s*[:(]?")
_BROAD = re.compile(r"\b(trace|follow|across|inherited|overrides?|callers?|dependencies)\b", re.I)


class AdaptivePolicy:
    """Only completed batches contribute evidence. R6b adds a first-read shortcut."""

    def __init__(self, prompt, *, early=False):
        prompt = prompt.partition(" Return only a JSON object with these exact keys: ")[0]
        self.words = set(re.findall(r"\w+", prompt)) if early and not _BROAD.search(prompt) else set()
        self.locations = defaultdict(set)
        self.reads = set()
        self.partial = set()

    def observe(self, query, hits):
        match = _DEFINITION.fullmatch(query.strip())
        if match:
            for path, rows in hits.items():
                for row in rows:
                    self.locations[match[1]].add((posixpath.normpath(path), row["line"]))

    def record(self, path, selected):
        path = posixpath.normpath(path)
        self.reads.add(path)
        if selected:
            self.partial.add(path)

    def choose(self, source, path, symbol=None, threshold=THRESHOLD):
        path = posixpath.normpath(path)

        def full(reason):
            return Selection(source, reason), "full"

        if symbol == "" or not path.endswith(".py"):
            return full("full")
        if path in self.partial:
            return full("recovery")
        focused = {p for hits in self.locations.values() for p, _ in hits}
        if len(self.reads | focused | {path}) >= 3:
            return full("distributed")
        try:
            nodes = [n for n in ast.parse(source).body if isinstance(n, DEFINITIONS)]
        except (ValueError, SyntaxError, RecursionError):
            return full("parse")
        targets = [n for n in nodes if self.locations.get(n.name) == {(path, n.lineno)}]
        origin = "definition"
        if not targets and not self.reads and not focused:
            targets = [n for n in nodes if n.name in self.words]
            origin = "early"
        if len(targets) != 1:
            return full("ambiguous" if targets else "insufficient")
        node = targets[0]
        if symbol is not None and symbol != node.name:
            return full("conflict")
        if origin == "early":
            # Conservative first pass. Reject inheritance, calls, decorators and
            # unresolved loads, even if a name could be resolved elsewhere.
            params = {a.arg for a in ast.walk(node) if isinstance(a, ast.arg)}
            if (node.decorator_list or isinstance(node, ast.ClassDef) and (node.bases or node.keywords)
                    or any(isinstance(n, (ast.Call, ast.Import, ast.ImportFrom, ast.Attribute))
                           or isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
                           and n.id not in params for n in ast.walk(node))):
                return full("dependency")
        result = _excerpt(source, node.name, threshold)
        if result.reason == "selected":
            result = Selection(result.text.replace(EXCERPT, "# Partial file (R6)\n", 1), "selected")
        return result, origin
