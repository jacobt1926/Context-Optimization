# R7 cross-repository validation

The question is whether the R6b read policy adds value on top of R4 compact
search. R6 compared two read policies on 12 LeRobot questions. Its largest
cost differences came from a broad search and uneven prompt cache reuse.
R7 retains R6b from e3604c7 and adds two controls.

**Status · December 26, 2026.** The paid run stopped at its spending threshold with 28 attempts remaining. See the live results below before running another command.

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
Keep every question in the live study, including those with no shortening.
No solve rates, paid savings or task completion times follow from this replay.

## Live results through attempt 332 · December 26, 2026

**R6b cost 0.92% less than baseline and solved two more attempts.** The observed savings fell short of the 15% target. R6b remains a candidate for localized reads. The evidence is too limited to choose a default policy for general coding tasks.

The runner stopped at the estimated spending threshold after 332 of 360 attempts. Estimated spend reached $0.750179 across all attempts, up from $0.749088 after attempt 331. The threshold was checked after each attempt. All 60 questions ran once and 50 had a complete second pass. The second pass of `lerobot/transport_defaults` contains R4 and R6b only. The tables exclude those two attempts so that every strategy faces the same 110 question–repetition combinations.

| Strategy | Solved | Input tokens | Estimated cost | Cost per solve | Cost at ordinary input rates |
|---|---:|---:|---:|---:|---:|
| Baseline | 105/110 (95.5%) | 2,798,412 | $0.239925 | $0.002285 | $0.291261 |
| R4 compact search | 107/110 (97.3%) | 3,382,897 | $0.270043 | $0.002524 | $0.349185 |
| R6b adaptive reads | 107/110 (97.3%) | 2,867,809 | $0.237711 | $0.002222 | $0.298323 |

R6b used 2.48% more input tokens than baseline. Pricing all input at the ordinary rate while retaining output charges makes R6b 2.42% more expensive than baseline. Cache pricing changed the direction of the estimated cost difference.

Against R4, R6b cost 11.97% less in aggregate and used 15.23% fewer input tokens. R6b was cheaper in 53 of 110 comparisons. Its median paired cost was 0.41% higher. Including the extra R4–R6b pair gives the 12.03% reduction shown in the raw report. The first pass alone, with one observation per strategy for each of the 60 questions, showed 3.60% lower R6b cost than baseline and 57 solves versus 58.

### Where costs changed

Negative values indicate savings against baseline. Each row compares all three strategies on the same attempts.

| Repository | Matched sets | R4 cost change | R6b cost change | Solves, baseline / R4 / R6b |
|---|---:|---:|---:|---:|
| LeRobot | 33 | +15.68% | −7.45% | 32 / 33 / 33 |
| FastAPI | 40 | −23.20% | −13.36% | 37 / 38 / 38 |
| pandas | 37 | +35.48% | +10.46% | 36 / 36 / 36 |

| Question type | Matched sets | R4 cost change | R6b cost change | R6b attempts with excerpts |
|---|---:|---:|---:|---:|
| Direct lookup | 28 | −2.29% | −24.92% | 11 |
| Cross-file trace | 26 | +39.74% | +23.11% | 0 |
| Behavior prediction | 29 | −24.28% | −27.53% | 1 |
| Symptom investigation | 27 | −1.78% | −13.10% | 0 |

### What the traces show

R6b shortened 12 of 163 successful file reads in the matched set. Nine followed a definition search and three used the early shortcut. The 12 attempts covered seven distinct questions across all three repositories. All three strategies solved every one. R6b used 19,073 input tokens versus 62,626 for baseline and cost $0.002752 versus $0.008226. Those reductions of 69.54% in input and 66.55% in cost describe a subset selected by agent behavior. They cannot isolate the effect of pruning. R6b reread three files elsewhere and never requested a full file after an excerpt.

The largest swing came from `pandas/display_truncation`. On the second pass R6b read the 725,069-byte `pandas/core/frame.py` and carried it into later requests. Its cumulative input was 583,974 tokens, versus 198,605 for R4 and 27,350 for baseline. No excerpt was returned. Excluding both repetitions of this question changes R6b savings versus baseline from 0.92% to 11.23%. Excluding this question and `lerobot/no_frames` reduces R6b savings versus R4 from 11.97% to 2.79%. Both questions remain in the main results.

Across the 330 matched attempts, six misses involved returning `"yes"` or `null` where the grading key required a JSON boolean. Four involved miscounting dictionary keys retained by FastAPI. One baseline attempt exhausted the tool budget on `lerobot/text_limits`. No unsuccessful R6b attempt used an excerpt. Keep the frozen scores. Future questions should state the required JSON types explicitly.

### Audit and next steps

The local run is `experiments/live-r7-20261226T201505373578Z`. A read-only check reconciled 332 attempts, 1,536 turns and 1,555 requested tool calls with SQLite, the frozen schedule, grades and pricing. The full-run audit requires 360 attempts. These partial estimates are descriptive. The planned confidence intervals and quality decision remain open.

The continuation passed an offline replay of entries 333–360 in a temporary database. It starts with baseline on `lerobot/transport_defaults`, the third strategy in a partially completed set. A separate test with simulated API responses verified the combined audit. Neither test contributes live observations.

Use [the continuation command](../benchmarks/README.md#finish-the-december-26-checkpoint) to finish the paid study. The same 28 attempts cost about $0.116 on their first pass. A separate $0.15 stop threshold applies after each new attempt. The original report and database remain unchanged. The audit compares the combined result with the first pass, the 110 matched sets before the pause and a sensitivity check dropping the one set split across sessions. This last check cannot eliminate provider cache effects.

### Large observations at the checkpoint

In the 110 matched R6b attempts, 20 of 502 tool outputs shown to the model were at least 100,000 bytes each. They accounted for 7,101,687 of 11,828,114 formatted output bytes across requests (60.0%). Sixteen were file reads and four were searches. Counting every output size, 4,761,061 bytes were repeat presentations beyond the first. File reads contributed 3,334,627 of those repeated bytes (70.0%).

These counts multiply each formatted tool result by the number of subsequent requests that included it. They exclude serialization overhead, prompts, tool schemas and model responses. They measure payload size and do not give a token or dollar estimate. The 100,000-byte cutoff is exploratory.

For R8, test a file outline with an explicit full-read option separately from search limits. Track recovery calls, solve rate and cost per solve. Keep baseline, R4 and frozen R6b as references.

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
