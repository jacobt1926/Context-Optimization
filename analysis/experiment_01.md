# Experiment 1 · Keeping the last two tool outputs

**Full history was cheaper and solved more tasks on this LeRobot study.** Masking reduced total input tokens by 22.3%, increased estimated inference cost by 41.8% and lowered the solve rate by 27.1 percentage points. Keep full history as the control.

## Protocol

The December 25, 2026 run used [agent commit c6c5c59](https://github.com/jacobt1926/Context-Optimization/commit/c6c5c5972bdc6223e0c07c276a49c8970e2662a0), [LeRobot commit 53feaef](https://github.com/huggingface/lerobot/tree/53feaef37b67e8f4c23b6953e880ff535e39d6fe) and the frozen `phase_a_v1` settings. GPT-6 Luna had 922 Python files available, 12 model requests and 12 tool executions per attempt. Each of 24 questions ran twice per strategy with fresh history. The second repetition reversed strategy order for each question. The seed controlled scheduling, not model sampling.

All 48 pairs were usable. The audit checked the prompts, order, reported scores, database records and prices for all 523 model responses. No API failure or timeout occurred. Limits count as unsolved and their costs are included. The three pilot questions were excluded.

## Live results

| Measure | Full history | Last two outputs |
|---|---:|---:|
| Solved | 44/48 (91.7%) | 31/48 (64.6%) |
| Incorrect final answers | 2 | 0 |
| Tool limit / turn limit | 2 / 0 | 16 / 1 |
| Estimated USD | 0.078086 | 0.110753 |
| USD per solve | 0.001775 | 0.003573 |
| Input tokens | 1,115,463 | 866,558 |
| Cached reads | 580,754 (52.1%) | 31,413 (3.6%) |
| Cache writes | 499,968 | 784,166 |
| Output tokens | 12,617 | 14,640 |
| Model requests | 237 | 286 |
| Tool executions | 284 | 356 |
| Repeated successful file reads | 0 | 38 |
| Summed task time | 404.1 s | 477.9 s |

Both strategies solved 30 pairs. Only full history solved 14, only masking solved one, and neither solved three. All 14 baseline-only wins came from the longest reference group. Both incorrect baseline answers confused the depth quantization ceiling of 4,095 with the unsigned 16-bit maximum of 65,535.

| Reference evidence | Full history solved | Masked solved | Masked input change | Masked cost change |
|---|---:|---:|---:|---:|
| One file | 16/16 | 16/16 | +52.0% | +85.3% |
| Two files | 14/16 | 15/16 | +10.8% | +86.0% |
| Three to five files | 14/16 | 0/16 | −52.1% | +2.0% |

These groups describe the reference evidence. The agent chose its own files. The shorter inputs in the last group came with 16 unfinished attempts. Among the 30 pairs both strategies solved, masking used 11.4% more input and cost 72.9% more. That subset is descriptive because selecting it depends on the outcome.

## Why the bill increased

At the pinned rates, fewer input tokens saved $0.02489 at the ordinary input price. Masking gave up $0.04944 of cache-read discounts, added $0.00710 in cache-write premiums and added $0.00101 in output cost. The net increase was $0.03267. These are estimates from recorded usage, not a provider invoice.

The masked arm cost more in both passes (+53.4% and +30.9%) and both order groups (+16.7% when full history went first and +67.2% when masking went first). Model variation, caching and different tool choices can all affect these differences. This experiment did not isolate any single mechanism.

## A failure mode to test next

The window counts individual results. When a response requests four tools, the first two results are already masked on the next request. Reconstructing batches from recorded call order and the frozen context code identified 44 such outputs across 21 masked attempts. These were 21 file reads, 20 searches and three directory listings. Thirteen of the affected attempts reached a limit.

For example, the first masked RealSense run requested two file reads and two searches in turn 2. The model received placeholders for both files on turn 3. It requested both files again later and hit the tool limit. This is consistent with reacquisition, though it does not establish why the model made each call.

For Experiment 2, retain the complete latest batch for one request, then apply the two-output rule. Compare that single change with both existing arms. Count outputs hidden on arrival, repeated reads, limit hits, costs and solves. Treat this suite as development data for follow-up changes and confirm promising results on fresh tasks.

## Uncertainty and reproducibility

The 95% bootstrap intervals were **+9.9% to +81.3%** for cost change and **−33.3 to −20.8 percentage points** for solve-rate change. The calculation used 10,000 draws with seed 42, resampling questions within reference groups and keeping both repetitions and strategies together. The intervals describe variation within this small sample. Shared source modules, one repository, strict JSON grading and the specific budgets limit generalization.

Recompute from the project root using the local logs. The audit runs without network access.

```powershell
python -B -m analysis.experiment_01 experiments/live-lerobot-study-20261225T150444382980Z
```

The saved report uses positive values for reductions. This document reports masked minus baseline changes. Raw prompts, answers, tool arguments and SQLite data stay in the ignored experiments directory.
