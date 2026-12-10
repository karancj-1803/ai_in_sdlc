# 05 — Complete Workflow Testing

Phase 3, 2026-12-03, commit `016274d`. Companion: [04-agent-performance.md](04-agent-performance.md).
Scope: Jira Ingestion through STP Preparation. Each run stopped at the STP Preparation approval, because approving it would start the excluded STP Execution agent.

## Verdict

**No live run produced a complete, correct result.** State handling and routing work. Outcomes fail because of model availability, missing retries, and a review stage that approves a wrong fix.

## Live runs

Real HTTP API, Jira and models, on comment-stripped copies of the demo apps. Code Review used the override model (`CODE_REVIEW_GEMINI_MODEL=gemini-3.5-flash-lite`).

| Ticket | Reached | Seconds | Tokens | Outcome |
|---|---|---|---|---|
| `DUM-2` password reset | Code Analysis | 121 | 28,419 | Analysis ended without verified evidence; STP returned 503 → **HTTP 500** |
| `DUM-3` login (analysis edited) | Code Review | 105 | 31,645 | **Wrong patch, Review PASS**; then STP 503 → HTTP 500 |
| `DUM-4` search | Code Review | 53 | 10,708 | **Correct patch**, verified in a browser; Review incomplete (quota); STP 503 → HTTP 500 |
| `DUM-5` empty task | Code Analysis | 104 | 1,395 | Empty Jira analysis, then quota error, then STP crash → HTTP 500 |
| `DUM-6`, `DUM-7` | not run | – | – | **Blocked:** daily model quota exhausted |

Seconds are the sum of request times, excluding human review. Workbooks produced live: **0 of 4**.

### The `DUM-3` false success

1. The ticket says uppercase usernames cannot log in.
2. Development replaced the lowercasing with `Trim` only, so mixed-case input is no longer normalized.
3. Review returned **PASS**, praising the removal of "aggressive LCase normalization".
4. The patch was written to the repository on approval, before the review ran.

A user relying on the verdict would accept a change that does not fix the ticket as written. The code was judged by reading, not executed: under a case-insensitive database collation the query could still match, which would then be due to the database and not the patch.

### The `DUM-5` failure chain

Jira Analysis returned nothing but reported success → Code Analysis hit the daily quota, reported "no change needed" and routed to testing → STP Preparation raised because the analysis was empty → HTTP 500. Three stages passed a bad result forward, and each approval succeeded until the last.

## Replayed runs (handoffs and routing only)

Real graph, API, Jira ingestion (except `EXT-1`) and file patching. **Model replies were replayed** from recorded component runs. These say nothing about model quality.

| Run | Path | Result |
|---|---|---|
| `DUM-4` code change | Ingestion → Analysis → Code Analysis → Development → Review → STP | Patch applied, workbook downloadable (5 cases), behavior verified |
| `DUM-6` code change | Same | Patch applied, workbook (3 cases), behavior verified |
| `DUM-2` no change | Ingestion → Analysis → Code Analysis → STP | Workbook (6 cases) |
| `EXT-1` external | Ingestion → Analysis | Next stage is closure; stopped there (excluded) |

The recorded choices were successful ones, so these show the pipeline can work when every model call succeeds and is correct.

## Verification checklist

| Property | Result | Evidence |
|---|---|---|
| Thread ID stable across approvals | PASS | 4 live runs |
| `completed_steps` accumulate | PASS | 4 live runs |
| Earlier step outputs preserved | PASS | 4 live runs |
| Next stage matches `approval_next` | PASS | All successful transitions |
| Code-change route | PASS | `DUM-3`, `DUM-4`, replays |
| No-change route | PASS | `DUM-2` replay |
| External route | PASS | `EXT-1` replay (and Phase 2) |
| No file change before approval | PASS | `DUM-3`, `DUM-4` |
| Patch applied on approval, to the analysed file | PASS | `DUM-3`, `DUM-4` |
| Human edit persists and reaches Code Analysis | PASS | `DUM-3` sentinel found in the Code Analysis input log |
| Review receives the patched file and before/after code | PASS | Live and replay |
| Token total equals per-agent sum | PASS | 4 live runs |
| Workbook downloadable | PASS (replay only) | No live run reached it |
| Failed stage cannot be approved onward | **FAIL** | `DUM-5` |
| Review verdict gates progress | **FAIL** | Incomplete review approved; also Phase 2 |
| STP receives the patch | **FAIL** | Not in its prompt |
| STP receives the review verdict | **FAIL** | Summary only |
| Run recoverable after a transient error | **FAIL** | HTTP 500; no retry. Phase 2: retries kept failing while the cause persisted |
| Final output is correct | **FAIL** | 1 correct patch, 1 wrong patch passed, 2 degraded |

## Handoff map

| From → To | Passed | Lost or wrong |
|---|---|---|
| Ingestion → Analysis | Summary, Description | Comments, attachments, priority |
| Analysis → Code Analysis | Whole report as text | An empty report is accepted |
| Code Analysis → Development | File, lines, snippet, fix text | 13 prompt fields `null`; confidence unused |
| Development → Review | File, before and after, evidence | Surrounding code |
| Review → STP | Summary text | Verdict, findings, patch |

## Operating constraint found

On the free tier used here, observed limits were:

| Model | Per minute | Per day |
|---|---|---|
| `gemini-3.5-flash-lite` | 15 | 500 |
| `gemini-3.7-flash` | not observed | 20 |

All three keys in `.env` hold the same value, so every stage shares one quota. This audit's testing **used up both daily quotas**; the provider reported a retry delay of about 14 hours.

A single ticket needed about 5 to 15 model requests.

## Improvement order

| # | Action | Why |
|---|---|---|
| 1 | Make Code Review see the whole function or file, assess security, and block on failure | Wrong and unsafe patches pass |
| 2 | Treat empty or failed stage output as failure and block approval | Bad results flow forward |
| 3 | Add retry with backoff for 429 and 503; return error states instead of 500 | 0 of 4 live runs finished |
| 4 | Run review before writing the patch, or offer rollback | Unreviewed changes reach the repository |
| 5 | Fix handoffs (Development prompt fields; patch and verdict to STP) | Context is lost |
| 6 | Add automatic syntax and test execution after patching | Nothing verifies behavior |

## Not tested

| Item | Reason |
|---|---|
| `DUM-6`, `DUM-7` live; repeat live runs | Quota exhausted |
| UI during these runs | Covered in Phase 2; not repeated |
| STP Execution, Jira Closure | Out of scope |
| RAG-enabled analysis | Not configured |
| Executing the patched ASP | No IIS or SQL Server |
| Rejection and concurrency paths | Covered in Phase 2 |
