# Experiment 3 — Selective observation retention

**Selective retention matched full history on solves and cost 22.6% more.** Keeping successful reads visible removed all repeat file requests in this run. It recovered 16 solves compared with the batch rule, including 13 on the hardest group. Full history remains the lowest-cost strategy.

## Live results · December 25, 2026

All 216 attempts passed the frozen v3 audit, including the order, prompts, answer keys, visibility counts, database records and cost calculations. The three strategies ran together on 24 LeRobot questions repeated three times. All 1,144 model requests had known costs. There were no timeouts or API failures. The estimated combined cost was $0.387347. All 176 submitted answers were correct. Every unsolved attempt hit a limit.

| Measure | Full history | Batch rule | Selective retention |
|---|---:|---:|---:|
| Solved | 64/72 (88.9%) | 48/72 (66.7%) | 64/72 (88.9%) |
| One reference file | 24/24 | 24/24 | 24/24 |
| Two reference files | 24/24 | 21/24 | 24/24 |
| Three to five reference files | 16/24 | 3/24 | 16/24 |
| Tool limit / turn limit | 6 / 2 | 20 / 4 | 8 / 0 |
| Repeat file requests (executed / blocked) | 0 / 0 | 46 / 12 | 0 / 0 |
| Model requests / tool executions | 366 / 449 | 412 / 515 | 366 / 453 |
| Estimated cost | $0.105152 | $0.153310 | $0.128885 |
| Estimated cost per solve | $0.001643 | $0.003194 | $0.002014 |
| Input tokens | 1,492,788 | 1,268,628 | 1,270,755 |
| Cached input | 780,018 (52.3%) | 119,525 (9.4%) | 327,846 (25.8%) |
| Cache writes | 654,409 | 1,073,802 | 879,078 |
| Output tokens | 19,429 | 20,718 | 18,678 |
| Summed task time | 746.9 s | 794.4 s | 703.9 s |

Repeat requests count paths successfully read on an earlier turn. All 58 repeats under the batch rule followed a hidden read, across 27 attempts. The audit includes calls blocked at the tool limit. Selective retention masked some output on 186 requests across 67 attempts. No new result was hidden on arrival in any strategy.

### Why 14.9% fewer input tokens cost more

At the frozen rates, the 222,033 fewer input tokens saved $0.02220 at ordinary prices. Fewer output tokens saved another $0.00038. Lost cache-read discounts added $0.04070 and higher write premiums added $0.00562. The net increase was **$0.02373**. These are estimates from recorded usage. The runner changed previously sent text on 162 requests under selective retention, which could interrupt prefix reuse. The logs cannot isolate the cause of each cache miss.

Selective retention cost more than full history in every repetition, order position and file group. The one-file, two-file and multi-file groups contributed $0.00162, $0.00962 and $0.01249 respectively to the increase. The 43.0 seconds saved overall included 35.4 seconds less tool execution time. Treat timing as descriptive.

### Paired outcomes and uncertainty

| Selective retention versus | Both solved | Retention only | Other only | Neither | Solve-rate change (95% interval) | Cost change (95% interval) |
|---|---:|---:|---:|---:|---:|---:|
| Full history | 61 | 3 | 3 | 5 | 0.0 pp (−5.6 to +6.9) | +22.6% (+7.4% to +38.6%) |
| Batch rule | 48 | 16 | 0 | 8 | +22.2 pp (+11.1 to +34.7) | −15.9% (−39.4% to +16.4%) |

Here pp means percentage points, and positive cost changes mean higher spend. The JSON uses the opposite sign for cost reduction. The observed tie leaves a quality loss larger than five points possible. The savings against the batch rule are also uncertain. Only 24 distinct questions contributed to the intervals.

Each loss against full history hit the 12-tool limit. No loss involved a repeat file request.

| Case and repetition | Task IDs, full / retention | What the tool log shows for retention |
|---|---:|---|
| schedule 1 | 50 / 51 | Three listings and six searches left room for three reads. The next three reads were blocked. |
| streaming 1 | 56 / 55 | Six searches, one listing and five reads exhausted the budget before episode_pool.py. |
| leader 3 | 164 / 163 | A repeated search for num_retry in the motors directory was blocked. File contents remained visible. |

Selective retention alone solved calibration repetitions 1 and 3 and schedule repetition 3. Both missed postprocess in all three repetitions, leader in repetition 1 and schedule in repetition 2.

