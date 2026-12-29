"""R9a-H data. Isolate one exact, read-only Python source tree per question."""
import hashlib
import json
from collections import Counter
from contextlib import contextmanager
from importlib.metadata import distribution
from pathlib import Path
from tempfile import TemporaryDirectory

from benchmarks.cases import Case, Suite
from benchmarks.validation import GROUPS

DATA = Path(__file__).parent
REVISIONS = {"click": "8.5.1", "jinja2": "3.1.6", "urllib3": "2.7.0"}
PACKAGES = {
    "click": (17, "708f2ed5f21e16a7b7c67aae437e390469e4d92df1f041aa4742d22a08437de6"),
    "jinja2": (25, "03258c05e68a3754d2c4218feb82b398c8c09f9a77a59b735b141c18ff08d2eb"),
    "urllib3": (36, "c2bc574dc1b6a34e072dab21104be3d01cd7152fe7ce8c66ff7876a48ea56594"),
}
TYPES = {bool: "boolean", int: "integer", str: "string"}


def rows(name):
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


def cases_for(name):
    cases = []
    for row in rows(name):
        key = row["expected"]
        evidence = row["evidence"]
        group = row["group"]
        minimum = {"lookup": 1, "behavior": 1, "cross_file": 2, "investigation": 2}[group]
        if not key or len(evidence) < minimum or any(not lines or not all(lines) for lines in evidence.values()):
            raise ValueError(f"Missing key or evidence for {name}/{row['name']}")
        types = ", ".join(f"{field} ({TYPES[type(value)]})" for field, value in key.items())
        question = row["question"] + " JSON field types: " + types + "."
        cases.append(Case(f"{name}/{row['name']}", question, key,
                          tuple(f"{name}/{file}" for file in evidence), group,
                          tuple(lines[0] for lines in evidence.values())))
    if (Counter(c.group for c in cases) != {g: 5 for g in GROUPS}
            or len({c.name for c in cases}) != 20 or len({c.prompt for c in cases}) != 20):
        raise ValueError(f"Invalid held-out questions for {name}")
    return cases


ALL = tuple(case for name in REVISIONS for case in cases_for(name))
SUITE = Suite("r9ah", (), sum(count for count, _ in PACKAGES.values()), ALL)


def copy_package(name, source, root):
    source = source.resolve(strict=True)
    digest = hashlib.sha256()
    files = sorted(source.rglob("*.py"), key=lambda f: f.relative_to(source).as_posix())
    content = {}
    for file in files:
        relative = file.relative_to(source).as_posix()
        if file.is_symlink() or not file.resolve().is_relative_to(source):
            raise ValueError(f"Unexpected path in {name}: {relative}")
        data = file.read_bytes().replace(b"\r\n", b"\n")
        digest.update(relative.encode() + b"\0" + data + b"\0")
        content[relative] = {line.strip() for line in data.decode("utf-8").splitlines()}
        target = root / name / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(data)
    if (len(files), digest.hexdigest()) != PACKAGES[name]:
        raise ValueError(f"Source drift for {name} {REVISIONS[name]}")
    for row in rows(name):
        for path, lines in row["evidence"].items():
            if path not in content or not content[path].issuperset(lines):
                raise ValueError(f"Missing evidence for {name}/{row['name']} in {path}")


@contextmanager
def sources():
    with TemporaryDirectory() as tmp:
        roots = {}
        for name, version in REVISIONS.items():
            package = distribution(name)
            if package.version != version:
                raise ValueError(f"Expected {name} {version}, found {package.version}")
            roots[name] = Path(tmp).resolve() / name
            copy_package(name, package.locate_file(name), roots[name])
        yield roots
