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

    def measure(self, model, input, tools):
        # A compact JSON proxy, not provider wire bytes or token counts.
        payload = json.dumps({"input": input, "tools": tools}, default=vars,
                             ensure_ascii=False, separators=(",", ":"))
        self.sizes.append(len(payload.encode("utf-8")))

    def create(self, *, model, input, tools):
        self.measure(model, input, tools)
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


class OutlineReplay(Replay):
    """Two offline scenarios only. Evidence anchors never enter live requests."""
    def __init__(self, case, repetition, *, direct=False):
        super().__init__(case, search_first=True)
        self.anchors = dict(zip(case.reads, case.anchors))
        self.full = repetition == 2
        self.direct = direct and not self.full
        self.expansions = 0

    def create(self, *, model, input, tools):
        from outline_read import HEADER
        from tools import read_file

        if input[-1].get("output", "").startswith(HEADER):
            path = json.loads(input[-2].arguments)["path"]
            symbol = ""
            if not self.full:
                source = read_file(path)
                line = source.count("\n", 0, source.index(self.anchors[path])) + 1
                spans = [(int(a), int(b)) for a, b in re.findall(
                    r"^(\d+)-(\d+) ", input[-1]["output"], re.M) if int(a) <= line <= int(b)]
                if spans:
                    lo, hi = min(spans, key=lambda pair: pair[1] - pair[0])
                else:
                    lo, hi = max(1, line-20), line+20
                    hi = min(hi, source.count("\n") + int(not source.endswith("\n")))
                symbol = f"{lo}-{hi}"
            self.expansions += 1
            self.measure(model, input, tools)
            call = SimpleNamespace(type="function_call", name="read_file",
                                   call_id=f"expand_{self.expansions}",
                                   arguments=json.dumps(dict(path=path, symbol=symbol)))
            return SimpleNamespace(status="completed", output=[call], output_text="", usage=None)
        result = super().create(model=model, input=input, tools=tools)
        if self.direct:
            for call in result.output:
                if call.name == "read_file":
                    path = json.loads(call.arguments)["path"]
                    source = read_file(path)
                    line = source.count("\n", 0, source.index(self.anchors[path])) + 1
                    call.arguments = json.dumps(dict(path=path, start_line=max(1, line-20),
                                                     end_line=line+20))
        return result
