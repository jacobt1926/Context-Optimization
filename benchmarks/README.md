# Does changing tool output save money without losing correct answers?

## R9a-H held-out validation

**Ready for the first live run.** The [study plan](../analysis/experiment_09ah.md)
uses 60 new questions about Click, Jinja2 and urllib3. The original baseline and
R9a agent code are unchanged. Keep these results separate from R9a-V below.

Run the offline replay from the repository root with the same Python environment.

```powershell
python -B -m analysis.r9av --held-out
```

To start the **paid** held-out run or resume it after a connection error or timeout,
use the following command.

```powershell
python -B -m analysis.r9av --held-out --live
```

The live run sends prompts and selected public package source to the API. It
checks the $0.75 estimated spend threshold after each attempt and may overshoot.
It writes to `experiments/live-r9ah` and appends `-continued` on recovery.
The final audit runs automatically. To repeat only the audit, pass the completed
directory to `python -B -m analysis.experiment_08`.

## R9a-V paired baseline validation

**Completed December 28, 2026.** The [paired results](../analysis/experiment_09av.md)
show 69.01% lower estimated cost and 115 versus 116 correct answers per 120
attempts. Both arms used the same 60 development questions twice. R9a is
frozen for the held-out study above. The original R9a-V reports still use
`phase_a_r9av.json`. New development replays use `phase_a_r9av_v2.json` to
identify the updated validation code.

The [per-attempt CSV](../analysis/r9av_metrics.csv) omits prompts, answers,
paths and raw tool outputs. Sum total_cost by strategy, then subtract the
ratio of optimized to baseline cost from one. Count a blank success field
as unsolved. Costs are in USD and elapsed times in seconds.

Run this from the repository root for an offline check.

```powershell
python -B -m analysis.r9av
```

Start or resume the paid study with the same command each time.

```powershell
python -B -m analysis.r9av --live
```

The paid command sends prompts and selected public source to the API. The completed study
cost an estimated $0.45. The runner checks the $0.75 estimated threshold **after**
each attempt, so the final attempt can exceed it. Missing provider usage can
also affect actual billing. Use the same local Python environment as R9a.

The first live directory is `experiments/live-r9av`. A connection error or
timeout leaves a checkpoint. The next invocation validates the latest
checkpoint, keeps the complete pairs, repeats both sides of the interrupted
pair and appends `-continued` to the new directory. Recorded costs of
interrupted attempts count toward the same threshold. The command refuses
to duplicate an active or completed study. It writes `runs.db`, `report.json`
and, after successful verification, `analysis.json`. To repeat just the audit,
run `python -B -m analysis.experiment_08 $runDirectory` using the final directory.

### Design and interpretation

The control uses full history, plain file reads, raw searches and the original
tool schemas. R9a keeps full history, compact search, automatic excerpts,
outlines and direct ranges. The original R9a code fingerprint is unchanged.
`phase_a_r9av.json` also pins the validation and reporting code.

Use the same 60 questions, three pinned repositories, grading rules, model,
12-turn limit and 12-call limit. The two attempts for a question are adjacent
with independent histories. Each repository starts with each strategy ten
times on pass one. Pass two reverses each pair. Live prompts receive no anchors.

Report the reduction in summed estimated cost over 120 pairs and the change in
solves per attempt. Include failures and limit stops. Inspect cost per solve,
tokens, elapsed time, ordinary-rate cost, order, repeated reads, changed solves
and sensitivity to the largest pair's question. Resample questions within
repository and task type, keeping both passes together. Evaluate the 15%
savings target and whether the 95% interval allows more than five percentage
points of solve-rate loss. These are familiar development questions. Reserve
generalization claims for a fresh dataset.

### Offline verification on December 28

All 240 scripted attempts passed the audit. Per-turn request sizes matched
all 120 earlier R7 baseline traces and all 120 R9a traces. The first scenario
uses known evidence to choose 41-line windows. The second omits direct ranges
and asks for the whole file after any outline.

| Scenario | Baseline request bytes | R9a request bytes | Reduction |
|---|---:|---:|---:|
| Guided windows | 16,581,369 | 5,503,381 | 66.81% |
| Full recovery after outlines | 16,581,369 | 15,257,632 | 7.98% |

Keep the scenarios separate. Neither measures live cost or correctness.

## R9a direct line reads

