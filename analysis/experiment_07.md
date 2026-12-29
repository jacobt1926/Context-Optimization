# R7 cross-repository validation

**Completed December 26, 2026. All 360 paid attempts passed the audit.**

R6b reduced estimated cost by **12.78% against R4** at the same solve rate. Against full history it saved **3.49%** and solved two more attempts. That meets the quality criterion but misses the 15% savings target. The uncertainty interval includes both savings and a cost increase against full history.

**Decision.** Keep R6b as the candidate for R8. Keep full history as the default and R4 as a control. R7 tested read-only questions, so these results do not establish performance during code edits or long sessions.

## Live results

Every strategy saw the same 60 questions twice. All 120 matched sets are included, including the tool-limit failure. Estimated costs use the frozen rates and recorded cache usage.

| Strategy | Solved | Input tokens | Estimated cost | Cost per solve | Elapsed seconds |
|---|---:|---:|---:|---:|---:|
| Full history | 115/120 (95.8%) | 3,410,410 | $0.277487 | $0.002413 | 858.9 |
| R4 compact search | 117/120 (97.5%) | 3,973,675 | $0.307041 | $0.002624 | 873.2 |
| R6b adaptive reads | 117/120 (97.5%) | 3,282,350 | $0.267807 | $0.002289 | 870.6 |

Positive savings mean lower total cost. Intervals are 95% paired bootstrap estimates from 10,000 draws. We resampled questions within each repository and task category, keeping both repetitions together. Solve-rate changes are in percentage points.

| Comparison | Savings | Savings interval | Solve-rate change | Solve-rate interval |
|---|---:|---:|---:|---:|
| R6b vs R4 | 12.78% | 2.36% to 21.35% | 0.00 | 0.00 to 0.00 |
| R6b vs full history | 3.49% | -19.72% to 20.50% | +1.67 | 0.00 to +4.17 |
| R4 vs full history | -10.65% | -45.82% to 12.62% | +1.67 | 0.00 to +4.17 |

R6b and R4 exchanged three wins each across six attempts. Each question had the same total solves over its two repetitions for both strategies, so every paired bootstrap sample gave a zero difference. This result does not guarantee equal accuracy on new questions.

R6b used 17.40% fewer input tokens than R4 and 3.75% fewer than full history. Pricing all inputs at the ordinary rate with output charges unchanged gives savings of 16.73% and 3.57%, respectively. R6b reduced cost per solve by 5.14% against full history, while its total elapsed time increased by 11.7 seconds.

### Where savings came from

All percentages below are savings relative to full history. Negative numbers mean higher cost. The rows by repository and by question type summarize the same data in two ways.

| Slice | Matched sets | R4 savings | R6b savings | Solves, full / R4 / R6b | R6b excerpts |
|---|---:|---:|---:|---:|---:|
| LeRobot | 40 | -9.93% | 18.78% | 39 / 40 / 40 | 6 |
| FastAPI | 40 | 23.20% | 13.36% | 37 / 38 / 38 | 2 |
| pandas | 40 | -30.38% | -9.76% | 39 / 39 / 39 | 5 |
| Direct lookup | 30 | 2.53% | 26.36% | 30 / 30 / 30 | 12 |
| Cross-file trace | 30 | -28.98% | -9.74% | 29 / 30 / 30 | 0 |
| Behavior prediction | 30 | 23.93% | 26.99% | 29 / 29 / 29 | 1 |
| Symptom investigation | 30 | 0.28% | 8.63% | 27 / 28 / 28 | 0 |

R6b was cheaper than R4 on only 58 of 120 pairs. Its median paired cost was 0.41% higher. Against full history, R6b was cheaper on 74 pairs and the median paired saving was 5.15%.

Two questions explain much of the aggregate improvement over R4. Excluding both repetitions of `pandas/display_truncation` and `lerobot/no_frames` reduces R6b savings over R4 from 12.78% to 5.18%. R6b returned no excerpts for either question. On the second pass of the pandas question, R6b carried a 725,069-byte file into later requests and used 583,974 input tokens, compared with 27,350 for full history. Dropping just that question raises R6b savings against full history to 12.44%, still below target. The main results retain every attempt.

### Excerpts and missed solves

R6b shortened 13 of 180 reads (7.2%). Nine followed definition searches and four used the early shortcut. These 13 attempts covered seven distinct questions. Every strategy solved all 13. R6b used 20,932 input tokens versus 75,281 for full history and cost 68.77% less on this subset. The agent's choices determined which attempts received excerpts, so these differences cannot isolate the effect of pruning. R6b never requested a full read after an excerpt. Its three rereads occurred elsewhere.

All 28 resumed attempts succeeded. The 11 misses in the full run fall into four cases. We kept the frozen grading rules.

| Question | Misses | What happened |
|---|---:|---|
| `fastapi/no_schema_body` | 3 | Returned the string `"yes"` instead of the boolean `true`. This was R6b's only loss on a pair that full history solved. |
| `pandas/compression_ext` | 3 | Returned `null` for a field requiring `true`. |
| `fastapi/missing_keys` | 4 | Counted two dictionary keys where one remained. |
| `lerobot/text_limits` | 1 | Full history exhausted the tool budget. |

