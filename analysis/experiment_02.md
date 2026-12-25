# Experiment 2 — Does seeing every new result once prevent rereads?

**Keep full history as the control.** Showing every new result once halved successful file rereads relative to the old rule. The new strategy still cost 24.8% more than full history and solved 18 fewer attempts. It missed both targets.

## Live results · December 25, 2026

All 216 attempts passed the frozen protocol audit. Each of 24 LeRobot questions ran three times per strategy, giving 72 matched comparisons. The audit checked the schedule, answers, first-presentation counts, SQLite records and prices. All 1,128 model responses had recorded costs. No API failures or timeouts occurred. Combined estimated spend was $0.40285.

| Measure | Full history | Last two | Last two plus newest batch |
|---|---:|---:|---:|
| Solved | 67/72 (93.1%) | 46/72 (63.9%) | 49/72 (68.1%) |
| Correct among submitted answers | 67/68 | 46/46 | 49/51 |
| Tool limit / turn limit | 4 / 0 | 23 / 3 | 19 / 2 |
| Estimated total USD | 0.118715 | 0.135985 | 0.148148 |
| Estimated USD per solve | 0.001772 | 0.002956 | 0.003023 |
| Input tokens | 1,722,988 | 1,056,344 | 1,195,356 |
| Cached reads | 910,245 (52.8%) | 39,962 (3.8%) | 79,187 (6.6%) |
| Cache writes | 760,247 | 940,434 | 1,042,161 |
| Output tokens | 18,665 | 20,873 | 19,371 |
| New results hidden on arrival | 0/431 | 65/495 | 0/477 |
| Successful file rereads | 0 | 48 | 24 |
| Model requests / tool executions | 346 / 433 | 396 / 513 | 386 / 498 |
| Summed task time | 680.4 s | 751.6 s | 743.7 s |

| Reference files | Full history solved | Last two solved | New rule solved | New rule cost minus full history |
|---|---:|---:|---:|---:|
| One | 24/24 | 24/24 | 24/24 | +$0.00357 |
| Two | 23/24 | 21/24 | 20/24 | +$0.02490 |
| Three to five | 20/24 | 1/24 | 5/24 | +$0.00097 |

### Two different problems

**Quality.** The three-to-five-file questions account for 15 of the 18 net lost solves. All 19 failures in that group under the new rule hit a limit. On the two-file questions, both losses on `features` hit limits. The two incorrect `depth` answers used 65,535 instead of 4,095, the same error full history made on a different repetition.

**Cost.** Two-file questions accounted for 84.6% of the net cost increase. Overall the new rule used 30.6% fewer input tokens. At the frozen rates that saved $0.05276 at ordinary input prices. Lost cache discounts added $0.07480, write premiums added $0.00705 and extra output added $0.00035. The net increase was $0.02943. These are estimates from recorded usage. The data cannot isolate why cache reuse changed.

### What the paired results support

| New rule compared with | Both solved | New only | Other only | Neither | Solve-rate change (95% interval) | Cost change (95% interval) |
|---|---:|---:|---:|---:|---:|---:|
| Full history | 48 | 1 | 19 | 4 | −25.0 pp (−33.3 to −15.3) | +24.8% (+8.2% to +40.2%) |
| Last two | 44 | 5 | 2 | 21 | +4.2 pp (−4.2 to +12.5) | +8.9% (−3.6% to +21.9%) |

The small solve gain over the old rule remains uncertain. The new rule solved fewer attempts and cost more than full history in each repetition and each position. Intervals resample whole questions within groups. There are only 24 distinct development questions, with shared code and a strict grader. The intervals describe this sample. Percentage points are abbreviated pp. Positive cost changes here mean higher cost, the reverse of the JSON reduction fields.

### Follow-up on repeat requests

The original reread metric counts successful reads. An additional audit counted requests for paths successfully read on earlier turns, including requests blocked by the tool budget. The old rule had 62 such requests (48 executed, 14 blocked). The new rule had 39 (24 executed, 15 blocked). Full history had none. For every repeat request, the previous file contents were already masked. This sequence alone cannot establish why the model requested the file again.