R9a pairs R8 with optional 1-based inclusive `start_line` and `end_line` on
any file read. Both bounds must be integers. Omit `symbol` for a range.
The reader caps the end at EOF and rejects a start beyond EOF. A full
read is still available with `symbol=""`. Search and grading are unchanged.
See [the R9a replay](../analysis/experiment_09a.md) for assumptions and results.

From the project root, use the same sources as R8. These commands are offline.

```powershell
python -B -m unittest discover -s tests
python -B -m analysis.replay_r9a experiments/live-r8-20261227T214411721786Z
python -B -m benchmarks --suite r9a --frozen
python -B -m analysis.experiment_08 $runDirectory
```

Set `$runDirectory` to the directory printed by the benchmark. The shared
R8/R9a audit checks the corresponding frozen protocol, SQLite and report.
The first offline pass uses known anchors for 41-line windows in R9a.
R8 follows its original guided section replay. The second pass uses no
direct ranges and requests full recovery after outlines in both arms.
Keep these scenarios separate. Live prompts never receive evidence anchors.

The paid command `python -B -m benchmarks --suite r9a --frozen --live` starts
a new 240-attempt comparison. It sends prompts and selected public source
to the API. The runner checks the estimated $0.75 threshold after each
attempt, so the last attempt can exceed it. Inspect any existing run before
starting another. Audit a complete live run with the same audit command.

### Resume a dropped R9a connection

For the December 27 interruption on attempt 186, run the following from the project root.

```powershell
python -B -m analysis.resume_r9a --live
```

Omit `--live` for an offline check. The default source is
`experiments/live-r9a-20261227T232523619235Z`. An optional positional
directory selects a different stopped R9a run. The command follows existing
`-continued` directories and refuses to restart a completed or active run.
After another connection error, use the same command again.

The original files stay intact. Each continuation copies the verified pairs
into a fresh directory, repeats both arms of the broken pair, and audits
the combined results on completion. In this run that preserves 92 pairs
and schedules attempts 185 through 240. Known costs of discarded attempts
still count toward the original post-attempt threshold. The provider may
have processed an unanswered request, so actual billing can differ.
A pause may affect cache hits. The combined report records each restart.

## R8 large Python file outlines

For the original R8 frozen runner use commit `6c9bd96` on
`experiment/r8-outlines`. The current runner has a new fingerprint.


R8 pairs R6b with the same policy plus an outline fallback on the 60 R7
questions. See [experiment 8](../analysis/experiment_08.md) for the decision
rules, audited results, R9 plan and replay assumptions. Use the same three source locations as R7.

The December 27 live study is complete. To audit it again locally without
starting another paid run, use `python -B -m analysis.experiment_08 experiments/live-r8-20261227T214411721786Z`.

```powershell
python -B -m unittest discover -s tests
python -B -m benchmarks --suite r8 --frozen
python -B -m analysis.experiment_08 $runDirectory
```

For the audit, set `$runDirectory` to the directory printed by the runner.
The default replay compares two separate scenarios. Read `by_scenario` for
scripted request sizes. Neither scenario predicts accuracy or dollar savings.

Only the explicit command `python -B -m benchmarks --suite r8 --frozen --live`
starts a paid R8 comparison. It runs 240 attempts, sends prompts and selected
public source to the provider, and checks a $0.75 estimated threshold after
each attempt. The final attempt can take the total over that amount. Restarting
the command creates another study. Preserve any partial result before deciding
how to proceed. Audit completed live runs with the same audit command above.

## R7 cross-repository validation

The R8 runner has a new fingerprint. For a fresh frozen R7 replay use the
original R7 revision `07a8b5e` on `experiment/r7-cross-repo`. The existing R7 results
can still be audited from the R8 checkout.

Run the complete offline check from the project root with Python, Git,
python-dotenv and openai 3.74.1. The local workspace already has the three
source snapshots available.

```powershell
python -B -m unittest discover -s tests
python -B -m benchmarks --suite r7 --frozen
```

For a fresh checkout, supply the following inputs. Paths for FastAPI and
pandas point at the package directory containing `__init__.py`. The runner
copies only Python files, checks counts and content digests, and checks all
evidence anchors before creating an API client.

