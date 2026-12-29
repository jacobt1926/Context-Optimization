# R9a-V | Full history versus optimized tool output

**R9a reduced estimated inference cost by 69.01% and used 3,102,557 fewer input tokens.** The plain agent solved 116 of 120 attempts and R9a solved 115. Both project thresholds were met on these development questions. A fresh evaluation is next.

## What changed

The baseline keeps the entire conversation and returns raw searches and whole files. R9a also retains the entire conversation. It compacts search results, selects excerpts when the target is clear, can show outlines of large Python files and accepts explicit line ranges. Both agents can retrieve the full source.

This comparison measures the combined system. The [separate R8 comparison](experiment_09a.md) isolates the direct range change. An earlier estimate of 59.88% compared R9a with a baseline from a different run. The paired study below supersedes that estimate.

## Results from December 28, 2026

| Metric | Plain baseline | R9a | Change |
|---|---:|---:|---:|
| Estimated inference cost | $0.343347 | $0.106414 | −69.01% |
| Estimated cost per correct answer | $0.002960 | $0.000925 | −68.74% |
| Input tokens | 4,673,178 | 1,570,621 | −66.39% |
| Output tokens | 26,144 | 29,534 | +12.97% |
| Correct attempts | 116/120 | 115/120 | −1 |
| Solve rate | 96.67% | 95.83% | −0.83 percentage points |
| Model turns | 555 | 625 | +12.61% |
| Tool requests | 583 | 666 | +14.24% |
| Mean elapsed time per attempt | 9.85 s | 10.06 s | +2.15% |

The two arms together cost an estimated $0.449760. This is a rate-based estimate from usage logs. It does not measure GPU compute. The agent made more calls but carried less text forward. Across repeated presentations, file output fell from 12.92 MB to 1.58 MB and search output fell from 5.69 MB to 3.70 MB. R9a made 182 direct reads, of which six covered the whole file. It returned no outlines in this run.

| Repository | Baseline solves | R9a solves | Estimated cost reduction |
|---|---:|---:|---:|
| FastAPI | 38/40 | 38/40 | 72.98% |
| LeRobot | 39/40 | 39/40 | 49.93% |
| pandas | 39/40 | 38/40 | 78.05% |

### How consistent were the savings?

R9a was cheaper on 93 of 120 pairs. The median pair saved 46.60%. The overall figure uses summed costs, so expensive attempts contribute more. Removing both passes of `pandas/display_truncation`, the question with the most expensive pair, left 66.97% savings. Pricing every input at the ordinary rate left 64.23%. Savings were 69.63% when the baseline ran first and 68.40% when R9a ran first.

### Which answers changed?

Both solved 112 pairs. The baseline alone solved four, R9a alone solved three, and both missed one. Each agent hit the tool limit once. The strict grader counted both limit stops as misses and preserved the original answer types.

| Question | Pass | Outcome |
|---|---:|---|
| `fastapi/no_schema_body` | 1 | Baseline only. R9a returned the string `"eligible"` where a Boolean was expected. |
| `fastapi/missing_keys` | 1 and 2 | R9a alone solved pass one and the baseline alone solved pass two. Each wrong answer counted two keys instead of one. |
| `pandas/compression_ext` | 1 and 2 | Baseline only on pass one. Both missed pass two. The wrong answers used `null` for a Boolean. |
| `lerobot/act_timestamps` | 1 | Baseline only. R9a exhausted its tool calls. |
| `fastapi/body_status` | 2 | R9a only. The baseline returned the wrong value for `early`. |
| `lerobot/gamepad_action` | 2 | R9a only. The baseline exhausted its tool calls. |

## Design and uncertainty

Sixty read-only code comprehension questions were run twice per agent, for 240 attempts and 120 paired comparisons. Each pair received the same prompt and a fresh history. The order reversed on pass two. Both used gpt-6-luna, SDK 3.74.1, the same repository snapshots, a 12-turn and 12-tool-call budget and exact typed JSON grading. All attempts passed the SQLite audit, with no excluded pairs or resumptions.

The paired bootstrap resampled questions within repository and task type, keeping both repetitions together across 10,000 draws with seed 42.

| Measure | Estimate | 95% interval | Project criterion |
|---|---:|---:|---|
| Estimated cost reduction | 69.01% | 60.34% to 75.30% | At least 15% |
| Solve-rate change | −0.83 pp | −4.17 to +2.50 pp | At most 5 pp of loss |

The interval allows a small accuracy loss. These results cover one model and familiar questions, and do not establish performance on unseen repositories or code editing tasks.

## Next decision

Keep R9a and the plain baseline fixed. Before tuning search pagination, prepare new questions and independent answer keys, preferably on repositories outside the development set. Specify the expected JSON types in both prompts. Freeze the questions, sources, scoring rules and run order before the first paid call. Use the same paired design and decision criteria. Report the held-out result separately even if it disagrees with this one. If the quality interval still permits more than five points of loss, call that result inconclusive.

[Runner and audit instructions](../benchmarks/README.md) · [Frozen protocol](../benchmarks/phase_a_r9av.json) · [Per-attempt measurements](r9av_metrics.csv)
