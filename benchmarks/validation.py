"""R7 data, source isolation and matched three-arm design."""
import hashlib
import json
import posixpath
import random
import re
from collections import Counter
from contextlib import ExitStack, contextmanager
from importlib.metadata import distribution
from pathlib import Path
from tempfile import TemporaryDirectory
from itertools import combinations

from tool_registry import tool_registry
from tools import repository, validate_path
from .report import aggregate, compare
from .cases import Case, Suite, LEROBOT_REV
from .snapshot import snapshot

DATA = Path(__file__).with_name("r7")
ARMS = ("baseline", "compact-search", "r6b")
GROUPS = ("lookup", "cross_file", "behavior", "investigation")
ROOTS = {"lerobot": "src/lerobot", "fastapi": "fastapi", "pandas": "pandas"}
REVISIONS = {
    "lerobot": LEROBOT_REV,
    "fastapi": "628c34e0cae200564d191c95d7edea78c88c4b5e",
    "pandas": "3dcc6fbbbebc5e85dd3e83fe49b382ca7735cae1",
}
# Digests cover every relative Python path and its LF-normalized source.
PACKAGES = {
    "fastapi": (44, "1ee3f8de13cdba95fb88a1d0c4149c7a1330ee1a3f427448fcee80fed1fbd5ed"),
    "pandas": (1440, "75f8400e5099341eb6ff43bacb807d8b6f11960e174b757c49ae49eb34044785"),
}


def cases_for(name):
    rows = json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))
    cases = tuple(Case(f"{name}/{row['name']}", row["question"], row["expected"],
                       tuple(f"{ROOTS[name]}/{path}" for path in row["evidence"]),
                       row["group"], tuple(row["evidence"].values())) for row in rows)
    if (Counter(c.group for c in cases) != {g: 5 for g in GROUPS}
            or len({c.name for c in cases}) != 20):
        raise ValueError(f"Invalid R7 case manifest: {name}")
    return cases


ALL = tuple(c for name in ROOTS for c in cases_for(name))
SUITE = Suite("r7", (), 922 + sum(n for n, _ in PACKAGES.values()), ALL)


def probe_word(question):
    words = re.findall(r"\b[A-Za-z_]\w*\b", question)
    return max(words, key=lambda w: ("_" in w, len(w)))


def schedule(cases, repeats, seed):
    """Counterbalance position within each repository/task group over two passes."""
    order = list(cases)
    random.Random(seed).shuffle(order)
    offsets = Counter()
    starts = {}
    for case in order:
        repo = case.name.split("/")[0]
        key = repo, case.group
        i = offsets[key]
        offsets[key] += 1
        shift = list(ROOTS).index(repo) + GROUPS.index(case.group)
        # Five tasks per stratum. Flip which direction gets the extra task
        # in half of the strata so each of the six orders occurs 20 times.
        direction = 1 if i % 2 == 0 else -1
        if GROUPS.index(case.group) >= 2:
            direction *= -1
        starts[case.name] = (i + shift, direction)
    for rep in range(repeats):
        for case in order:
            start, direction = starts[case.name]
            for pos in range(3):
                yield rep + 1, case, ARMS[(start + direction * (pos + rep)) % 3]


def copy_package(name, source, root):
    source = source.resolve(strict=True)
    files = sorted(source.rglob("*.py"), key=lambda p: p.relative_to(source).as_posix())
    digest = hashlib.sha256()
    for path in files:
        rel = path.relative_to(source).as_posix()
        if path.is_symlink() or not path.resolve().is_relative_to(source):
            raise ValueError(f"Unexpected source path: {rel}")
        data = path.read_bytes().replace(b"\r\n", b"\n")
        digest.update(rel.encode() + b"\0" + data + b"\0")
        out = root / name / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("xb") as f:
            f.write(data)
    if (len(files), digest.hexdigest()) != PACKAGES[name]:
        raise ValueError(f"{name}: sources differ from the pinned R7 package. See benchmarks/README.md")
    for case in cases_for(name):
        for path, anchor in zip(case.reads, case.anchors):
            if anchor not in (root / path).read_text(encoding="utf-8"):
                raise ValueError(f"{case.name}: missing evidence in {path}")


@contextmanager
def sources(lerobot, fastapi, pandas, offline, *, index_probes=False):
    """Prepare every source before the first call, then scope tools per task."""
    with ExitStack() as stack:
        lr = Suite(LEROBOT_REV, ("src/lerobot", "tests"), 922, cases_for("lerobot"))
        roots = {"lerobot": stack.enter_context(snapshot(lerobot, lr))}
        for name, package in (("fastapi", fastapi), ("pandas", pandas)):
            source = package or distribution(name).locate_file(name)
            roots[name] = Path(stack.enter_context(TemporaryDirectory())).resolve()
            copy_package(name, source, roots[name])
        if offline:
            # Same immutable probe repeated six times. Never cache live searches.
            original = tool_registry["search_files"]
            memo = {}
            indexed = set()

            def probe(query, path="."):
                root = validate_path(path)
                key = root, query
                if index_probes and root in roots.values() and root not in indexed:
                    repo = next(name for name, base in roots.items() if base == root)
                    queries = {probe_word(c.question) for c in cases_for(repo)}
                    for word in queries:
                        memo[root, word] = {}
                    # Immutable, validated Python snapshots only. Walk once per
                    # repository in search_files' depth-first component order.
                    for file in sorted(root.rglob("*.py"), key=lambda f: f.parts):
                        rel = file.relative_to(root).as_posix()
                        text = file.read_text(encoding="utf-8")
                        hits = [word for word in queries if word in text]
                        if not hits:
                            continue
                        lines = text.splitlines()
                        for word in hits:
                            matches = [{"line": i, "match": line} for i, line in enumerate(lines, 1)
                                       if word in line]
                            if matches:
                                memo[root, word][rel] = matches
                    indexed.add(root)
                if key not in memo:
                    memo[key] = original(query, path)
                return memo[key]

            tool_registry["search_files"] = probe
            stack.callback(tool_registry.__setitem__, "search_files", original)
        yield roots


def scope(roots, case):
    return repository(roots[case.name.split("/")[0]])


def recoveries(conn, row):
    """Count full returns on later turns after a partial read of the same path."""
    if not row.get("selections"):
        return 0
    selected = {s["call_id"] for s in row["selections"] if s["reason"] in ("selected", "range")}
    partial = {s["call_id"] for s in row["selections"]
               if s["reason"] in ("outline", "section", "invalid-section", "invalid-range")}
    first = {}
    count = 0
    for turn, call, args in conn.execute("""
        SELECT turn_number, call_id, arguments FROM tool_calls JOIN turns USING(turn_id)
        WHERE task_id=? AND tool_name='read_file' AND tool_calls.status='executed'
        ORDER BY turn_number, tool_call_id""", (row["task_id"],)):
        path = posixpath.normpath(json.loads(args)["path"].replace("\\", "/"))
        if call in selected:
            first.setdefault(path, turn)
        elif call not in partial and path in first and first[path] < turn:
            count += 1
    return count


def breakdown(rows, field, arms=ARMS):
    result = {}
    for label in sorted({r[field] for r in rows}):
        subset = [r for r in rows if r[field] == label]
        result[label] = {
            "totals": {arm: aggregate([r for r in subset if r["strategy"] == arm])
                       for arm in arms if any(r["strategy"] == arm for r in subset)},
            "comparisons": {
                f"{b}_vs_{a}": compare([r for r in subset if r["strategy"] in (a, b)], a, b)
                for a, b in combinations(arms, 2)
            },
        }
    return result