| Input | Source | Python files | Default location |
|---|---|---:|---|
| `--repo` | LeRobot Git checkout containing 53feaef37b67e8f4c23b6953e880ff535e39d6fe | 922 | `$HOME/lerobot` |
| `--fastapi` | fastapi/ from fastapi/fastapi 0.115.12 at 628c34e0cae200564d191c95d7edea78c88c4b5e | 44 | `experiments/r7-sources/fastapi`, then installed package |
| `--pandas` | pandas 3.1.1 installed package at 3dcc6fbbbebc5e85dd3e83fe49b382ca7735cae1 | 1,440 | Current Python environment |

If a digest differs, check the release, file list and generated Python version
module. The pandas snapshot includes its packaged tests. FastAPI excludes the
external tests and docs. LeRobot uses src/lerobot and tests. Compare strategies
within the same snapshot. Raw file counts across packages are poor proxies for
difficulty.

The paid command is `python -B -m benchmarks --suite r7 --frozen --live`.
It sends selected public source and prompts to the provider. The runner
checks the frozen settings automatically for live R7 and uses the existing
0.75 USD estimate as a single stop threshold across all repositories. It checks
after each attempt, so the last attempt can take the total above that amount.
Stopping early produces a partial report. Starting a new command schedules
all attempts again. Do not run it to continue the December 26 checkpoint.

### Verify the completed December 26 study

All 360 attempts are complete. The following command audits the existing
local results and regenerates `analysis.json` without any API calls.

```powershell
python -B -m analysis.experiment_07 experiments/live-r7-20261226T201505373578Z-continued
```

The original 332 attempts remain in the sibling directory without the
`-continued` suffix. The one-time continuation used `analysis.resume_r7`
with a separate $0.15 stop threshold. It preserved the original order,
checked the checkpoint and copied its database before running entries
333–360. It refuses to overwrite the completed run. The audit reports
sensitivity to the pause alongside the full results.

See [the R7 results](../analysis/experiment_07.md) for comparisons, interpretation
and validation criteria. Raw data and copied package sources stay under the
ignored experiments directory.

## Earlier experiments

[Experiment 5](../analysis/experiment_05.md) compares R4 with structural file reads. R5 saved 7.15% overall and solved 44/48 attempts against 46/48 for R4. The results vary by evidence group. This branch has a new runner fingerprint. Use commit 0aa24aa to reproduce the frozen R4 study below.

[Experiment 4](../analysis/experiment_04.md) compares full history with a reversible search result format. Both strategies keep all history. 

**Phase A - repository comprehension.** [Experiment 1](../analysis/experiment_01.md) and [Experiment 2](../analysis/experiment_02.md) found that masking older outputs hurt multi-file performance. In [Experiment 3](../analysis/experiment_03.md), retaining successful reads matched full history at 64/72 solves and eliminated repeat file requests. It used 14.9% fewer input tokens but cost 22.6% more. In Experiment 4, compact search solved 90/96 versus 88/96 for full history and cost 11.45% less. Three questions accounted for nearly all net savings. The 95% interval for savings includes zero, and the 15% cost target remains open. Full history remains the control for fresh-task validation. The next phases are bug diagnosis and then patch generation with hidden tests.

The current agent can inspect code, search and list files. This study measures answers to repository questions. Claims about fixing bugs require a later agent with edits, isolated test execution and hidden regression tests.

## Two different experiments

| Mode | What stays fixed | What we learn |
|---|---|---|
| Offline replay | Exact file reads in the same order, identical tool schemas and prompt | How often masking applies and how many serialized bytes the runner resends |
| Live paired comparison | Same available files, task, grading key, model, tool schemas and limits | Whether a model changes its behavior, recovers lost context, spends less or makes more mistakes |

A model that reopens a file after its contents disappear has paid for an extra turn. Forcing both live agents to read the same files in sequence would erase that effect. A repeated read is a signal to inspect, not proof of causation.

## Reproduce the offline check

Run from the repository root in PowerShell with Git and the existing Python environment (openai and python-dotenv). No credentials or LeRobot dependencies are needed for replay.

```powershell
python -B -m unittest
python -B -m benchmarks
python -B -m benchmarks --suite lerobot --repo "$HOME\lerobot"
python -B -m benchmarks --suite lerobot-study --repo "$HOME\lerobot" --repeats 2
```

