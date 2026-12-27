# R8 large Python file outlines

**Question.** Can a short index and a follow-up read cost less than sending a large file through the rest of the conversation? The comparison is R6b against R6b with an outline fallback. Both strategies keep R4 search compression and full history. Only the candidate changes the read behavior and its tool description.

**Completed December 27, 2026.** R8 used **680,970 fewer input tokens** and cost **28.71% less than R6b** across 120 matched pairs. It solved three fewer attempts. The result supports further testing on large files. Keep R6b as the control and hold off on switching the default.

## Paid results

The completed run used 60 questions, two passes and two strategies. All 240 attempts are included. Each strategy reached a limit once. Those attempts count as unsolved and retain their costs.

| Measure | R6b | R8 |
|---|---:|---:|
| Solved | 117/120 (97.5%) | 114/120 (95.0%) |
| Input tokens | 3,362,764 | 2,681,794 |
| Output tokens | 25,319 | 26,863 |
| Estimated cost | $0.269233 | $0.191928 |
| Cost per solve | $0.002301 | $0.001684 |
| Turns | 555 | 575 |
| Tool calls requested | 564 | 594 |
| Median time per attempt | 12.92 s | 14.34 s |
| Total elapsed time | 1,742.6 s | 1,837.4 s |

The extra calls were included in the estimates. R8 used 20.25% fewer input tokens, cost 26.84% less per solve and took 5.44% longer overall. Network conditions can affect timings. With ordinary rates applied to all input and output charges unchanged, estimated savings fell to 19.29%. Cached tokens accounted for 49.65% of R8 input versus 41.45% for R6b.

**Uncertainty.** The 95% interval for cost savings ranged from an 8.72% increase to a 50.00% reduction. The solve-rate change was -2.50 percentage points, with a 95% interval of -6.67 to +0.83 points. A loss greater than the five-point tolerance remains possible. The audit used 10,000 paired bootstrap draws, resampling questions within each repository and task category and keeping both passes together. The project target of 15% savings against full history still needs a direct comparison.

### Where the savings came from

| Slice | Pairs | Solves, R6b / R8 | R8 cost savings | R8 input savings | Outlines |
|---|---:|---:|---:|---:|---:|
| FastAPI | 40 | 39 / 37 | 39.64% | 36.88% | 7 |
| LeRobot | 40 | 40 / 40 | 12.73% | 15.47% | 0 |
| pandas | 40 | 38 / 37 | 31.81% | 16.98% | 8 |
| Cross-file trace | 30 | 30 / 29 | 42.85% | 39.22% | 6 |
| Symptom investigation | 30 | 29 / 27 | 22.38% | -5.90% | 9 |
| Behavior prediction | 30 | 29 / 28 | -3.42% | -3.70% | 0 |
| Direct lookup | 30 | 29 / 30 | -23.44% | -4.57% | 0 |

The two sets of rows group the same attempts. Negative savings mean an increase. R8 was cheaper in 57 of 120 pairs. The median pair cost 0.54% more. The first pass saved 47.56% and the second saved 4.29%. Excluding both repetitions of the three largest dollar wins (`pandas/csv_cells`, `pandas/display_truncation` and `lerobot/no_frames`) leaves 6.64% savings. This exploratory check illustrates sensitivity to a few expensive tasks. All attempts stay in the primary estimate.

R8 produced 15 outlines in 14 attempts across seven questions. Fourteen outlines led to at least one section request, producing 20 section reads. One outline had no follow-up. There were no full-file recoveries after an outline and no invalid section responses after an outline.

On those 14 pairs R8 solved 13 versus 14 and cost $0.030765 versus $0.105872. Those pairs contributed 97.16% of the net dollar savings. The other 106 pairs saved 1.35% in aggregate. The model chose which files to read, so this breakdown cannot isolate the causal effect of an outline.

### Every changed solve

Both strategies solved 113 pairs and missed two. R8 alone solved one pair, and R6b alone solved four.

