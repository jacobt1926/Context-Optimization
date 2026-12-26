"""A scripted client for testing logging and context size without simulating model quality."""
import json
import re
from itertools import islice
from types import SimpleNamespace


class Replay:
    def __init__(self, case, batch_size=1, *, search_first=False):
        self.responses = self
        self.reads = iter(case.reads)
        self.batch_size = batch_size
        self.calls = 0
        self.sizes = []
        self.search = None
        if search_first:
            # A deterministic probe from the question, independent of the answer key.
            words = re.findall(r"\b[A-Za-z_]\w*\b", case.question)
            self.search = next((w for w in words if "_" in w or any(c.isupper() for c in w[1:])),
                               case.name)

    def create(self, *, model, input, tools):
        # A compact JSON proxy, not provider wire bytes or token counts.
        payload = json.dumps({"input": input, "tools": tools}, default=vars,
                             ensure_ascii=False, separators=(",", ":"))
        self.sizes.append(len(payload.encode("utf-8")))
        items = []
        if self.search is not None:
            items.append(SimpleNamespace(type="function_call", name="search_files", call_id="search_1",
                                         arguments=json.dumps({"query": self.search})))
            self.search = None
        for path in islice(self.reads, 0 if items else self.batch_size):
            self.calls += 1
            items.append(SimpleNamespace(type="function_call", name="read_file",
                                         call_id=f"read_{self.calls}",
                                         arguments=json.dumps({"path": path})))
        return SimpleNamespace(status="completed", output=items, output_text="", usage=None)
