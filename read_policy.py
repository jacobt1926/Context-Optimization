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
OUTLINE = ("r8", "r9a")
STRUCTURAL = ("structural-read", *ADAPTIVE, *OUTLINE)
_DEFINITION = re.compile(r"(?:async\s+)?(?:def|class)\s+([A-Za-z_]\w*)\s*[:(]?")
_BROAD = re.compile(r"\b(trace|follow|across|inherited|overrides?|callers?|dependencies)\b", re.I)


def _tokens(text):
    return " " + " ".join(re.findall(r"[^\W_]+", text.casefold())) + " "


def _assignments(body):
    values = defaultdict(list)
    for stmt in body:
        if isinstance(stmt, ast.AnnAssign):
            targets = [stmt.target]
        elif isinstance(stmt, ast.Assign):
            targets = stmt.targets
        else:
            continue
        for target in targets:
            if isinstance(target, ast.Name):
                values[target.id].append(stmt.value)
    return values


def _local_literal(value, constants, fields):
    """Follow simple aliases only. Do not evaluate inspected Python."""
    visited = set()
    while isinstance(value, ast.Name):
        name = value.id
        bindings = constants.get(name, ())
        if name in visited or name in fields or len(bindings) != 1:
            return False
        visited.add(name)
        value = bindings[0]
    return isinstance(value, ast.Constant)


def _class_veto(node, body, question):
    if node.bases or node.keywords or any(
            not isinstance(d, ast.Name) or d.id != "dataclass" for d in node.decorator_list):
        return "dependency"
    fields = _assignments(node.body)
    requested = {name for name in fields if _tokens(name) in question}
    if not requested:
        return "no-field"
    for method in node.body:
        if not isinstance(method, DEFINITIONS) or method.name not in ("__init__", "__post_init__"):
            continue
        for child in ast.walk(method):
            if (isinstance(child, ast.Attribute) and child.attr in requested
                    and isinstance(child.ctx, (ast.Store, ast.Del))):
                return "initialization"
            if isinstance(child, ast.Call):
                fn = child.func
                if (isinstance(fn, ast.Attribute) or
                        isinstance(fn, ast.Name) and fn.id in ("setattr", "delattr") or
                        any(isinstance(a, ast.Name) and a.id == "self" for a in child.args)):
                    return "initialization"
    constants = _assignments(body[:body.index(node)])
    for name in requested:
        if len(fields[name]) != 1 or not _local_literal(fields[name][0], constants, fields):
            return "dependency"
    return None


def _function_veto(node, body):
    # Inspect executable expressions separately from parameter and return types.
    if node.decorator_list:
        return "dependency"
    constants = _assignments(body[:body.index(node)])
    args = node.args
    params = {a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)}
    for default in (*args.defaults, *args.kw_defaults):
        if default is not None and not _local_literal(default, constants, {}):
            return "dependency"
    for stmt in node.body:
        for child in ast.walk(stmt):
            if isinstance(child, (*DEFINITIONS, ast.Call, ast.Import, ast.ImportFrom, ast.Attribute)):
                return "dependency"
            if (isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load)
                    and child.id not in params and not _local_literal(child, constants, {})):
                return "dependency"
    return None


class AdaptivePolicy:
    """Only completed batches contribute evidence. R6b adds a first-read shortcut."""

    def __init__(self, prompt, *, early=False):
        prompt = prompt.partition(" Return only a JSON object with these exact keys: ")[0]
        self.words = set(re.findall(r"\w+", prompt)) if early and not _BROAD.search(prompt) else set()
        self.question = _tokens(prompt) if self.words else ""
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
            body = ast.parse(source).body
            nodes = [n for n in body if isinstance(n, DEFINITIONS)]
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
            veto = (_class_veto(node, body, self.question) if isinstance(node, ast.ClassDef)
                    else _function_veto(node, body))
            if veto:
                return full(veto)
        result = _excerpt(source, node.name, threshold)
        if result.reason == "selected":
            result = Selection(result.text.replace(EXCERPT, "# Partial file (R6)\n", 1), "selected")
        return result, origin
