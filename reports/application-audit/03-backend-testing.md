# 03 — Backend Functional Testing

Phase 2, 2026-12-03, commit `016274d`. Scope excludes the STP Execution and Jira Closure agents.

## Setup

| Item | Value |
|---|---|
| Server | `uvicorn app.main:app` from `backend/`, Python 3.14.3, `:8000` (demo ASP copy) and `:8001` (React copy) |
| Config | Project `.env`, with `BASE_ROOT_DIRECTORY`, `CODE_ANALYSIS_ARTIFACTS_FOLDER` (and `PROJECT_NAME` on `:8001`) overridden to temporary copies |
| Jira | Real, read-only. Credentials valid; one project, `DUM` |
| LLM | `gemini-3.5-flash-lite` |
| Database | **None exists**, so there is no connectivity to test |

Scripts are in [evidence/phase2](evidence/phase2/).

## Result totals

| Group | Passed | Failed | Blocked |
|---|---|---|---|
| A — live API | 17 | 6 | 0 |
| L — live workflow | 11 | 9 | 2 |
| M — in-process, externals mocked | 13 | 13 | 0 |
| **Subtotal (this audit)** | **41** | **28** | **2** |
| Existing test suites | 71 | 6 (+7 files do not import) | 0 |

## A — Live API tests

| ID | Request | Expected | Actual | Result |
|---|---|---|---|---|
| A01 | `GET /` | 200 | 200 status JSON | PASS |
| A02 | `GET /docs` | 200 | 200 | PASS |
| A03 | `GET /openapi.json` | 5 routes | 5 routes | PASS |
| A04 | Preflight and GET from `http://evil.example` | Origin refused | Origin echoed with `allow-credentials: true` | **FAIL** |
| A05 | `POST /` | 405 | 405 | PASS |
| A06 | Unknown path | 404 | 404 | PASS |
| A07 | Missing attachment | 404 | 404 | PASS |
| A08 | Encoded traversal on `/attachments` | Refused | 404 | PASS |
| A09 | Missing workbook | 404 | 404 | PASS |
| A10 | Encoded traversal on `/stp-output` | Refused | 404 | PASS |
| A11 | Preview of missing workbook | 404 | 404 | PASS |
| A12 | Preview of non-xlsx name | 400 | 400 | PASS |
| A13 | Approve with empty body | 422 | 422 | PASS |
| A14 | Approve with malformed JSON | 422 | 422 | PASS |
| A15 | Approve with invalid decision | 422 | 422 | PASS |
| A16 | Approve with wrong edits type | 422 | 422 | PASS |
| A17 | Approve with unknown thread | 404 | **200, starts a new workflow for ticket `None`** and calls Jira | **FAIL** |
| A18 | Reject with unknown thread | 404 | Same as A17 | **FAIL** |
| A19 | `GET /api/v1/approve` | 405 | **200, runs a workflow for ticket "approve"** | **FAIL** |
| A20 | `GET /api/v1/` | 404 | 404 | PASS |
| A21 | Start with non-existent ticket | Clear error | 200 with `error` field (404 would be conventional) | PASS |
| A22 | Approve that failed run | Refused | 200, `current_step: "completed"` with no completed steps | **FAIL** |
| A23 | Approve again after it ended | 409 | 200, same state | **FAIL** |

## L — Live workflow

| Ticket | Ingestion | Analysis | Code analysis | Development | Review | STP prep |
|---|---|---|---|---|---|---|
| DUM-3 (ASP login) | 0.58 s | 17.3 s, 1,445 tok | 75.4 s, 18,331 tok, 5 tool calls | 11.6 s, 2,495 tok | `REVIEW_INCOMPLETE` | 500 |
| DUM-4 (React search) | 0.67 s | 4.1 s, 1,395 tok | 32.6 s, 6,739 tok, 2 tool calls | 1.3 s, 1,365 tok | `REVIEW_INCOMPLETE` | 500 |
| DUM-2 (password reset) | 3.0 s | 3.0 s, 1,601 tok | 52.1 s, 22,268 tok, 8 tool calls, no change | not reached | not reached | 500 |

Single runs, so these are observations, not reliability or performance statistics. One transient Gemini 503 was retried by the SDK. Output quality is for the agent-evaluation phase.

| ID | Test | Result | Evidence |
|---|---|---|---|
| L01 | Ingestion returns ticket data | PASS | DUM-2..7 fetched; DUM-1 is a real 404 |
| L02 | Jira analysis returns structured report | PASS | |
| L03 | Code analysis returns report with evidence | PASS | |
| L04 | Development proposes a patch | PASS | |
| L05 | Approval applies patch with backup, CRLF kept | PASS | 76 CRLF lines before and after; backup under `backup/DUM-3/` |
| L06 | Review verdict from LLM | BLOCKED | Key missing |
| L07 | STP plan generation | BLOCKED | Key missing |
| L08 | Missing STP key gives a handled response | **FAIL** | 500, no CORS header; every retry 500 |
| L09 | Error names the correct variable | **FAIL** | Says `GOOGLE_API_KEY`; the one read is `STP_PREPARATION_AGENT_API_KEY`. Review likewise says `GEMINI_API_KEY` for `CODE_REVIEW_GEMINI_API_KEY` |
| L10 | DUM-4 reaches a correct patch | PASS | One-line `toLowerCase()` fix, matches the documented fix |
| L11 | Attachments and comments ingested | PASS | 2 attachments, 2 comments |
| L12 | No-change result routes to STP preparation | PASS | DUM-2 |
| L13 | Attachment download | PASS | JPEG 166 kB, PDF 148 kB |
| L14 | Attachments require authorization | **FAIL** | Downloaded with no credentials |
| L15 | Attachments survive another run | **FAIL** | 404 after a different ticket started |
| L16 | Reject ends the run | PASS | |
| L17 | Approve after reject is refused | **FAIL** | 200, unchanged state |
| L18 | Ingestion edits applied | PASS | |
| L19 | Edits limited to known fields; ticket ID checked | **FAIL** | Arbitrary key accepted; mismatched `ticket_id` accepted and echoed |
| L20 | `decision: "rejected"` is honored | **FAIL** | With `approval_text: "ok"` the stage was **approved** |
| L21 | Index written to the configured folder | **FAIL** | Written to `<folder>/demo-app_artifacts` |
| L22 | Structure warnings are accurate | **FAIL** | VBScript check on JSX: "Function count (3) != End Function count (0)" |

