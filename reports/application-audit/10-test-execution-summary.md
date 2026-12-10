# 10 — Test Execution Summary

Phase 2, 2026-12-03, branch `feat_make_generic_agent`, commit `016274d`.
Details: [02-frontend-testing.md](02-frontend-testing.md) · [03-backend-testing.md](03-backend-testing.md)

## Verdict

**The main path works as far as Code Review, then stops.** With the current configuration no run completes: STP Preparation returns HTTP 500 because its key is missing. Code Review cannot give a verdict for the same reason. Failure handling is weak on both sides.

STP Execution and Jira Closure are excluded: the owner states they are not implemented.

## Totals

| Area | Passed | Failed | Blocked | Skipped (items) |
|---|---|---|---|---|
| Frontend | 36 | 19 | 3 | 4 |
| Backend (audit tests) | 41 | 28 | 2 | 6 |
| Existing automated tests | 71 | 6 | 0 | 0 |
| **All** | **148** | **53** | **5** | **10** |

Additionally, 7 existing test files fail to import and contribute no results.
Some audit tests deliberately probe hardening, so the pass ratio is not a quality score.

## Stage status

| Stage | Live status | Note |
|---|---|---|
| Jira Ingestion | Works | Crashes on null priority (mocked) |
| Jira Analysis | Runs | Quality not yet evaluated; external route not seen live |
| Code Analysis | Runs | Quality not yet evaluated |
| Code Development | Works for DUM-3 and DUM-4 | DUM-4 matches the documented fix; DUM-3 patch not verified by execution |
| Code Review | **Blocked** | Static part only |
| STP Preparation | **Blocked** | Code works with a mocked client |

## Fix first

| # | Severity | Issue | Evidence |
|---|---|---|---|
| 1 | Critical | Bearer token printed to console | M23b |
| 2 | Critical | No authentication; any web origin accepted; attachments public | A04, L14 |
| 3 | Critical | `decision: "rejected"` can be turned into approval, and approval writes to the repository | L20 |
| 4 | Critical | Unknown thread or stray GET starts new workflows, which also delete stored attachments | A17–A19, L15 |
| 5 | High | STP failure is an unhandled 500; the UI sees a CORS error; the run is lost | L08, J17, M17 |
| 6 | High | Agent errors are not shown; failed stages can be approved | U02, M12 |
| 7 | High | Code development failure leaves the run stuck | M13, U03 |
| 8 | High | Failed or missing review does not block | M15, M16, U09 |
| 9 | High | Duplicate approvals accepted concurrently | M20 |
| 10 | High | UI can mix two tickets, or run a different one than shown | U12, F14 |
| 11 | Medium | Artifact folder handling | L21, 2 unit tests |
| 12 | Medium | Test suite partly broken | 6 failures, 7 import errors |

For item 3, the shipped UI sends `decision: "approved"` only; the conflict needs a direct API caller. Whether a duplicate approval (item 9) can apply a patch twice was not established: the test counted HTTP statuses only.

## Changes since Phase 1

| Phase 1 statement | Now |
|---|---|
| Backend cannot start (`openpyxl`) | Installed locally; backend starts. It is **still not listed in `requirements.txt`** |
| `frontend/node_modules` absent | Present. `frontend/package-lock.json` is modified (128+/86−), by an install made outside this audit |
| No Jira test tickets | `DUM-2` to `DUM-7` exist |
| `/stp-output` route appears unreachable | Confirmed (M06) |
| Artifact folder nesting | Confirmed (L21) |
| Code development failure leaves run stuck | Confirmed (M13) |
| Token printed in bearer mode | Confirmed (M23b) |

## To unblock

1. Add `CODE_REVIEW_GEMINI_API_KEY` and `STP_PREPARATION_AGENT_API_KEY` to `.env`.
2. Provide, or allow creating, an external-dependency ticket.
3. Decide whether to keep the `package-lock.json` change.

## Integrity

- No application source file was modified.
- No result is estimated. Mocked tests are labelled as such.
- Timings and token counts come from single runs.
