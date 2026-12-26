# Experiment 4 — Lossless search compaction

Does a reversible search format lower estimated API cost while preserving solve rate? Both arms keep the complete history. The only input change is the representation of successful search results. There is no cutoff, masking, extra model, or relevance filter.

## Live results · December 26, 2026

**Lossless search compaction cost 11.45% less and solved 90 of 96 attempts, versus 88 for full history.** The observed cost reduction fell short of the 15% target. The evidence is promising enough to test on fresh questions.

The frozen v4 run at `dcc40fe` completed all 96 pairs on 24 LeRobot questions. All 910 model requests had usage-based cost estimates. The combined estimate was $0.304992. Costs include failed attempts. There were no API errors, timeouts, masked observations or repeated successful file reads.

| Measure | Full history | Compact search |
|---|---:|---:|
| Solved per attempt | 88/96 (91.67%) | 90/96 (93.75%) |
| Correct among submitted answers | 88/90 | 90/90 |
| Tool limit / turn limit | 4 / 2 | 6 / 0 |
| Estimated cost | $0.161756 | $0.143235 |
| Estimated cost per solve | $0.001838 | $0.001592 |
| Input tokens | 2,491,566 | 2,075,744 |
| Cached input | 1,396,666 (56.06%) | 1,100,306 (53.01%) |
| Cache writes | 1,032,793 | 901,725 |
| Output tokens | 24,960 | 24,291 |
| Model requests / tool executions | 463 / 581 | 447 / 568 |
| Searches / reads / listings executed | 214 / 229 / 138 | 218 / 221 / 129 |
| Summed task time | 992.5 s | 941.5 s |

### What changed

The formatter reduced 201 of 217 search results shown to the model. All 96 candidate attempts included a change. Those same results took 1,629,570 bytes in JSON and 1,244,028 bytes after formatting, a 23.66% reduction. The live agent chose its own tools, so the 16.69% drop in total input tokens also reflects differences in the number, size and timing of observations.

The cached share of input fell by 3.05 percentage points. The largest saving came from writing 131,068 fewer tokens to cache. At the frozen rates, writes saved $0.016384, cached reads saved $0.002964 and output saved $0.000335. Ordinary input cost $0.001161 more. The net saving was $0.018521 before rounding. This breakdown describes billing categories. It cannot isolate how formatting influenced individual model decisions or cache hits.

### How broadly did the savings hold?

| Reference files | Full history solves | Compact solves | Input reduction | Cost reduction |
|---|---:|---:|---:|---:|
| One | 32/32 | 32/32 | 12.2% | 6.0% |
| Two | 30/32 | 32/32 | −8.7% | 2.8% |
| Three to five | 26/32 | 26/32 | 35.3% | 19.0% |

Compact search cost less in 62 of 96 pairs. The median paired saving was 4.71%. By repetition, savings were 11.4%, 21.0%, 17.1% and −9.3%. Savings were 13.4% with full history first and 9.4% with compact search first.

Both strategies solved 85 pairs, compact search alone solved five, full history alone solved three and neither solved three. In the 85 pairs both solved, the cost reduction was 8.02%. This is a secondary comparison because it selects on the outcome.

- **Where solves changed.** Compact search gained depth twice, schedule, calibration and postprocess. It lost streaming once and leader twice. All three losses hit the 12-tool limit. On depth, both incorrect baseline answers gave 65,535 instead of 4,095. The strategies tied at 86/92 outside depth.
- **Sensitivity.** Streaming, leader and compile together accounted for 99.5% of net savings after offsets elsewhere. Removing those three questions after seeing the results leaves 0.08% savings. All questions remain in the primary estimate. Leader and streaming were also the only questions with lost solves.
- **Uncertainty.** The 95% bootstrap interval for cost reduction was −0.73% to +22.39%. The solve-rate change was +2.08 percentage points with an interval of −5.21 to +9.38. The analysis resampled whole questions within evidence groups 10,000 times, keeping all four repetitions together. Both intervals include zero. A quality loss beyond the five-point margin remains possible.

