# R6 adaptive reads · development prototype

Does a deterministic first-read shortcut save enough to justify its mistakes?
Compare R6b against R6a on matched tasks. Both keep full history, R4 search
formatting, the R5 tool schema and a 70% byte ceiling including the label.

## Decisions

- R6a needs a prior definition search such as `def total` or `class CameraConfig`.
  A unique hit must match a top-level AST definition by name, file and line.
  Reference counts alone do not establish scope. An explicit symbol must agree.
- R6b adds one exception before any successful read or focused search hit.
  Look for one named top-level definition outside the answer formatting
  instructions. Reject broad wording. For plain classes and bare @dataclass,
  match field names as case-insensitive words separated by spaces, punctuation
  or underscores. Require at least one match. Check the assigned expressions
  of matched fields independently of their type annotations. Accept literals
  and unique same-module aliases leading to literals. Reject unresolved names,
  cycles, calls supplying a requested value, inheritance, detected initialization
  writes and potentially mutating method calls. Simple functions can also use
  typed parameters and local constants. R5 still extracts the entire definition
  and same-file dependencies, subject to the original byte ceiling.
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

## R6b v2 development replay

Run with the R5 database and a clean LeRobot checkout at
53feaef37b67e8f4c23b6953e880ff535e39d6fe.

```powershell
python -B -m analysis.replay_adaptive path/to/runs.db path/to/lerobot
```

The 96 attempts cover 24 repeated questions across both historical arms.
Of 123 first-batch reads, v1 shortened zero and v2 shortened eight under
automatic selection.
The remaining reads had broad wording (51), unresolved
dependencies (23), prior definition hits (17), insufficient evidence (12),
initialization concerns (8) or no field match (4).

| Question | Changed reads | Full bytes per read | Excerpt bytes per read |
|---|---:|---:|---:|
| tracking | 4 | 15,883 | 725 |
| rtc | 4 | 3,720 | 1,389 |

Both excerpts retained the recorded anchors. A separate inspection checked
all four requested values per question against the expected answers after
selection. Across first batches, 69,956 bytes were removed from 1,433,250
original source bytes (4.88%). The denominator includes files that both arms
may shorten through runtime evidence. This measures incremental bytes removed
relative to original source size. It cannot predict spend or solve rate.

R5 omitted symbol arguments. The replay assumes automatic selection, which
can overstate activation. It skips shared decisions when a prior definition
hit rules out the shortcut. Field matching can miss paraphrases and indirect
mutations. Whole-class retention helped on tracking, where only some fields
were named verbatim. Freeze these rules and check coverage on fresh questions
before committing to a paid comparison.
