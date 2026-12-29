"""R8 fallback for large Python reads. Parse source without executing it."""
import ast
import posixpath
import re

from read_policy import AdaptivePolicy, THRESHOLD
from structural_read import DEFINITIONS, Selection

MIN_BYTES = 100_000
MAX_OUTLINE_BYTES = 16_384
HEADER = "# Python outline (no bodies)"
RANGE = re.compile(r"([1-9][0-9]{0,8})-([1-9][0-9]{0,8})")


def entries(body, prefix=""):
    """Qualified definitions, including decorators and direct class members."""
    for node in body:
        if isinstance(node, DEFINITIONS):
            name = prefix + node.name
            start = min([node.lineno] + [d.lineno for d in node.decorator_list])
            is_class = isinstance(node, ast.ClassDef)
            yield start, node.end_lineno, "class" if is_class else "def", name
            if is_class:
                yield from entries(node.body, name + ".")
        elif not prefix and isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    yield node.lineno, node.end_lineno, "var", target.id


def outline(source, body, *, direct=False):
    count = source.count("\n") + int(not source.endswith("\n"))
    parts = [f'{HEADER}, {count} lines. '
             'Call read_file again with symbol="start-end" (inclusive line numbers), '
             'a listed name, or "" for full file. Imports and other code may be omitted.\n']
    if direct:
        parts[0] = (f'{HEADER}, {count} lines. Use start_line=120, end_line=165, '
                    'a listed symbol or symbol="" for full file. Imports and other code may be omitted.\n')
    size = len(parts[0].encode())
    suffix = "# Index truncated. Other lines available by range.\n"
    for start, end, kind, name in entries(body):
        line = f"{start}-{end} {kind} {name}\n"
        size += len(line.encode())
        if size + len(suffix) > MAX_OUTLINE_BYTES:
            if len(parts) > 1:
                parts.append(suffix)
            break
        parts.append(line)
    return "".join(parts) if len(parts) > 1 else None


def section(source, body, symbol):
    """Line ranges also allow access to imports, comments and duplicate names."""
    match = RANGE.fullmatch(symbol)
    if match:
        start, end = map(int, match.groups())
    else:
        spans = [(lo, hi) for lo, hi, _, name in entries(body) if name == symbol]
        if len(spans) != 1:
            return None
        start, end = spans[0]
    return line_span(source, start, end)


def line_span(source, start, end, *, direct=False):
    # Match AST physical lines, including source containing form feeds.
    lines = source.split("\n")
    count = len(lines) - int(source.endswith("\n"))
    if direct:
        end = min(end, count)
    if not 1 <= start <= end <= count:
        return None
    if start == 1 and end == count:
        return Selection(source, "range-full" if direct else "outline-full")
    text = "\n".join(lines[start-1:end])
    if end < len(lines):
        text += "\n"
    return Selection(f"# Partial file (lines {start}-{end} of {count})\n" + text,
                     "range" if direct else "section")


class OutlinePolicy(AdaptivePolicy):
    direct = False

    def __init__(self, prompt):
        super().__init__(prompt, early=True)
        self.outlined = set()

    def record_result(self, path, reason):
        """Called only once the complete tool batch has been delivered."""
        path = posixpath.normpath(path.replace("\\", "/"))
        self.record(path, reason == "selected")
        if reason == "outline":
            self.outlined.add(path)

    def choose(self, source, path, symbol=None, threshold=THRESHOLD, *, can_expand=True):
        path = posixpath.normpath(path.replace("\\", "/"))
        if path in self.outlined:
            if not symbol:
                return Selection(source, "outline-full"), "outline"
            try:
                result = section(source, ast.parse(source).body, symbol)
            except (ValueError, SyntaxError, RecursionError):
                result = None
            if result:
                return result, "outline"
            if not can_expand:
                return Selection(source, "outline-full"), "outline"
            return Selection('Unknown, ambiguous or invalid section. Use a listed range '
                             'like "10-30" or symbol="" for the full file.', "invalid-section"), "outline"

        result, origin = super().choose(source, path, symbol, threshold)
        if (result.reason in ("selected", "recovery", "parse", "full") or not can_expand
                or path in self.reads or len(source.encode()) < MIN_BYTES):
            return result, origin
        try:
            index = outline(source, ast.parse(source).body, direct=self.direct)
        except (ValueError, SyntaxError, RecursionError):
            index = None
        if not index:
            return result, origin
        return Selection(index, "outline"), result.reason


class RangePolicy(OutlinePolicy):
    """R9a explicit ranges bypass automatic selection, including on first read."""

    direct = True

    def record_result(self, path, reason):
        if reason != "invalid-range":
            super().record_result(path, "selected" if reason == "range" else reason)

    def choose(self, source, path, symbol=None, threshold=THRESHOLD, *, can_expand=True,
               start_line=None, end_line=None):
        if start_line is not None or end_line is not None:
            if (type(start_line) is int and type(end_line) is int and symbol is None
                    and 1 <= start_line <= end_line):
                result = line_span(source, start_line, end_line, direct=True)
                if result:
                    return result, "range"
            count = source.count("\n") + int(not source.endswith("\n"))
            return Selection(f'Invalid range. File has {count} lines. Use symbol="" for full file.',
                             "invalid-range"), "range"
        result, origin = super().choose(source, path, symbol, threshold, can_expand=can_expand)
        if result.reason == "invalid-section":
            result = Selection('Unknown section. Use start_line=120, end_line=165 or symbol="" '
                               'for full file.', "invalid-section")
        return result, origin