### Next decision

Keep full history as the control. Validate the frozen R4 formatter on previously unused questions, then a second repository. Before R5, inspect the tool limits on leader and streaming and the cost increase on features. File reads supplied 66% of the baseline's original tool-output bytes. That makes them worth investigating, though byte share alone cannot predict savings. Prototype retrieval of complete Python definitions using an abstract syntax tree (AST) with a full-file fallback. Check evidence coverage and extra retrievals offline before committing to a live design.

## Run from the repository root in PowerShell

Use the same environment as Experiment 3, including openai 3.74.1, python-dotenv, Git and the pinned LeRobot checkout. The following checks run offline.

```powershell
python -B -m unittest
python -B -m benchmarks --suite lerobot-study --repo "$HOME\lerobot" --strategy compaction --repeats 4 --frozen
```

The study above is complete. This command starts a new paid run. Run it once with no competing replays. It checks the code, protocol, SDK and source snapshot before collection.

```powershell
python -B -m benchmarks --suite lerobot-study --repo "$HOME\lerobot" --strategy compaction --repeats 4 --frozen --live
```

The runner prints its timestamped folder under experiments, checkpoints report.json after each attempt and stores measurements in runs.db. A completed frozen live run automatically audits both files, prints the comparison and saves analysis.json. To reanalyze the completed run offline from the repository root, use `python -B -m analysis.experiment_04 experiments/live-lerobot-study-20261226T062632814559Z`. Keep raw reports and databases private. An interrupted run is partial. Repeating the live command starts a new paid collection.

## Intervention

The baseline serializes the search dictionary with Python's default json.dumps. The candidate prints each JSON-quoted path once followed by lines in the form `number:original text`. The decoder splits only the first colon, preserving indentation, trailing spaces, Unicode, duplicate matches and ordering. Each nonempty compact result must decode to exactly the baseline JSON before it is appended. Empty results, errors, listings and file reads stay unchanged. No earlier message is rewritten.

SQLite retains original UTF-8 observation_bytes and pre-insertion formatted_bytes. The analysis counts successful searches with a subsequent request once. Raw and formatted sizes within the candidate refer to the same searches. Total input tokens and cost come from live usage across all turns, including later presentations. File rereads, tool errors, limits, cache reads and writes, output and elapsed time remain visible in the report.

## Design and decision rule

The frozen v4 protocol uses the same 24 development questions, grader, model, prices, 12-turn and 12-tool limits as R3. Four repetitions give 96 adjacent pairs and at most 2,304 model requests. Seed 42 shuffles cases. Within each file group four questions start with each arm per pass. Order reverses each pass. Every attempt has fresh history. Provider caches may persist across attempts.

Compare all complete priced pairs, including questions with no searches. Count limits and incomplete responses as unsolved with costs retained. Stop after an attempt on API failure, timeout, missing cost, unexpected served model, masking or estimated spend of $0.75. The last attempt can cross that threshold. Inspect partial data separately.

The target is at least 15% lower aggregate estimated cost with at most five percentage points of solve-rate loss. Review changed solves, costs per solve, cache behavior, order, group and repetition. Report 95% intervals using 10,000 bootstrap draws resampling whole questions within file groups. Repetitions stay together. Treat wide intervals as inconclusive. Confirm promising results on fresh questions.

## Offline scope

The initial pilot used 50 distinct identifier searches over the 35 evidence files. All 670 matches round-tripped. Search bodies fell from 70,249 to 54,008 bytes. A separate one-pass replay on those files ran one scripted search per question followed by the reference reads. Cumulative serialized requests fell from 1,720,908 to 1,683,200 bytes (2.2%). The frozen local replay searches all 922 pinned Python files, so its totals will differ. Live queries are chosen by the agent. Offline bytes establish neither API savings nor answer quality.
