# 08 — MVP Feature Gap Analysis

Phase 5, 2026-12-04, commit `016274d`. Companion: [09-final-assessment.md](09-final-assessment.md).
No new tests were run in this phase and no source was changed. Evidence refers to earlier reports.

**Scope:** STP Execution and Jira Closure are excluded at the owner's instruction. They are not planned, estimated or prioritized here. The requirements document does require them (including L3 approval and UAT handoff), so the MVP below is **not** the full documented product.

## 1. Purpose

Take a Jira ticket and, with a person approving each step, produce an understood problem, a located cause, a code fix, a review of that fix and a test plan. The value is **a change a developer can trust sooner than doing it by hand**.

MVP definition used here:

> For a ticket against one configured repository, a user gets a reviewable fix and a test plan, can reject or retry any step, is never told a bad result is good, and can take the change away safely.

## 2. Requirement coverage

Source: `docs/Product_Requirement_Document.txt`.

| Requirement | Status | Evidence |
|---|---|---|
| Ticket ID in, details from Jira | Met | Phase 3: correct on `DUM-2`..`DUM-7` |
| Detailed analysis report | Met, with gaps | Ignores comments and attachments; can be empty yet successful |
| Code analysis and change decision | Partly met | Locates well; confidence unreliable; failure reads as "no change" |
| Conditional code development | Partly met | One replacement in one file |
| Code review | **Not dependable** | Passes broken fixes; verdict blocks nothing |
| STP preparation in parallel with development, then converge | **Not met** | Sequential; the plan never sees the patch |
| React + FastAPI + LangGraph | Met | Phase 1 |
| Authentication, database, history not needed in v1 | Followed | F-05 and F-12 propose two narrow exceptions |
| STP execution, L3 approval, UAT, closure | Out of scope | – |

## 3. Priorities and effort

- **P0** — without it the MVP is unsafe or misleading
- **P1** — high value once P0 holds
- **P2** — nice to have
- **P3** — later
- **Effort** (judgment, not measured): **S** under 1 day, **M** 1–3 days, **L** 1–2 weeks, one developer

"Stage" refers to the roadmap in report 09.

## 4. Recommended features

These are **new capabilities**. Defect fixes are listed in section 5.

### P0 — essential MVP

| ID | Feature | Gap it fills | Effort | Depends on | Stage |
|---|---|---|---|---|---|
| F-01 | **Reject and Retry** for every stage, with an optional note passed to the re-run | No Reject control (J12); a failed patch leaves only "Home" (U03) | M | S-04, S-05 | 1 (reject, retry), 3 (note) |
| F-02 | **Apply after review:** propose, review, then apply on a final approval | The file is written before Code Review runs | M | S-06; graph change | 3 |
| F-03 | **Safe delivery and undo:** apply on a new git branch or export a `.patch`; one-click revert | Writes into the working tree; recovery means copying a `backup/` file by hand | M | F-02; git in the target repository | 3 |
| F-04 | **Checks after patching:** a configured command (build, lint, tests) with output shown to the user and to Review | Nothing verifies behavior; ASP patches were never executed | M for a command hook; language checks extra | F-03 for a safe place to run | 3 |
| F-05 | **Local-use protection:** bind to localhost, allow only the UI origin, require a shared token if exposed | Anyone who can reach the API can start runs and apply patches. Full user accounts are **not** proposed | S | None | 1 |

### P1 — high value

| ID | Feature | Gap it fills | Effort | Depends on | Stage |
|---|---|---|---|---|---|
| F-06 | Edit the patch (and the target location) before approval | Only ticket and analysis fields are editable; a nearly right patch cannot be corrected | M | Existing patch validator | 3 |
| F-07 | Use ticket **comments** (then attachments) in analysis | Only summary and description reach the model | S comments; M attachments | Token budget (O-07, O-08) | 3 |
| F-08 | Give STP Preparation the patch and review verdict | The test plan cannot target the actual change | S | S-06 | 2 |
| F-09 | **Setup check** at start-up and in the UI: Jira, model keys, model names, repository path | Missing keys surface mid-run as 500 errors (L08, L09) | S | None | 3 |
| F-10 | Live progress while a stage runs | One blocking request, up to 104 s for Code Analysis, with no detail | M | Streaming or polling endpoint | 3 |
| F-11 | Read a run's state and reopen it after reload | Reload loses the run (U10) | S while the backend stays up | A read endpoint for a thread | 3 |
| F-12 | Keep run state across backend restarts | `MemorySaver` loses all runs. A small departure from "no database in v1": a local SQLite checkpointer only | S–M | New package (`langgraph-checkpoint-sqlite`); F-11 | 3 |