Under the new rule, 17 of 21 attempts that hit limits requested a previously read file. For example, on `leader` repetition 1, the agent read `config_so_leader.py` in a batch of three files on turn 9. After a search on turn 10 the file dropped out of view. On turn 11 the agent requested it and two earlier files again. The tool budget blocked all three, so this attempt logged zero successful rereads.

**Next hypothesis.** Test retaining successful file reads throughout the attempt while applying the existing batch rule to other outputs. Measure whether this restores multi-file solves and how it affects token volume and cache reuse. Keep full history as the reference and treat this as a new experiment.

## What changed

Experiment 1 hid 44 new tool outputs before the model had a chance to use them. Experiment 2 changed only which outputs the model could see.

| Strategy | After A, B, C, D arrive together | After E arrives alone |
|---|---|---|
| Full history (`baseline`) | A B C D | A B C D E |
| Last two (`mask-2`) | C D | D E |
| Last two plus newest batch (`mask-2-batch`) | A B C D | D E |

The agent passes the exact previous batch size to the context builder. Older outputs keep their call IDs and receive the same placeholder as in Experiment 1. The runner compares new output bodies in the outgoing request against the original batch and records the IDs of any changed results. A terminal batch with no following response is excluded from this count.

## Offline evidence

Reconstructing the 48 masked trajectories from Experiment 1 with stand-in result bodies produced the following counts. Calls and order are fixed here, so these numbers cannot predict the model's next action.

| Policy on identical traces | Hidden on first presentation | Attempts affected | Requests masking any output |
|---|---:|---:|---:|
| Full history | 0/344 | 0/48 | 0 |
| Last two | 44/344 | 21/48 | 174 |
| Last two plus newest batch | 0/344 | 0/48 | 172 |

Separately, the v2 scripted replay ran 24 questions with up to four reference reads per batch. Each of three passes produced the same per-strategy totals below. These measure serialized request size only. Only the five-file streaming case has a second batch, so that one case accounts for all of the new policy's byte savings.

| Policy | Hidden on first presentation per pass | Request bytes per pass |
|---|---:|---:|
| Full history | 0/54 | 891,997 |
| Last two | 13/54 | 645,024 |
| Last two plus newest batch | 0/54 | 803,480 |

## Live design

Use [phase_a_v2.json](../benchmarks/phase_a_v2.json) with the runner fingerprint recorded there. The base commit is `974e0df`. The three strategies share the same 24 development questions, pinned LeRobot source, prompts, grading keys, tools, Luna alias, pricing assumptions and 12-request and 12-tool limits. Each attempt starts fresh. The model chooses its own tools. Provider caches may persist.

Three repetitions give 72 matched triplets, 216 attempts and at most 2,592 model requests. Each strategy occupies each position once per question. Each of the six possible orders occurs four times per repetition. Seed 42 controls scheduling. Avoid concurrent replays during timing measurements.

At Experiment 1's mean cost per attempt, the estimate is $0.42. The runner checks total estimated spend after each attempt and stops at $0.75. The final attempt can exceed the threshold. Unknown cost, a timeout, an API failure or unexpected first-presentation masking by the new policy or baseline also stops collection. Keep partial reports. Use only complete usable triplets for matched analysis. Limits and incomplete responses count as unsolved and retain their costs.

Primary comparison against full history targets at least 15% lower total estimated cost with at most five percentage points of solve-rate loss. Compare the new policy with mask-2 for rereads, limits and solves. Check token usage, cache reads and writes, cost per solve, timing, group, repetition and position. Inspect every lost solve by task ID. Report 95% intervals from 10,000 bootstrap draws resampling whole questions within groups with all repeats together. Treat broad intervals as inconclusive. Confirm promising results on fresh questions.

## Reproduce from the project root

Offline checks

```powershell
python -B -m unittest
python -B -m analysis.experiment_02 --replay-v1 experiments/live-lerobot-study-20261225T150444382980Z
python -B -m benchmarks --suite lerobot-study --repo "$HOME\lerobot" --strategy three-way --repeats 3 --frozen
```

Paid run

```powershell
python -B -m benchmarks --suite lerobot-study --repo "$HOME\lerobot" --strategy three-way --repeats 3 --frozen --live
```

Audit the completed run offline. The ignored run directory contains the original report, SQLite database and derived analysis.json.

```powershell
python -B -m analysis.experiment_02 experiments/live-lerobot-study-20261225T204514615262Z
```