| Question | Pass | Review |
|---|---|---|
| `pandas/display_options` | 1 | R8 solved it in three turns. R6b exhausted its tool budget. |
| `fastapi/missing_keys` | 1 and 2 | R8 returned two retained keys instead of one both times. It received the full file. |
| `pandas/compression_ext` | 1 | R8 returned null where the key required true. It received the full file. Both strategies made this error on pass two. |
| `pandas/rolling_path` | 2 | R8 read three sections, then continued searching through turn 12 without answering. This was the only lost pair with an outline. |

The other shared miss was `fastapi/no_schema_body` on pass one. Both returned the string "yes" instead of the required boolean. No scores were changed.

### R9 plan · proposed, no paid run yet

Keep R8 frozen as the comparison for both experiments. Each candidate changes one tool so we can measure its effect separately. R4 compact search and R6b's confident excerpts stay in both.

| Experiment | Change | What to check |
|---|---|---|
| R9a · Direct line ranges | Let the agent request an inclusive range on the first read, even for a small file. Leave search unchanged. | Correct lines, extra calls, full-file fallbacks and turns left to answer. |
| R9b · Paginated search | Start again from R8. Return the first page of compact hits plus a way to fetch the rest. Leave file reads unchanged. | Hits recovered on later pages, repeated searches, missed evidence and total cost. |

**Start with R9a.** In R8, 50 reads supplied a numeric range in the symbol field. Only 14 returned sections. Seven returned an outline and 29 returned the whole file. Nine other calls copied the literal placeholder `start-end`. Give the model separate integer arguments with a concrete example such as `start_line=120, end_line=165`. Test the first and last lines, incomplete or reversed ranges, conflicting arguments, and recovery to a full read. Replay the recorded requests offline before paying for a comparison.

**Run R9b independently.** Across repeated presentations, file-read bytes fell 56.50% while search bytes rose 49.71%. On the second pass of `pandas/aliases_short`, a search for `columns` returned 754,134 formatted bytes. The attempt used 659,288 input tokens versus 5,223 for R6b. Verify that paging through the same snapshot recovers every original hit in order without gaps or duplicates.

**How to decide.** Keep the 60 existing questions for development. Compare each candidate with R8 under matched limits, pricing and grading. Report cost per solve, total estimated cost, input tokens, latency, changed solves and paired uncertainty. Check how much the largest tasks affect the result. Only test the combination after measuring each change separately.

Use fresh questions with explicit answer types and a matched full-history control before claiming the project target. Aim for at least 15% lower estimated cost and no more than five percentage points of solve-rate loss. If the interval still allows a larger quality loss, keep the result inconclusive.

### Audit record

The verified run is `experiments/live-r8-20261227T214411721786Z`. The frozen settings matched and the audit reconciled 1,130 turns and 1,158 requested tool calls with the database, grades and pricing. Total estimated spend for this run was $0.461162. The earlier connection failure recorded zero turns and is separate. Its cost was unknown. Reproduce the audit from the repository root with the following command.

```powershell
python -B -m analysis.experiment_08 experiments/live-r8-20261227T214411721786Z
```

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

## Original live comparison plan

Use the same pinned snapshots, 60 questions and typed JSON grading as R7. This is a development comparison on familiar questions. Each strategy goes first on 10 of 20 questions per repository and order reverses on pass two. Each of the 240 attempts gets fresh history, the same model, up to 12 turns and 12 tool calls. No replay anchors are provided in live prompts. The optional paid command and the $0.75 post-attempt spending threshold are documented in [the benchmark guide](../benchmarks/README.md#r8-large-python-file-outlines).

Compare matched estimated costs, input tokens, uncached costs, cost per solve, latency and solve rate. Check how often an outline is followed by a section, a full recovery, an error or no follow-up. Review every lost solve, particularly cross-file cases and calls near the limits. Bootstrap the paired results by question within repository and task type, keeping both passes together. The primary comparison measures incremental savings over R6b. A claim about the project's 15% savings target against full history requires a separate matched baseline. Retain the five-percentage-point maximum solve-rate loss criterion.

The frozen runner configuration is in [phase_a_r8.json](../benchmarks/phase_a_r8.json). Prior R7 results remain separately auditable.
