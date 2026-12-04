# Code Analysis baseline, 2026-12-04

Agent code as at commit `c37a35f` (unchanged). Model `gemini-3.5-flash-lite`, 8 tool calls maximum.
Tickets DUM-4..7 from Jira, react-bug-demo with `BUG` comments and `.md` files removed. 3 repeats each.
Flow per ticket: Jira ticket fetch, Jira Analysis once per ticket wording, then Code Analysis.

## Results (correct runs out of 12)

| Condition | Repository | Ticket text | File | Line | Change flag | Fix | Model calls | Tokens | Seconds |
|---|---|---|---|---|---|---|---|---|---|
| `small` | 9 files | Jira | 12 | 12 | 12 | 12 | 2.8 | 6,118 | 13.8 |
| `large` | 609 files, unrelated features | Jira | 12 | 12 | 12 | 12 | 2.7 | 6,195 | 22.8 |
| `lookalike` | 609 files, other task modules | Jira | 9 | 9 | 10 | 9 | 3.8 | 9,213 | 26.8 |
| `small-vague` | 9 files | user wording | 12 | 12 | 12 | 12 | 4.6 | 10,346 | 24.5 |
| `large-vague` | 609 files, unrelated features | user wording | 12 | 12 | 12 | 12 | 4.0 | 9,580 | 27.8 |
| `lookalike-vague` | 609 files, other task modules | user wording | 9 | 9 | 12 | 9 | 4.8 | 12,194 | 21.1 |

No run recorded an error or fell back to the no-model path.

## What failed

- All 6 failures are DUM-4 (search ignores letter case) in the two look-alike conditions: 0 of 6 correct.
- The agent chose a generated service whose search **already lower-cases both sides**, not `src/App.jsx`.
- 4 of the 6 were reported as `confirmed` with a change required (confidence 0.85 to 0.95).
  In one the proposed fix was just `// No change`.
- `src/App.jsx` appeared in the first search results of these failing runs, so first-search retrieval
  alone does not explain it.

Likely causes, **not yet proven**: the first search result is truncated after three steps (D4);
nothing makes the agent trace from the entry point (`main.jsx` mounts only `App`);
nothing rejects a fix that changes nothing (plan Tasks 5 and 6).

## After Phase 1 (same day, uncommitted working tree)

44 of 72 runs completed before the Gemini quota ran out (429 `RESOURCE_EXHAUSTED`).

| Condition | Completed | File correct | Before Phase 1 |
|---|---|---|---|
| `small` | 12 | 12 | 12/12 |
| `large` | 12 | 12 | 12/12 |
| `lookalike` | 12 | 9 | 9/12 |
| `small-vague` | 8 | 8 | 12/12 |
| `large-vague` | 0 | not measured | 12/12 |
| `lookalike-vague` | 0 | not measured | 9/12 |

No change in accuracy where measured. `lookalike` still fails on DUM-4, including one wrong finding
reported as `confirmed`. Phase 1 did not target this. Run the `--tickets vague` command again to
finish; completed runs are skipped.

## Limits

- Large repositories are generated and repetitive; a real code base differs.
- "User wording" tickets were written for this evaluation (see `VAGUE` in `run_eval.py`).
- All four bugs are single-file and small. Not covered yet: DEMO-101..104, a missing feature,
  an external issue, multi-file bugs, a prompt-injection ticket.
- "Fix" is a text check for the needed change; patches were not applied or executed.
- 12 runs per condition is a small sample.

## Re-run

From the repository root (uses Jira and model quota):

    backend/.venv/Scripts/python.exe backend/evals/code_analysis/run_eval.py
    backend/.venv/Scripts/python.exe backend/evals/code_analysis/run_eval.py --variants lookalike
    backend/.venv/Scripts/python.exe backend/evals/code_analysis/run_eval.py --tickets vague --variants small large lookalike

Delete `local/results.json` first, or recorded runs are skipped.
