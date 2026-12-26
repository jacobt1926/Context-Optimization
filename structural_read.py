"""Offline R5 prototype. Never imports or executes the inspected program."""
import ast
from collections import defaultdict
from dataclasses import dataclass

from tools import read_file

DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


@dataclass(frozen=True)
class Selection:
    text: str
    reason: str


def _bindings(node):
    if isinstance(node, DEFINITIONS):
        yield node.name
    elif isinstance(node, (ast.Import, ast.ImportFrom)):
        for alias in node.names:
            yield alias.asname or alias.name.split(".")[0]
    elif isinstance(node, (ast.Assign, ast.AnnAssign)):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            for name in ast.walk(target):
                if isinstance(name, ast.Name) and isinstance(name.ctx, ast.Store):
                    yield name.id


def select_source(source, symbol, threshold=0.70):
    """Keep whole top-level definitions and their static same-file references.

    Conservatively include matching module names even if shadowed locally.
    Dynamic bindings and string-based references are outside this prototype.
    """
    if not 0 < threshold <= 1:
        raise ValueError("threshold must be in (0, 1]")
    if not symbol:
        return Selection(source, "full")
    try:
        body = ast.parse(source).body
    except (ValueError, SyntaxError, RecursionError):
        return Selection(source, "parse")

    index = defaultdict(list)
    keep = set()
    uncertain = set()
    for node in body:
        if not isinstance(node, (*DEFINITIONS, ast.Assign, ast.AnnAssign,
                                 ast.Import, ast.ImportFrom)):
            # Conditional imports, type aliases and other non-simple bindings.
            for child in ast.walk(node):
                uncertain.update(_bindings(child))
                if isinstance(child, ast.Name) and isinstance(child.ctx, (ast.Store, ast.Del)):
                    uncertain.add(child.id)
        if isinstance(node, ast.ImportFrom) and node.module == "__future__":
            keep.add(node)
        for name in _bindings(node):
            index[name].append(node)
    if "*" in index or "*" in uncertain:
        return Selection(source, "wildcard")
    if symbol in uncertain or len(index[symbol]) != 1 or not isinstance(index[symbol][0], DEFINITIONS):
        return Selection(source, "target")

    # Explicit stack avoids Python's recursion limit on long dependency chains.
    pending = [index[symbol][0]]
    while pending:
        node = pending.pop()
        if node in keep:
            continue
        keep.add(node)
        for ref in ast.walk(node):
            if not isinstance(ref, ast.Name) or not isinstance(ref.ctx, ast.Load):
                continue
            matches = index.get(ref.id, ())
            if ref.id in uncertain or len(matches) > 1:
                return Selection(source, "ambiguous")
            pending.extend(matches)

    lines = source.splitlines(keepends=True)
    parts = []
    last = 0
    for node in body:
        if node in keep:
            start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", ())])
            parts.extend(lines[max(last, start - 1):node.end_lineno])
            last = node.end_lineno
    snippet = "".join(parts)
    if len(snippet.encode()) > threshold * len(source.encode()):
        return Selection(source, "budget")
    return Selection(snippet, "selected")


def read_symbol(path, symbol=None):
    """Use the existing repository boundary and preserve tool errors."""
    source = read_file(path)
    if not isinstance(source, str) or not str(path).endswith(".py"):
        return source
    return select_source(source, symbol).text
