"""A scripted client for testing logging and context size without simulating model quality."""
import json
from itertools import islice
from types import SimpleNamespace


class Replay:
    def __init__(self, case, batch_size=1):
        self.responses = self
        self.reads = iter(case.reads)
        self.batch_size = batch_size
        self.calls = 0
        self.sizes = []

    def create(self, *, model, input, tools):
        # A compact JSON proxy, not provider wire bytes or token counts.
        payload = json.dumps({"input": input, "tools": tools}, default=vars,
                             ensure_ascii=False, separators=(",", ":"))
        self.sizes.append(len(payload.encode("utf-8")))
        items = []
        for path in islice(self.reads, self.batch_size):
            self.calls += 1
            items.append(SimpleNamespace(type="function_call", name="read_file",
                                         call_id=f"read_{self.calls}",
                                         arguments=json.dumps({"path": path})))
        return SimpleNamespace(status="completed", output=items, output_text="", usage=None)
