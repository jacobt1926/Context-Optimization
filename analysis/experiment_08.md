# R8 large Python file outlines

**Question.** Can a short index and a follow-up read cost less than sending a large file through the rest of the conversation? The comparison is R6b against R6b with an outline fallback. Both strategies keep R4 search compression and full history. Only the candidate changes the read behavior and its tool description.

## What the agent sees

1. A normal read goes through R6b first. A confident excerpt goes straight to the model. Explicit full reads (`symbol=""`) and recovery after an R6b excerpt still return the whole file.
2. On a first read that would otherwise return a Python file of at least 100,000 UTF-8 bytes, R8 offers a table of contents. It lists functions, classes, qualified methods and simple module assignments, with inclusive line numbers. The index is capped at 16 KiB and marks truncation. The parser does not import the source.
3. After the outline, the agent calls `read_file` on the same path with a listed name such as `FastAPI.__init__` or a range such as `"120-165"`. It can request multiple sections in a batch. An omitted or empty symbol returns the full source. Ambiguous names and invalid ranges give a short correction, or the full file if there is no room for a retry.

Other files, unparseable Python, files without index entries and reads too close to a limit keep the R6b result. An outline needs room for one follow-up call and a final response. Only prior completed batches establish eligibility to request sections. Section bodies do not automatically include dependencies, so the model may need more context. Counts of `sections`, `outline_full_reads`, `invalid_sections` and R6b `recovery_reads` are separate.

## Offline checks

The frozen offline run `experiments/offline-r8-20261227T213814936233Z` completed 240 attempts with zero tool errors. The audit verified the schedule, logged reads, task summaries and aggregates against SQLite. All 120 R6b attempts matched the per-turn request sizes from R7's offline run. A separate mock client exercised 240 simulated live attempts and the audit rejected a deliberately corrupted position.

Each scenario covers the same 60 questions once per strategy. Both use a scripted search followed by prescribed file reads. The first scenario uses the known evidence anchor to request the smallest listed section containing it, or a window around the anchor. The second asks for the full file after every outline. Each scenario counts the additional requests, the tool schemas and previously retained context.

| Follow-up after each outline | R6b request bytes | R8 request bytes | Change vs R6b | Turns, R6b / R8 |
|---|---:|---:|---:|---:|
| Targeted section using known evidence | 14,175,869 | 7,761,407 | -45.25% | 214 / 226 |
| Entire file | 14,175,869 | 15,243,433 | +7.53% | 214 / 226 |

Each pass produced 12 outlines across nine questions, all in FastAPI and pandas. The remaining 51 questions had a small increase from the longer tool description. The median question used 0.15% more bytes even with guided selection. The aggregate benefit was concentrated in large reads. The guided scenario saved 76.20% on FastAPI and 39.45% on pandas. LeRobot used 0.10% more bytes.

These are serialized request sizes. They do not measure tokens, dollars, answer quality or the likelihood of choosing the right section. The two scenarios are intentionally different. Do not pool them or treat them as strict bounds. A live agent can make multiple extra requests or stop after the index.

For an additional check we opened the 17 R7 files whose R6b outputs had at least 100,000 bytes, counting repeated paths. With an unfocused prompt and no prior calls, all 17 produced outlines and all returned the original text on explicit recovery. Initial indexes totaled 50,305 bytes versus 3,865,681 source bytes, before any follow-up. Thirteen original symbol arguments worked unchanged as section requests. Four required another name or range. In particular, an unqualified method can require its class prefix. This was a file-level check, not a replay of the model's decisions.

## Live comparison plan

Use the same pinned snapshots, 60 questions and typed JSON grading as R7. This is a development comparison on familiar questions. Each strategy goes first on 10 of 20 questions per repository and order reverses on pass two. Each of the 240 attempts gets fresh history, the same model, up to 12 turns and 12 tool calls. No replay anchors are provided in live prompts. The optional paid command and the $0.75 post-attempt spending threshold are documented in [the benchmark guide](../benchmarks/README.md#r8-large-python-file-outlines).

Compare matched estimated costs, input tokens, uncached costs, cost per solve, latency and solve rate. Check how often an outline is followed by a section, a full recovery, an error or no follow-up. Review every lost solve, particularly cross-file cases and calls near the limits. Bootstrap the paired results by question within repository and task type, keeping both passes together. The primary comparison measures incremental savings over R6b. A claim about the project's 15% savings target against full history requires a separate matched baseline. Retain the five-percentage-point maximum solve-rate loss criterion.

The frozen runner configuration is in [phase_a_r8.json](../benchmarks/phase_a_r8.json). Prior R7 results remain separately auditable. The live R8 study has not run.
