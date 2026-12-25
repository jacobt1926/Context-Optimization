from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "test_repository"
_root = ContextVar("tool_root", default=ROOT)
SKIP = {".git", "__pycache__", "node_modules", ".env"}


@contextmanager
def repository(path):
    """Scope the read-only tools to one prepared benchmark snapshot."""
    token = _root.set(Path(path).resolve(strict=True))
    try:
        yield
    finally:
        _root.reset(token)


def validate_path(path):
    root = _root.get()
    requested = Path(path)
    if requested.anchor or ":" in str(requested):
        raise PermissionError("Expected a repository-relative path")
    resolved = (root / requested).resolve()
    if not resolved.is_relative_to(root):
        raise PermissionError("Outside repository")
    for part in (*requested.parts, *resolved.relative_to(root).parts):
        if part.rstrip(" .").casefold() in SKIP:
            raise PermissionError("Excluded path")
    return resolved


def _children(directory):
    for child in directory.iterdir():
        try:
            if child.is_symlink() or child.is_junction():
                continue
            yield validate_path(child.relative_to(_root.get()))
        except (OSError, ValueError):
            continue


def list_directory(path="."):
    try:
        return sorted(child.name for child in _children(validate_path(path)))
    except (OSError, ValueError):
        return {"error": "Cannot list directory. Check the path and permissions."}


def _read_text(file):
    if not file.is_file():
        raise OSError("Expected a regular file")
    text = file.read_text(encoding="utf-8")
    if "\x00" in text:
        raise ValueError("Binary file")
    return text


def read_file(path):
    try:
        return _read_text(validate_path(path))
    except UnicodeError:
        return {"error": "Expected a UTF-8 text file."}
    except (OSError, ValueError):
        return {"error": "Cannot read file. Check the path, permissions and file type."}


def search_files(query, path="."):
    if not isinstance(query, str) or not query:
        return {"error": "Provide a nonempty search string."}
    try:
        target = validate_path(path)
        if not target.exists():
            return {"error": "Search path does not exist."}
    except (OSError, ValueError):
        return {"error": "Invalid or inaccessible search path."}

    results = {}
    pending = [target]
    while pending:
        current = pending.pop()
        try:
            if current.is_dir():
                pending.extend(sorted(_children(current), reverse=True))
                continue
            lines = _read_text(current).splitlines()
        except (OSError, ValueError):
            if current == target:
                return {"error": "Cannot search this file or directory."}
            continue

        matches = [
            {"line": idx, "match": line}
            for idx, line in enumerate(lines, start=1)
            if query in line
        ]
        if matches:
            results[current.relative_to(_root.get()).as_posix()] = matches
    return results