The first suite uses nine Python files at agent commit `85b1188809fbf61708a6096462eca4e0eb8f6f28`. It includes a two-read control. The second extracts 922 regular Python files under `src/lerobot` and `tests` from [LeRobot at 53feaef](https://github.com/huggingface/lerobot/tree/53feaef37b67e8f4c23b6953e880ff535e39d6fe). Both require the respective Git objects locally. The tools see only a temporary source snapshot. The benchmark never imports or executes the target code. Working-tree edits, credentials, Git metadata, benchmark scripts and answer keys stay outside that snapshot.

The paired scripts read one file per turn. The R4 replay first runs one scripted search per question. Both three-strategy replays group up to four reads per turn. All end with a final request. Replay sums compact UTF-8 JSON for the input and tool definitions on every request. It has no model reasoning, independent search, real answers or billed usage. Scoring and price remain null. File order and size matter.

## Reading the Experiment 1 offline results

The three LeRobot pilot questions in `cases.py` are separate from 24 study questions in `study.py`. Each study entry contains an answer key and an ordered set of source paths with evidence snippets. The runner checks the snippets against the pinned revision. This catches stale references but cannot establish that an answer is unambiguous. The groups reflect the reference paths. A live model can search several files at once or revisit one many times.

| Reference reads | Tasks | Full-history bytes | Masked bytes | Reduction |
|---|---:|---:|---:|---:|
| One | 8 | 110,293 | 110,293 | 0.0% |
| Two | 8 | 316,263 | 316,263 | 0.0% |
| Three to five | 8 | 1,106,189 | 819,683 | 25.9% |
| All, one pass | 24 | 1,532,745 | 1,246,239 | 18.7% |

The median paired reduction was zero. Keeping two observations leaves every short scripted trace intact. Streaming alone contributed 142,204 of the 286,506 saved bytes (49.6%). Excluding that case as a sensitivity check leaves a 12.5% reduction. Keep it in the primary result. Repeating an identical script checks reproducibility and adds no independent evidence. Report the aggregate, median and strata together in live analysis.

## Validated full-history pilot

The December 25, 2026 pilot used the same three prompts and source revision in both runs. The earlier run used six turns. The repeat used twelve, keeping the cap of twelve tool executions and leaving the search implementation unchanged. Both runs disabled SDK retries. Exclude these cases from the study.

| Run in experiments/ | Correct | Requests | Input | Output | Estimated USD | Wall seconds |
|---|---:|---:|---:|---:|---:|---:|
| live-lerobot-20261225T144619345825Z | 2/3 | 16 | 178,402 | 794 | 0.013247435 | 68.97 |
| live-lerobot-20261225T145321872451Z | 3/3 | 16 | 133,210 | 1,119 | 0.008505565 | 48.05 |

In the repeat, checkpoint took five turns, camera six and ACT five. Both runs kept full history, and the model chose different tool sequences. No repeat task required the extra turns. These results do not establish a causal improvement from the limit change or any masking benefit.

All 25 repeat tool calls were timed and sized. Nine searches took 20.98 of the 21.02 tool seconds, including 15.20 seconds for the first search. A separate local replay ran around the start of this pilot, so machine load and filesystem cache effects may have affected the timing. Run the paired study without competing replays. The largest observation was the ACT search at 75,731 bytes.

### Measurement definitions

Each SQLite `tool_calls` row stores `execution_seconds` around the dispatcher and `observation_bytes` for the exact UTF-8 output string before masking. Execution includes argument parsing and filesystem work. It excludes result serialization and SQLite writes. Sizes count each emitted observation once, even if reused in later requests. They do not measure billed tokens. Blocked calls have an error message size and no execution time. Requests with no output have neither measurement. Older rows retain nulls. The JSON report includes individual calls, coverage and per-tool totals by task and strategy.

| Case | Question being tested | Where to audit the key in the pinned source |
|---|---|---|
| Camera | How does a rotation setting turn into a frame operation? | cameras/configs.py, cameras/utils.py, cameras/opencv/camera_opencv.py |
| Checkpoint | Which two files store a non-sharded optimizer and how are their paths formed? | common/train_utils.py, optim/optimizers.py, utils/constants.py |
| ACT | Which optimizer settings survive policy defaults, configuration and construction? | configs/train.py, policies/act/configuration_act.py, optim/factory.py, optim/optimizers.py |

The live model gets the question and required JSON keys only. Grade the whole object by key, type and value. Ignore whitespace and key order. Empty, malformed, partial and extra-field answers fail. Keep raw answers for auditing. Check for correct answers with no tool use, ambiguous questions and formatting-only errors before freezing new cases. A public repo can be familiar to a model.

## Frozen Phase A settings

`phase_a_v4.json` pins the Experiment 4 code fingerprint, model alias, SDK version, prices, repository revision, task IDs, ordering seed, limits, strategies and repetitions. Use `--frozen` to reject drift before any model request. Other configurations are exploratory and report a null protocol. The model alias cannot guarantee an identical provider backend. Check the returned model names. For the frozen v1, v2 and v3 runners use commits `c6c5c59`, `bfb8662` and `78df2e0`, respectively. The historical analyses remain available.

This command verifies the frozen configuration offline. Adding `--live` incurs API charges.

```powershell
python -B -m benchmarks --suite lerobot-study --repo "$HOME\lerobot" --strategy compaction --repeats 4 --frozen
```

## Experiment 1 paired study design

1. **Preserve the design.** Use the 24 pinned questions grouped by reference evidence. Keep tuning tasks separate. Check generalization on another repository because several questions share source modules.
2. **Specify the comparison.** Full history is the control. The candidate keeps the latest two individual tool outputs and replaces older output bodies with a fixed placeholder. Preserve call IDs, requests and the original trajectory. Keep the model, tools, 12-turn and 12-tool limits, pricing assumptions and machine fixed.
3. **Pair within tasks.** Use a fresh history per attempt. Shuffle tasks with a recorded seed, alternate which strategy goes first, and reverse order on the second repetition. Two repetitions of 24 tasks under two strategies mean 96 attempts and at most 1,152 API requests. This is an exploratory sample. Set the budget using pilot usage before expanding. A seed controls ordering only.
4. **Check caching.** Fresh history does not clear provider caches. Keep cache settings identical, log reads and writes, and compare results split by first versus second position. Watch for model revisions, price changes and order effects. Treat cost conclusions as provisional if one arm benefits disproportionately from warm prefixes.
5. **Score every attempt.** Completed answers get 1 or 0. Limits and incomplete responses count as unsolved in solved-per-attempt and keep their incurred costs. Separately report accuracy among graded answers. Stop on timeouts or API failures, retain the partial report, label infrastructure failures and exclude the affected pair from matched analysis. Rerun both sides of an affected pair together and keep the originals.
6. **Compare results.** Report matched counts for both correct, control only, candidate only and neither. Compute cost reduction as 1 minus total masked cost divided by total full-history cost on the same pairs. Include failed attempts and report cost per solve. Report input, cached, written and output tokens, peak input, timing, requests affected by masking, tool errors and repeated successful reads. Report all pairs first, even those with zero masking.
7. **Set a decision rule before the held-out run.** Proposed targets are at least 15% lower total cost and no more than a 5 percentage point loss in solve rate. Review each lost solve. Resample whole tasks with their paired repetitions for 95% uncertainty intervals. If intervals cannot rule out an unacceptable quality loss, collect more independent tasks or report the result as inconclusive. The runner provides paired descriptive results. Interval estimation belongs after live data collection.

## Running and auditing

Default execution is offline. The explicit `--live` flag enables paid requests, reads the local API key and sends prompts and selected source excerpts to the provider. Its default strategy is baseline. The optional `--strategy paired --repeats 2` runs both arms and reverses their order. Use `--suite lerobot` for the three pilot cases. Reserve `--suite lerobot-study` for the separate 24-case comparison. Each live invocation can incur charges.

Every invocation creates an ignored directory under `experiments/` containing `runs.db` and a per-attempt checkpoint of `report.json`. Reports include the source revision, code fingerprint, SDK version, order, rates, task IDs, statuses and summaries. Preserve the corresponding code version with each study. Timings are seconds. The interactive CLI uses separate local storage and retains chat history. Keep logs private because prompts, answers, paths and query strings may contain sensitive text.

Cost is a rate-based estimate using the project's [standard short-context Luna pricing assumptions](https://developers.openai.com/api/docs/pricing) and [cache accounting](https://developers.openai.com/api/docs/guides/prompt-caching). Confirm model, service tier, 30-minute write rate and rates before running. Unsupported request lengths and missing usage leave costs unknown. The report counts priced turns and withholds aggregate savings with incomplete cost coverage. Never infer dollars from replay bytes.
