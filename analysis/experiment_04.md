# Experiment 4 — Lossless search compaction

Does a reversible search format lower estimated API cost while preserving solve rate? Both arms keep the complete history. The only input change is the representation of successful search results. There is no cutoff, masking, extra model, or relevance filter.

## Run from the repository root in PowerShell

Use the same environment as Experiment 3, including openai 3.74.1, python-dotenv, Git and the pinned LeRobot checkout. The following checks run offline.

```powershell
python -B -m unittest
python -B -m benchmarks --suite lerobot-study --repo "$HOME\lerobot" --strategy compaction --repeats 4 --frozen
```

This command starts paid requests. Run it once with no competing replays. It checks the code, protocol, SDK and source snapshot before collection.

```powershell
python -B -m benchmarks --suite lerobot-study --repo "$HOME\lerobot" --strategy compaction --repeats 4 --frozen --live
```

The runner prints its timestamped folder under experiments, checkpoints report.json after each attempt and stores measurements in runs.db. A completed frozen live run automatically audits both files, prints the comparison and saves analysis.json. For offline reanalysis use `python -B -m analysis.experiment_04 <run-directory>`. Keep raw reports and databases private. An interrupted run is partial. Repeating the live command starts a new paid collection.

## Intervention

The baseline serializes the search dictionary with Python's default json.dumps. The candidate prints each JSON-quoted path once followed by lines in the form `number:original text`. The decoder splits only the first colon, preserving indentation, trailing spaces, Unicode, duplicate matches and ordering. Each nonempty compact result must decode to exactly the baseline JSON before it is appended. Empty results, errors, listings and file reads stay unchanged. No earlier message is rewritten.

SQLite retains original UTF-8 observation_bytes and pre-insertion formatted_bytes. The analysis counts successful searches with a subsequent request once. Raw and formatted sizes within the candidate refer to the same searches. Total input tokens and cost come from live usage across all turns, including later presentations. File rereads, tool errors, limits, cache reads and writes, output and elapsed time remain visible in the report.

## Design and decision rule

The frozen v4 protocol uses the same 24 development questions, grader, model, prices, 12-turn and 12-tool limits as R3. Four repetitions give 96 adjacent pairs and at most 2,304 model requests. Seed 42 shuffles cases. Within each file group four questions start with each arm per pass. Order reverses each pass. Every attempt has fresh history. Provider caches may persist across attempts.

Compare all complete priced pairs, including questions with no searches. Count limits and incomplete responses as unsolved with costs retained. Stop after an attempt on API failure, timeout, missing cost, unexpected served model, masking or estimated spend of $0.75. The last attempt can cross that threshold. Inspect partial data separately.

The target is at least 15% lower aggregate estimated cost with at most five percentage points of solve-rate loss. Review changed solves, costs per solve, cache behavior, order, group and repetition. Report 95% intervals using 10,000 bootstrap draws resampling whole questions within file groups. Repetitions stay together. Treat wide intervals as inconclusive. Confirm promising results on fresh questions.

## Offline scope

The initial pilot used 50 distinct identifier searches over the 35 evidence files. All 670 matches round-tripped. Search bodies fell from 70,249 to 54,008 bytes. A separate one-pass replay on those files ran one scripted search per question followed by the reference reads. Cumulative serialized requests fell from 1,720,908 to 1,683,200 bytes (2.2%). The frozen local replay searches all 922 pinned Python files, so its totals will differ. Live queries are chosen by the agent. Offline bytes establish neither API savings nor answer quality.