### P2 — nice to have

| ID | Feature | Why not higher | Effort | Depends on |
|---|---|---|---|---|
| F-13 | Multi-file patches | Valuable, but unsafe until review and checks work | L | F-02, F-03, F-04 |
| F-14 | Choose the repository per ticket or project key | One repository is enough to prove value | M | Configuration model; per-repository index |
| F-15 | Run summary export (analysis, diff, verdict, test plan) | Useful for hand-off; the parts are already visible | S | None |
| F-16 | Cost view per run and a budget limit | Token counts already shown; a limit mainly protects quota | S | Accurate `call_count` |
| F-17 | STP preparation in parallel with development, as the requirements describe | Saves little (STP median 7 s) and conflicts with F-08. **Owner decision** | L | Graph redesign |

### P3 — future

| ID | Feature | Condition to start |
|---|---|---|
| F-18 | Help-portal retrieval (RAG) | A measured accuracy problem that documentation would solve |
| F-19 | Pull request creation | F-03 and F-04 in regular use |
| F-20 | Users, roles, audit history | More than one team using a shared deployment |
| F-21 | Queue or batch several tickets | Reliable single-ticket runs and a non-free quota |

## 5. Stabilization items (defects, not features)

All P0 items are required for the MVP.

| ID | Item | Priority | Effort | Evidence |
|---|---|---|---|---|
| S-01 | Stop printing credentials in Jira ingestion | P0 | S | M23b |
| S-02 | Honor `rejected` over free-text approval | P0 | S | L20 |
| S-03 | Unknown thread returns 404; starting a run is a `POST` | P0 | S–M | A17–A19 |
| S-04 | Empty or failed stage output is an error state that cannot be approved | P0 | M | `DUM-5`, M12 |
| S-05 | Retry with backoff on 429/503; return error states, not 500 | P0 | M | L08, Phase 3 faults |
| S-06 | Code Review: whole function or file as input, security allowed, fragment-aware static rules, verdict gates progress | P0 | M–L | A1, A2, S1, S3, M15, M16 |
| S-07 | Show agent errors in the UI; fix mixed tickets and unencoded IDs | P0 | M | U02, U03, U12, F14 |
| S-08 | Fix the wrong-function selection in the patch prompt | P0 | S | O-01 |
| S-09 | Block duplicate concurrent approvals | P1 | S | M20 |
| S-10 | Jira timeouts; per-ticket attachment folders; attachment access control | P1 | S–M | M24, L14, L15 |

## 6. Do not implement yet

| Item | Reason |
|---|---|
| STP Execution, Jira Closure, Jira write-back | Excluded by the owner; closing tickets on today's results would be unsafe |
| Unattended or auto-approve mode | The approval gate is the main safeguard |
| More agents | The existing ones are not yet dependable |
| Agentic multi-step code writing, large refactors | Even single-change patches are not verified automatically |
| Multi-file patches before F-02 to F-04 | Larger unverified writes |
| RAG expansion or a vector store for code | Localization worked on the tested repositories (46 of 48); large ones are untested, so test first |
| SSO, role-based access, multi-tenancy | Not needed for local use; the requirements defer it |
| Production database, history analytics, dashboards | Deferred by the requirements; no demonstrated need |
| Containers, orchestration platforms, horizontal scaling | No deployment target; state is single-process |
| More model providers | The existing three factories already disagree (C-23) |
| Replacing LangGraph or rewriting the frontend | The problems found are not caused by either |
