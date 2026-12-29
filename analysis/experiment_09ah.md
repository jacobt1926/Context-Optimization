# R9a-H held-out validation

**December 29, 2026 · Offline checks complete. No live measurements yet.**

Does R9a reduce estimated cost by at least 15% while keeping solve-rate loss
within five percentage points on new material? The [development comparison](experiment_09av.md)
found 69.01% lower estimated cost. It used questions that influenced the design.
Report the new estimates separately even if they disagree.

## Material

| Python package | Release | Python files | Questions |
|---|---|---:|---:|
| Click | 8.5.1 | 17 | 20 |
| Jinja2 | 3.1.6 | 25 | 20 |
| urllib3 | 2.7.0 | 36 | 20 |

Each project contributes five lookups, five behavior predictions, five cross-file
traces and five investigations. The [question manifests](../benchmarks/heldout)
include typed answer keys and supporting lines. Each prompt names the required
JSON fields and types. The grader checks the entire object, including exact
types. Neither agent receives the answer key, evidence locations or scripted
replay instructions.

These are installed Python package trees. Upstream docs, external test suites
and non-Python assets are outside the snapshots. They are smaller than the
development corpus and may be familiar from model training. This study tests
read-only comprehension under a different mix of tasks and project sizes.
It cannot establish performance for code edits, other models or other languages.

## Frozen comparison

The [protocol](../benchmarks/phase_a_r9ah.json) pins the original R9a runner hash,
model, SDK, prices, two repetitions, seed 42, and 12 turns and 12 tool calls per
attempt. The validation digest covers the new questions, keys, source fingerprints,
runner wrapper, audit and recovery logic. Before the first request the loader
checks all three installed versions and hashes the relative paths and LF-normalized
contents of every Python file. It checks every evidence line against those files
and gives tools access to one temporary package snapshot at a time.

The baseline returns unmodified results and R9a can compact searches and read
selected code or full files. Both retain full history. Each pair gets identical
prompts and fresh histories. Each agent starts ten pairs per project on pass one.
The order reverses on pass two, for 120 pairs and 240 attempts. Treat the two
repetitions as observations of one question when estimating uncertainty.

Use the [run instructions](../benchmarks/README.md#r9a-h-held-out-validation).
Keep wrong answers, incomplete responses and limit stops in the denominator.
Stop on infrastructure failure. For a recoverable connection failure, verify
the checkpoint, preserve the original directory, and repeat both arms of the
interrupted pair. Include discarded known charges in the spend check. Refuse
to restart a completed study.

## Decision rule

- Compare summed estimated inference costs on all matched pairs. The target is
  at least 15% savings. Report the paired 95% interval and flag uncertainty if
  it crosses the target.
- Subtract baseline solve rate from R9a solve rate. If the 95% interval extends
  below minus five percentage points, the study cannot establish acceptable
  quality. Report an interval wholly below the margin as a failure.
- Resample whole questions within project and task type, keeping both repetitions
  together, with 10,000 bootstrap draws and seed 42. Include cost per solve,
  input and output tokens, elapsed time, changed solves, order effects, and
  sensitivity to omitting both passes of the question with the costliest pair.
- Review misses only after completion. Keep this result fixed if R9b or another
  optimization is developed later. Reserve fresh material for future validation.

## Offline checks

All 240 scripted attempts passed the SQLite audit. The guided replay supplied
known evidence locations for direct line reads. The recovery replay allowed
whole-file expansion. Five of the 60 scripted search terms returned no matches.
Both arms still followed the predetermined file paths. Neither scenario measures
how a live agent will search, what it will cost or how often it will be right.

| Scripted scenario | Baseline request bytes | R9a request bytes |
|---|---:|---:|
| Guided line reads | 8,549,476 | 851,587 |
| Full recovery | 8,549,476 | 8,813,265 |

A separate mock-client test interrupted the second pair, resumed from the
first complete pair, audited all 120 pairs and rejected a repeat launch.
The historical live R9a-V audit still reproduced the original result.