## M — In-process tests with mocked externals

FastAPI `TestClient`; Jira, LLM and STP client replaced. These exercise the real routing, API, patching and workbook code.

| ID | Test | Result | Evidence |
|---|---|---|---|
| M01 | No file change before approval | PASS | |
| M02 | Approval applies patch and writes backup | PASS | |
| M03 | Review PASS verdict | PASS | |
| M04 | STP plan and workbook | PASS | |
| M05 | Workbook content | PASS | 2 cases at rows 16–17 |
| M06 | `/stp-output` uses the validated route | **FAIL** | Static mount answers; no `Content-Disposition` |
| M07 | Preview URL reachable by external viewer | **FAIL** | Embeds `127.0.0.1` |
| M08 | Per-agent token usage recorded | PASS | |
| M09 | External ticket routing | PASS | |
| M10 | No-change routing | PASS | |
| M11 | Edited analysis changes route | PASS | |
| M12 | Failed Jira analysis blocks progress | **FAIL** | Approve moves on to code analysis |
| M13 | Recovery after development failure | **FAIL** | Approve 409 repeatedly; only reject works |
| M14 | Code analysis exception handled | PASS | |
| M15 | Incomplete review blocks progress | **FAIL** | Advances to STP preparation |
| M16 | FAIL review blocks progress | **FAIL** | Advances to STP preparation |
| M17 | STP failure handled | **FAIL** | 500 |
| M18 | Patch target outside repository refused | PASS | |
| M19 | File changed after proposal | PASS | 409, file untouched |
| M20 | Concurrent duplicate approval | **FAIL** | Both returned 200 |
| M21 | Blank ticket ID rejected | **FAIL** | 200 |
| M22 | 400-character ticket ID handled | **FAIL** | 500 |
| M23a | Basic auth: token not printed | PASS | |
| M23b | Bearer auth: token not printed | **FAIL** | **Token appears in stdout** |
| M24 | Jira issue request has a timeout | **FAIL** | None set |
| M25 | Issue with `priority: null` | **FAIL** | `AttributeError`; user would see "Ticket could not be found" |

## Existing test suites

Run offline with dummy keys and a dead proxy.

| Suite | Passed | Failed |
|---|---|---|
| `test_code_development` | 15 | 0 |
| `test_jira_analysis` (includes some closure tests) | 16 | 0 |
| `test_workflow_contract` (includes some closure tests) | 10 | 0 |
| `test_code_review_integration` | 4 | 0 |
| `test_jira_ingestion_auth` | 4 | 0 |
| `test_help_portal_extractor` | 3 | 0 |
| `test_stp_preparation` | 2 | 0 |
| `test_code_analysis` | 4 | 2 |
| `test_help_portal_crawler` | 3 | 4 |
| Code review package | 10 | 0 |
| **Total** | **71** | **6** |

| Failing or unimportable | Cause |
|---|---|
| `test_explicit_artifact_folder_override_wins` | Suffix appended to an explicit folder (same as L21) |
| `test_project_specific_artifact_folder_is_used` | `Path(None)` when the variable is unset |
| Crawler: 4 tests | Missing method `_extract_main_content_html`; URL filtering and expansion differ; popup not detected |
| `test_help_portal_chunker`, `_embeddings`, `_qdrant`, `_retriever` | Import names the modules no longer define |
| `test_knowledge_graph`, `test_repository_search_awb` | Package `archive` not in the repository |
| `code_analysis_agent/tests/test_agent.py` | Imports `backend.app...` |

The main code-analysis agent test file therefore does not run at all.

## Skipped

| Test | Reason |
|---|---|
| STP Execution and Jira Closure | Out of scope |
| Help-portal RAG | `RAG` off, no portal access or vector store |
| Load and performance testing | Not part of this phase |
| Live bearer-auth Jira | Jira Cloud uses basic auth |
| Restart during a run | Not executed; state is in memory only |
| Running the demo ASP app (IIS, SQL Server) | Not needed to test the orchestrator; patches were not verified by execution |

## Side effects of this testing

- `backend/logs/` has log files for the probed ticket IDs; `backend/app/attachments/` holds the DUM-2 files. Both are git-ignored.
- `backend/app/agents/Output/` has `LMSC-100724.xlsx` (written by the existing STP test) and `ZZ-AUDIT-PHASE2 mock.xlsx` (mocked run).
- `.playwright-mcp/` was created at the repository root (git-ignored).
- Nothing was written to Jira. Patches went only to temporary copies.
- Ticket and demo-code content was sent to Gemini by the live runs.
