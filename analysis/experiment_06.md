# R6 adaptive reads · development prototype

Does a deterministic first-read shortcut save enough to justify its mistakes?
Compare R6b against R6a on matched tasks. Both keep full history, R4 search
formatting, the R5 tool schema and a 70% byte ceiling including the label.

## Decisions

- R6a needs a prior definition search such as `def total` or `class CameraConfig`.
  A unique hit must match a top-level AST definition by name, file and line.
  Reference counts alone do not establish scope. An explicit symbol must agree.
- R6b adds one exception before any successful read or focused search hit.
  Look for one top-level name in the question, excluding the answer-key format.
  Reject broad wording, inheritance, decorators, calls, attribute access,
  imports in the target and loaded names outside the parameter set.
  This is a conservative heuristic. It can miss useful annotated functions.
- Both use only earlier completed batches. Several parallel initial reads
  can qualify. A third distinct path across reads, definition hits and the
  current path disables pruning. An explicit empty symbol or a reread of
  an excerpt gets the full file. Per-call reasons are in report.json.
- Neither detects all external dependencies. A unique definition still
  might rely on another file. Dynamic name resolution and inheritance
  need particular scrutiny. No additional model runs inside the selector.

## R5 review

In the first postprocess pair the structural arm ran out of calls before
reading configuration_diffusion.py. In the second schedule pair it used
seven calls before reading a file and never opened schedulers.py. The
compact-search arm opened those files. Search and navigation behavior
diverged before the first excerpt in each case. Causality remains open.

## Offline checks

Run from the repository root using the historical SDK 3.74.1 for protocol tests.

```powershell
python -B -m unittest discover -s tests
python -B -m benchmarks --suite agent --strategy adaptive --repeats 2 --seed 42
```

The scripted client searches one word, so it cannot exercise the focused
definition path. Unit tests exercise this path with a scripted conversation.
These checks establish wiring only. Before paid inference, measure how often
the policies differ on development traces, freeze fresh questions, budget
and stopping rules, then include compact-search and baseline controls for
incremental and cumulative savings. The adaptive pair alone cannot estimate
savings against full history. Keep raw runs private.
