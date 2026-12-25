"""Read pinned Git blobs directly, excluding working tree changes and non-Python files."""
import io
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from tools import repository


@contextmanager
def snapshot(repo, suite):
    git = ["git", "-C", str(repo)]
    listing = subprocess.check_output(
        [*git, "ls-tree", "-rz", suite.revision, "--", *suite.roots]
    )
    sources = []
    for entry in listing.split(b"\0"):
        if not entry.endswith(b".py"):
            continue
        metadata, name = entry.split(b"\t", 1)
        mode, kind, oid = metadata.split()
        if mode in (b"100644", b"100755") and kind == b"blob":
            sources.append((name.decode(), oid))
    if len(sources) != suite.files:
        raise ValueError(f"Expected {suite.files} Python files, received {len(sources)}")

    # Batch reads also avoid loading unrelated Git LFS data or executing checkout filters.
    ids = b"".join(oid + b"\n" for _, oid in sources)
    data = io.BytesIO(subprocess.check_output([*git, "cat-file", "--batch"], input=ids))
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        for name, expected in sources:
            oid, kind, size = data.readline().split()
            if oid != expected or kind != b"blob":
                raise ValueError(f"Unexpected object for {name}")
            target = (root / name).resolve()
            if not target.is_relative_to(root):
                raise ValueError("Invalid snapshot path")
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as output:
                output.write(data.read(int(size)))
            if data.read(1) != b"\n":
                raise ValueError(f"Truncated blob for {name}")
        # Verify evidence against the snapshot without exposing the key to the agent.
        for case in suite.cases:
            for index, relative in enumerate(case.reads):
                path = root / relative
                if not path.is_file():
                    raise ValueError(f"{case.name}: missing {relative}")
                if case.anchors and case.anchors[index] not in path.read_text(encoding="utf-8"):
                    raise ValueError(f"{case.name}: missing evidence in {relative}")
        with repository(root):
            yield root
