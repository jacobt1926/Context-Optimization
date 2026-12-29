# R9a · Direct line reads

Can the agent retrieve the lines it already asks for while preserving correct answers? R9a keeps R8 automatic selection, compact search, named sections and full-file recovery. It adds explicit inclusive integer bounds on any read. A start outside the file is invalid. An end beyond EOF returns through the last line. This matters when a search hit gives the agent a location but no file length.

## Historical replay

The audited R8 run in `experiments/live-r8-20261227T214411721786Z` contained 50 numeric requests across 23 attempts and 16 questions. The replay translates numeric symbols into integer arguments, reads the pinned source through the normal dispatcher, checks every returned line, and leaves all later calls in place. Nine literal `start-end` requests have no recoverable bounds and are excluded.

| R8 response | Calls | R8 output bytes | R9a replay bytes | Calls followed by another read of this file on a later turn |
|---|---:|---:|---:|---:|
| Full file | 29 | 594,746 | 63,088 | 0 |
| Section | 14 | 59,126 | 59,126 | 4 |
| Outline | 7 | 15,068 | 24,882 | 6 |
| **Total** | **50** | **668,940** | **147,096** | **10** |

45 requests matched the original bounds, four ended past EOF and one began at zero. The zero-based request retains its original byte count in the estimate. No savings are credited for rejecting it. Full files contained the requested evidence along with unrelated text. Their size accounts for all of the gross savings. Replacing a short outline with actual code initially costs more bytes. The follow-ups may have served other purposes, so we cannot count them as eliminated turns.

Counting each output once per subsequent request, the 50 reads fell from 1,204,275 to 396,351 bytes. Estimated additional compact JSON overhead was 39,675 bytes for the schema across 575 turns plus 1,430 bytes for repeated arguments. The net estimate is 766,819 fewer bytes at fixed behavior. For scale, R8 presented 9,990,328 formatted bytes across **all** tools. This proxy excludes provider serialization, changes to other calls, caching and model decisions. It cannot predict cost or solve rate.

## Comparison plan

Use the pinned 60 questions twice in each arm with order reversed, matching the R8 model, prices, 12 turns and 12 calls. Each question has fresh history. The offline guided scenario uses evidence known in advance to select windows. The recovery scenario measures the overhead when no direct ranges are used. See the [runner guide](../benchmarks/README.md) for replay and audit commands.

For live data report cost per solve, total and uncached cost, input tokens, latency, tool errors, range use, recoveries, limits and changed solves. Resample questions within repository and evidence group, keeping both passes together. Check sensitivity by excluding both passes of the question with the most expensive pair. This is a development comparison against R8. The 15% project target still requires fresh questions against full history.

## Verified offline results

The run in `experiments/offline-r9a-20261227T232222597585Z` passed the SQLite audit on all 240 attempts. All 120 R8 control traces matched the original R8 offline request sizes at every turn. The 94 guided R9a reads returned 88 partial files and six complete files.

| Scripted scenario | R8 request bytes | R9a request bytes | R8 → R9a turns | Change in bytes |
|---|---:|---:|---:|---:|
| Guided direct windows | 7,761,407 | 5,503,381 | 226 → 214 | −29.09% |
| Full recovery without direct reads | 15,243,433 | 15,257,632 | 226 → 226 | +0.09% |

The earlier development replay omitted integer arguments from SQLite. Its audit rejected the incomplete log. The verified run uses the corrected logger. A separate mock client exercised all 240 live-format attempts and the audit rejected a deliberately removed range.

## R9a versus R8 | Live comparison

**R9a reduced estimated cost by 42.13% relative to R8.** Its solve rate fell by 3.33 percentage points. The 95% interval still allowed losses above the five-point margin. The subsequent [R9a-V study](experiment_09av.md) tests the entire system against plain full history.

| Metric | R8 | R9a |
|---|---:|---:|
| Solved | 116/120 | 112/120 |
| Estimated cost | $0.192383 | $0.111333 |
| Cost per solve | $0.001658 | $0.000994 |
| Input tokens | 2,298,058 | 1,538,098 |
| Turns | 563 | 637 |
| Tool requests | 623 | 694 |
| Total elapsed seconds | 1,665.47 | 1,764.18 |

The paired bootstrap gave 95% intervals of 23.86% to 55.83% for cost savings and −8.33 to +0.83 percentage points for solve-rate change. The model used 178 ranges across 83 attempts. Input tokens fell 33.07% while elapsed time rose 5.93%. R9a was cheaper on 80 pairs. Savings were 30.62% under ordinary input pricing and 35.73% after removing both passes of the question with the most expensive pair.

R9a lost five solves and gained one. Three cross-file losses exhausted the turn or call budget. On both passes of `fastapi/no_schema_body`, R9a answered `"yes"` where the grader required `true`. Both grades stand. Future questions should spell out answer types.

The run resumed twice after connection failures. The audit verified 184 and then 190 retained attempts against the original checkpoints. Each interrupted pair was repeated together. The final 240 attempts cost an estimated $0.303716. Known spend including discarded attempts was $0.305880. The interruptions may have affected cache reuse.