**Decision.** The cost target failed. Keep full history as the control. Next, test reducing large search results before they first enter history, then keeping the resulting text unchanged to preserve cacheable prefixes. Check for lost evidence and extra searches before generalizing.

## One change to Experiment 2

The candidate (`keep-reads`) keeps the latest two tool outputs or the entire newest batch, whichever is larger. It also retains every successful `read_file` result until the attempt ends. A file still counts toward the window, so retaining it never brings back an older search. Errors, listings and searches age out as before. The agent uses execution status to identify successful reads and keeps that information outside the model input.

For example, on the first `leader` attempt under `mask-2-batch`, the model requested three files again on turn 11. The previous search had pushed all three results out of view and the tool budget blocked all three requests. Under the new policy all three earlier reads would still be visible at that point.

## Offline evidence

The replay uses the 72 saved Experiment 2 batch-policy trajectories. It holds tool choices, order, batch boundaries and stopping points fixed. There were 39 repeat requests across 21 attempts, including 24 executed and 15 blocked. The counts below describe what the agent could see when it made those requests.

| On the same 72 traces | Full history | Experiment 2 batch rule | Selective retention |
|---|---:|---:|---:|
| Repeat requests with the prior file hidden | 0/39 | 39/39 | 0/39 |
| New outputs hidden on arrival | 0 | 0 | 0 |
| Requests with any masked output | 0 | 219 | 219 |
| Requests that changed a previously sent output | 0 | 219 | 184 |
| Cumulative tool-output body bytes | 10,875,517 | 4,247,989 | 6,572,132 |

The replay uses stand-ins for result bodies, logged UTF-8 sizes for visible outputs and the placeholder length for masked ones. It excludes terminal batches with no next request. Selective retention reduced body bytes by 39.6% versus full history. It still changed earlier text 184 times, which could limit cache reuse. These measures cannot predict live decisions, token counts, cache hits or cost.

The separate frozen scripted replay completed 216 attempts. It issues only successful file reads, so selective retention should exactly match full history. Both sent 891,997 serialized request bytes per pass versus 803,480 for the batch rule. Each of the three passes agreed. Mixed-tool tests also check the actual outgoing payload.

## Live design and decision rule

Use [phase_a_v3.json](../benchmarks/phase_a_v3.json) with the same 24 LeRobot development questions, model, tools, grader, prices and 12-request and 12-tool limits as Experiment 2. Each attempt starts fresh and the model chooses its tools. Provider caches may persist. With seed 42 each strategy occupies each position once per question over three repetitions. Each of six orders occurs four times per repetition. There are 72 matched triplets and at most 2,592 model requests.

The previous 216 attempts cost an estimated $0.403. The runner checks estimated spend after each attempt and stops at $0.75, so the last attempt can cross that threshold. It also stops on unknown cost, API error, timeout or unexpected masking on first presentation. Preserve partial reports. Use complete usable triplets and count limits and incomplete answers as unsolved with costs retained.

The primary target is at least 15% lower total estimated cost than full history with at most five percentage points of solve-rate loss. Compare with the batch rule to isolate the added value of retaining files. Check repeat requests including blocked ones, multi-file solves, each lost solve, limits, cost per solve, input, cache reads and writes, output, time, order and repetition. Use 10,000 bootstrap draws resampling whole questions within groups and keeping all repetitions together. Treat wide intervals as inconclusive. If quality returns without savings, investigate cache reuse next. Confirm promising findings on fresh questions and another repository.

## Reproduction

Run from the project root in PowerShell. These checks are offline.

```powershell
python -B -m unittest
python -B -m analysis.experiment_03 --replay-v2 experiments/live-lerobot-study-20261225T204514615262Z
python -B -m benchmarks --suite lerobot-study --repo "$HOME\lerobot" --strategy retention --repeats 3 --frozen
```

Only the following command starts paid collection. Run it once without competing replays.

```powershell
python -B -m benchmarks --suite lerobot-study --repo "$HOME\lerobot" --strategy retention --repeats 3 --frozen --live
```

The completed run below contains the original report, SQLite database and derived analysis.json. The audit reads these local records offline.

```powershell
python -B -m analysis.experiment_03 experiments/live-lerobot-study-20261225T222733061222Z
```