No R6b miss involved an excerpt. Future prompts should specify the required JSON types.

### What to test in R8

Of 552 R6b tool outputs, just 22 reached 100,000 formatted bytes. Those 17 file reads and five searches accounted for **61.0% of all tool-output bytes shown across requests** (8,213,779 of 13,460,215). File reads alone contributed 70.5% of the 5,548,608 bytes repeated after the first presentation. These counts exclude prompts, schemas and serialization overhead. Bytes are a measure of payload size, not a direct estimate of billed tokens. The cutoff is exploratory.

Test a large-file outline with on-demand sections and a full-read option first. Hold search behavior fixed. Measure total cost, cost per solve, recovery calls and solve rate, especially on cross-file traces. Evaluate search limits separately so the effect of each change is measurable.

### Audit and interruption

The original run stopped after attempt 332 at $0.750179 estimated spend. The continuation started at 333 with the baseline for `lerobot/transport_defaults` and added $0.102156 under a separate $0.15 threshold. Total estimated spend was **$0.852336**. The continuation retained all original records unchanged. The audit reconciled 360 attempts, 1,663 turns and 1,704 requested tool calls with SQLite, the schedule, grades, pricing and aggregates.

| Included data | Matched sets | R6b savings vs full history | R6b savings vs R4 |
|---|---:|---:|---:|
| First pass | 60 | 3.60% | 17.68% |
| Complete sets before pause | 110 | 0.92% | 11.97% |
| All except the set split by the pause | 119 | 3.44% | 12.73% |
| Full study | 120 | 3.49% | 12.78% |

Cache state may have changed during the pause. Removing the single split set changed both estimates by less than 0.06 percentage points. This check cannot rule out effects on subsequent requests.

The combined report, database and analysis are in `experiments/live-r7-20261226T201505373578Z-continued`. The original checkpoint remains in the sibling directory without the suffix. Both directories are local and ignored by Git. See [audit instructions](../benchmarks/README.md#verify-the-completed-december-26-study).

## Study design

- Use 20 new questions each for LeRobot, FastAPI and pandas. Each repository
  has five lookups, five cross-file traces, five behavior predictions and
  five symptom investigations. The tasks use exact, typed JSON answers.
  These are read-only comprehension tasks. No code edits or test execution
  are available to the agent.
- Run every question twice with full history, R4 compact search and R6b.
  Every strategy sees the same initial prompt and snapshot. Only R6b has
  the optional symbol argument. Its cost includes this larger tool schema.
  The six possible orders each occur 20 times. Each strategy changes
  position on the second pass. This balances order but cannot eliminate
  effects of cache reuse.
- Pin seed 42, the SDK, code, case files, sources, 12 turns, 12 tool calls and
  the 70% excerpt ceiling. See [setup and commands](../benchmarks/README.md).
  The two new packages are held out from selector development. The questions
  were written for this study, so results cannot establish general performance
  across all repositories or longer coding sessions.

## Offline check

All 360 attempts completed without tool errors. Each comparison contains
120 pairs. The replay uses one deterministic search from the prompt followed
by one prescribed file per turn. It memoizes identical offline searches
within the same immutable snapshot. Avoid interpreting replay timings as
live tool latency.

| Repository | Baseline request bytes | R4 | R6b | R6b reduction vs R4 |
|---|---:|---:|---:|---:|
| LeRobot | 3,169,022 | 2,656,598 | 2,479,238 | 6.68% |
| FastAPI | 7,158,314 | 7,115,322 | 7,140,926 | −0.36% |
| pandas | 22,835,402 | 18,706,662 | 18,731,574 | −0.13% |
| All | 33,162,738 | 28,478,582 | 28,351,738 | 0.45% |

R6b shortened 8 of 188 scripted reads, covering four distinct questions
about LeRobot. The single-word probes cannot trigger a focused definition
search. The live model can use such searches and can choose different files.
The extra schema bytes outweighed first-read savings on FastAPI and pandas.
The live study retained all 60 questions.
No solve rates, paid savings or task completion times follow from this replay.

## Original live analysis plan

The primary incremental comparison is R6b against R4. Also measure each
against the baseline. The existing project targets apply to the cumulative
comparison with baseline, at least 15% lower estimated cost and at most five
percentage points of solve-rate loss. Treat evidence as inconclusive when
intervals cannot rule out an unacceptable quality loss. Review every lost
solve. Favor R4 if R6b offers no meaningful incremental benefit.

Use the report for results by repository and task group. A recovery read
means a later full read of a previously shortened path. Review traces to
determine why it happened. Compare rate-based estimated cost with uncached
cost, which prices all input at the ordinary rate and keeps output pricing
unchanged. Include unsuccessful attempts and inspect cost per solve, token
counts, elapsed time, turn limits, median paired changes and extreme pairs.

After a complete run, pass its printed directory to the audit command.

```powershell
python -B -m analysis.experiment_07 $runDirectory
```

The audit checks the schedule, task and tool records, grades and aggregates.
It writes analysis.json alongside the report. On live data it reports changed
solve pairs and 95% bootstrap intervals using 10,000 draws. Questions are
resampled within repository and task category, keeping both repetitions
together. Partial runs retain descriptive checkpoints only.
