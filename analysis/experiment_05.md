# R5 structural reads · offline prototype

Can we shrink a Python read without asking the agent for another tool call?
The live registry and v1–v4 protocols remain unchanged.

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
