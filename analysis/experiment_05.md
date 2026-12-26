# R5 structural reads

### Live comparison on December 26, 2026

**R5 saved 29.0% on single-file questions and solved all 16 attempts. On questions requiring three or more evidence files, it cost 3.75% more and solved two fewer attempts.** The two-file group also saved money without losing solves. This pattern makes the scope of the evidence a useful hypothesis for the next experiment.

| Evidence required | R4 solved | R5 solved | Change in estimated cost |
|---|---:|---:|---:|
| One file | 16/16 | 16/16 | −29.00% |
| Two files | 16/16 | 16/16 | −13.21% |
| Three or more files | 14/16 | 12/16 | +3.75% |
| All questions | 46/48 | 44/48 | −7.15% |

Each group contained eight distinct questions, each repeated twice. Groups describe the files used to establish the answer. An agent could read more or fewer files. The same 24 LeRobot questions helped develop the selector, so these subgroup results need independent validation.

### What changed

The control used R4 compact search. R5 added optional symbol selection and static extraction of Python classes or functions with same-file dependencies. Both arms kept full history, used GPT-6 Luna and had 12 turns and 12 tool calls per attempt. The runner alternated order across repetitions. All 48 pairs were included. The report matched the database, the planned schedule and the runner fingerprint. All 90 completed answers passed regrading.

| Measure | R4 | R5 |
|---|---:|---:|
| Estimated API cost | $0.067030 | $0.062235 |
| Cost per solve, including failed attempts | $0.001457 | $0.001414 |
| Input tokens | 993,862 | 923,160 |
| Output tokens | 12,977 | 12,212 |
| Tool executions | 298 | 273 |
| Executed file reads | 114 | 110 |
| Rereads | 0 | 1 |
| Tool or turn limits reached | 2 | 4 |

R5 cost less in 30 of 48 pairs. Cost per solve fell 2.93%. Both arms solved 44 pairs and missed two. R4 alone solved postprocess in repetition one and schedule in repetition two. R5 reached the tool limit in both. Both strategies missed schedule in repetition one and leader in repetition two. The traces do not establish whether missing context caused the failures.

Of 110 R5 reads, Luna requested a specific symbol 50 times. Of those, 24 returned excerpts, 14 exceeded the size budget, 10 lacked a unique supported target and two had ambiguous dependencies. Prompt matching supplied eight more excerpts. The two-query rule triggered once and fell back on size. The 32 excerpts reduced R5 file output by 250,626 bytes (18.45%) relative to returning the same files in full. One depth attempt reread video.py after an excerpt and solved the question. The database retained paths and queries but omitted symbol names. The report recorded selection reasons.

### Uncertainty and decision

Cost fell 7.15% overall and the solve rate fell 4.17 percentage points. The 95% bootstrap interval for cost savings ran from −3.36% to +17.37%. The interval for the solve-rate change ran from −10.42 to 0 percentage points. The analysis resampled whole questions within evidence groups, keeping repetitions together (10,000 draws, seed 42). R5 cost 4.87% more in the first repetition and 18.35% less in the second. A quality loss beyond five points remains plausible. This comparison cannot establish the original 15% savings target against full history.

Keep R4 as the reference for retrieval changes. For R6, test whether the agent can recognize a localized request from the prompt and prior searches, then retain broader context when evidence spans files. Keep grading keys and evidence groups out of the selector. Log requested symbol names, review the lost solves and test whether automatic search selection adds value. Freeze fresh questions, the budget and stopping rule before another paid comparison. Include full history for a direct estimate of cumulative savings.

Tested on commit 02367bc with SDK 3.74.1, seed 42, a 70% excerpt threshold and a $0.75 estimated stopping threshold. Combined estimated spend was $0.129265. The run was exploratory. Runner SHA-256 was ac0db1f1b6bbdbb65f26dfecdf15a84193afa29ad65fadf946a314af86900d12.

## Offline prototype

Can we shrink a Python read without asking the agent for another tool call?
The original prototype was offline. The integrated runner adds a separate R5 schema and retains the historical protocol files.

