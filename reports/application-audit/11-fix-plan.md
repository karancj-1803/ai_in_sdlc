# 11 — Phased Fix Plan

2026-12-04. Reorders the roadmap in [09](09-final-assessment.md) into smaller phases, small fixes first.
IDs: `S-`, `F-NN` in [08](08-mvp-feature-gap.md); `C-`, `D-` in [06](06-code-cleanup.md); `O-` in [07](07-code-optimization.md); codes without a hyphen (`M24`, `L09`, `U08`, `F13`) are Phase 2 test IDs.
STP Execution and Jira Closure are excluded.

## Working rules

- One phase at a time, started only on the owner's go-ahead.
- Each fix gets a test that fails first, where it can be tested.
- A phase ends with the test results and a manual check list. The owner reviews, then asks for the commit.
- One commit per phase. A new phase does not start on top of an uncommitted one.

Size (judgment): **S** about a day or less, **M** a few days, **L** a week or more.

## Phases

| Phase | Name | Size | State |
|---|---|---|---|
| 1 | Safety fixes | S | Done, **uncommitted** |
| 2 | Small isolated bug fixes | S | Next |
| 3 | Test repair and cleanup | S–M | Planned |
| 4 | Backend error handling | M–L | Planned |
| 5 | UI error handling, Reject and Retry | M | Planned |
| 6 | Code Review gate | M–L | Planned |
| 7 | Agent quality and tokens | L | Planned |
| 8 | Safe delivery of changes | L | Planned |
| 9 | Remaining MVP features | L | Planned |

### Phase 1 — Safety fixes (done)

| Item | Change |
|---|---|
| S-01 | Credential printing removed |
| S-02 | A rejection always wins |
| F-05 | Origins limited to the local UI; README binds to `127.0.0.1` |

9 new tests pass; the suite has the same 6 failures and 7 import errors as before. Not checked in a running app. The shared-token part of F-05 is not done.

**Commit message:** `fix: stop credential output, honor rejection, restrict API origins`

### Phase 2 — Small isolated bug fixes

| Item | Fix |
|---|---|
| S-08 / O-01 | Patch prompt picks the function that contains the target line |
| M24 | Timeout on the Jira issue request |
| M25 | Ticket with no priority (or other null fields) no longer fails |
| L09 | Error messages name the correct API key variables |
| M21, test F05 | Blank ticket ID is rejected with a message |
| Tests F13, F14 | Ticket ID is validated and URL-encoded |
| U08 | Graph draws Code Review to STP Preparation |

**Done when:** each has a passing test, or a browser check for UI items.

**Commit message:** `fix: small correctness bugs in ingestion, patch context and UI`

### Phase 3 — Test repair and cleanup

| Item | Work |
|---|---|
| Tests | Fix or retire the 6 failing tests and 7 files that do not import |
| C-01–C-04, C-11, C-12 | Remove dead code |
| C-16, C-17 | Remove unused assets |
| D-01–D-03, D-06, D-07 | Correct Python dependencies |

**Needs a decision:** whether the help-portal RAG code stays (most broken tests belong to it).

**Done when:** the full suite passes from a fresh install.

**Commit message:** `chore: repair tests, remove dead code and unused dependencies`

### Phase 4 — Backend error handling

S-03 (unknown thread gives 404; start by `POST`, with the matching UI call), S-04 (failed or empty output cannot be approved), S-05 (retries, no 500s), S-09 (duplicate approvals), rest of S-10 (attachment folders and access).

**Done when:** injected 429, 503 and bad replies leave every stage in a visible state that can be retried.

### Phase 5 — UI error handling, Reject and Retry

S-07 (show errors; no mixed tickets), feature F-01 (Reject and Retry), C-30 and C-31 (one source for graph and status).

**Depends on:** Phase 4. **Done when:** the Phase 2 browser tests for these pass.

### Phase 6 — Code Review gate

S-06: review sees the whole function or file, may judge security, handles code fragments, and a failed or incomplete verdict blocks progress.

**Needs:** model quota; a decision on the review model.

**Done when:** no expected-fail review case passes in 3 repeats.

### Phase 7 — Agent quality and tokens

First turn the Phase 3 audit scripts into a repeatable evaluation set. Then the agent changes in report 09 section 4, feature F-08, O-02–O-08, O-10, and duplicate consolidation (C-23–C-25).

**Needs:** model quota; harder tickets.

**Done when:** the section 4 targets are met, with tokens measured before and after.

### Phase 8 — Safe delivery of changes

Features F-02 (apply after review), F-03 (git branch or patch file, undo), F-04 (run a build or test command).

**Depends on:** Phase 6. **Needs:** a target repository with a runnable build or tests.

### Phase 9 — Remaining MVP features

Features F-09 (setup check), F-11 (reopen a run), F-12 (persist runs), F-10 (progress), F-06 (edit patch), F-07 (use comments). Then update the README and project overview. Split into several commits.

## Decisions needed

| Decision | Needed before |
|---|---|
| Keep or remove help-portal RAG; keep the `asp-review` tool | Phase 3 |
| Review model and quota plan | Phase 6 |
| First repository and language to support | Phase 8 |
| Local SQLite for saved runs | Phase 9 |
| Parallel STP preparation (conflicts with testing the actual patch) | Phase 9 |
