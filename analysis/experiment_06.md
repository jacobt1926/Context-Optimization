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

## Fresh development suite

The new `lerobot-r6` suite keeps the LeRobot revision and the v2 selector
fixed. Each evidence group has four new questions. The labels describe the
authored evidence paths. An agent might find a different route. These are
development cases on the same repository, with several shared modules.

| Evidence files | Topics | R6b first reads shortened |
|---|---|---:|
| One | EMA validation, DDP flags, execution deadlines, recording UI | 3/4 |
| Two | VQ scheduler boundary, TD-MPC optimizer, transforms, recording timer | 0/4 |
| Three or four | Koch motors, OpenCV backend, SmolVLA tokens and schedule | 0/4 |

All 26 path/anchor pairs were checked against 22 distinct files whose Git
blob IDs matched the pinned tree. The keys were reviewed against the source.
For example, VQ-BeT switches from a multiplier of 1.0 to 0.0 at 20,000
steps and reaches 0.5 after another 250 steps of its 500-step warmup.
SmolVLA scales 1,000 warmup steps by 15,000 / 30,000 to get 500.

A local smoke test used the evidence files and a subset of the repository
for searches. Two alternating passes completed 24 pairs (48 scripted attempts).
The scripted client issues one reference search, then reads the specified
paths in order. It never requests an explicit symbol or definition search.
In one pass R6a returned 361,101 source bytes and R6b returned 320,425.
The 40,676-byte difference (11.26%) comes from EMA, execution and recording
UI. Each excerpt contained the requested values and any needed validation
branch. DDP fell back on ambiguous bindings. Search bytes, prompts and
repeated history are excluded. The second pass checks ordering, adding no
independent questions. This does not estimate live accuracy or cost.

To repeat offline against the complete 922-file checkout, run

```powershell
python -B -m benchmarks --suite lerobot-r6 --repo C:\Users\jacob\lerobot --strategy adaptive --repeats 2 --seed 42
```

A paired pilot could use the same schedule with the existing 12-turn and
12-call caps and $0.75 estimated stop threshold checked after each attempt.
Stop on runner errors and report incomplete pairs separately. Record actual
early selections, recovery reads, paired solves and costs by group. A pilot
can establish whether the shortcut fires under live navigation. Only three
scripted questions differed, so reserve conclusions about quality for a
larger study with separate baseline and compact-search controls.