Run from the project root with Python 3.12 and the LeRobot checkout at
53feaef37b67e8f4c23b6953e880ff535e39d6fe. Keep the database private.

```powershell
python -B -m unittest discover -s tests -p test_structural_read.py
python -B -m analysis.replay_reads experiments/live-lerobot-study-20261226T062632814559Z/runs.db C:\Users\jacob\lerobot
```

The replay uses a stand-in for model selection. It extracts only when exactly
one top-level class or function name occurs verbatim as a word in the prompt.
The extractor follows static same-module names, preserves decorators, includes
imports without opening external files and keeps original source order.
A visited set terminates cycles. Ambiguous bindings, parsing failures in the
extractor and oversized snippets return the original file. The replay assumes
parseable Python snapshots and checks recorded byte sizes.

## Results on the R4 compact-search arm

All 221 successful reads were replayed, totaling 2,646,770 bytes.
Carried bytes weight each result by the number of later model requests in
that attempt, holding behavior fixed. The original total was 3,845,398.

| Maximum snippet size | Shortened reads | Bytes saved | Carried bytes saved | Recorded anchors retained in shortened reads |
|---|---:|---:|---:|---:|
| 50% | 31 | 237,472 | 284,651 | 28/28 |
| 70% | 43 | 273,212 | 353,044 | 40/40 |
| 90% | 59 | 318,000 | 431,320 | 56/56 |

At 70%, 134 reads had no unique prompt match, 36 exceeded the budget and
eight encountered uncertain bindings. The baseline arm also replayed all
228 reads, shortening 44 and saving 332,238 bytes at 70%.

An anchor is a single recorded substring per evidence file. It is checked
after extraction. Other necessary facts may be missing. Local shadowing can
pull in extra definitions. Dynamic lookups, string references, mutations and
cross-file dependencies can escape detection. The byte threshold is a proxy
for size. This replay cannot measure API savings, new calls or answer quality.

Next, inspect evidence beyond anchors and compare explicit symbol choices from
prior search results on development tasks. Freeze a selector, threshold, fresh
questions, budget and stopping rule before live comparison with R4.

## Integrated R5 development runner

The structural pair compares compact-search and structural-read in alternating
order within evidence groups. Both keep full history and use R4 compact searches.
Only R5 offers the optional read_file symbol string. An explicit name selects
a top-level function or class. An empty string requests the full file. Omission
uses a unique prompt name first. With no prompt match, two distinct prior
queries must have hits in this file, all within one definition. Results in
the current batch are invisible to the selector. Each task starts fresh.
Selections are labeled as partial files and count the label toward the 70%
byte limit. The report records origin and fallback reason by call ID. For R5
reads, execution time includes selection, observation_bytes counts the full
file and formatted_bytes counts the actual returned text.

Run these offline from the project root with the original database and checkout.

```powershell
python -B -m unittest discover -s tests
python -B -m analysis.replay_search experiments/live-lerobot-study-20261226T062632814559Z/runs.db C:\Users\jacob\lerobot
python -B -m benchmarks --suite lerobot-study --repo C:\Users\jacob\lerobot --strategy structural --repeats 2 --seed 42
```

The second command reconstructs hits from prior successful substring searches
against the pinned files. The last command runs a separate scripted comparison,
including the tool schema in request size. Scripted reads omit the symbol.
Neither measures what an agent will choose in live inference.

### Development replay with the partial-file label

| R4 compact-search traces | Shortened / 221 | File bytes saved | Carried bytes saved | Checked anchors retained |
|---|---:|---:|---:|---:|
| Prompt only | 43 | 272,352 | 351,624 | 40/40 |
| Prompt plus search | 48 | 341,201 | 474,388 | 45/45 |

A single matching search lost seven anchors across both arms. Requiring two
distinct queries was selected after inspecting these development results.
Across 449 reads the revised rule shortened 98 and kept 91/91 checked anchors.
Seven shortened reads had no recorded anchor. Multiple anchors per file,
new questions and actual agent behavior need separate validation. This branch
changes the source fingerprint and cannot claim frozen v4 results. Use
0aa24aa for the historical runner. The R5 protocol is still exploratory.
