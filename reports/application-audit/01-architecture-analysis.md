# 01 — Architecture Analysis

Phase 1: Application Discovery. Date: 2026-12-03. Branch: `feat_make_generic_agent` (HEAD `016274d`).

## How to read this report

| Tag | Meaning |
|---|---|
| **[V]** | Verified by executing a command on this machine |
| **[C]** | Read from the code; not yet exercised at runtime |

Sections without a tag are [C]. Nothing here is a functional test result. No agent has been run. No LLM or Jira call was made.

Companion files: [02 Agent inventory](02-agent-inventory.md) · [03 Execution flow](03-execution-flow.md) · [04 Prerequisites](04-testing-prerequisites.md) · [Audit status](AUDIT_STATUS.md)

## 1. Purpose

Take a Jira ticket ID and drive it through eight SDLC stages with a human approval after each one. The stated requirement is in `docs/Product_Requirement_Document.txt`.

## 2. System layout

```
React 19 + Vite (:5173)
      |  fetch http://localhost:8000
FastAPI (backend/app/main.py)
      |  graph.invoke / Command(resume)
LangGraph StateGraph + MemorySaver (in-process memory)
      |
  8 agent nodes + 1 human_approval node
      |
  Jira REST | LLM providers | local target repo (BASE_ROOT_DIRECTORY) | local files | optional Qdrant
```

| Area | Path | Approx. lines | Notes |
|---|---|---|---|
| API | `backend/app/main.py` | 302 | Entry point, approval handling, patch application |
| Orchestration | `backend/app/graph/` | 400 | State schema, graph, routing, node wrapper |
| Utilities | `backend/app/utils.py` | 255 | Logging, token-usage normalization |
| Agents | `backend/app/agents/` | 6,500 | See report 02 |
| Help-portal RAG | `backend/app/help_portal/` | 2,500 | Crawler, extractor, chunker, embeddings, Qdrant |
| Backend tests | `backend/tests/`, agent-local tests | 2,500 | Partly broken, see §10 |
| Frontend | `frontend/src/` | 2,800 | Single page, no router |
| Demo targets | `demo_application/` (Classic ASP), `react-bug-demo/` (React) | — | Repositories with planted bugs |

## 3. Backend API

| Method | Path | Behavior |
|---|---|---|
| GET | `/` | Static status payload |
| GET | `/api/v1/{ticket_id}` | **Starts a workflow.** Deletes the ticket log, creates a thread ID, runs to the first interrupt |
| POST | `/api/v1/approve` | Resumes a thread. Body: `ticket_id`, `thread_id`, `decision`, `approval_text`, `jira_ingestion_edits`, `jira_analysis_edits`. Applies the code patch when the pending stage is `code_development` |
| GET | `/attachments/*` | Static files downloaded from Jira |
| GET | `/stp-output/*` | Static mount of generated workbooks |
| GET | `/stp-output/{filename}` | Validated download route. Appears **unreachable**: the mount with the same prefix is registered first |
| GET | `/stp-preview/{filename}` | HTML page embedding the Office online viewer with a `127.0.0.1` file URL, which an external viewer cannot fetch. The frontend does not use it |
| GET | `/docs` | FastAPI default |

There is no endpoint to read the state of a thread, list runs, or cancel.

## 4. Frontend

| Component | Role |
|---|---|
| `App.jsx` | All state, node and edge definitions, status derivation, two API calls |
| `HeroLanding` | Ticket ID entry |
| `HeaderBar` | Restart and new-ticket controls |
| `AgentNodeCard` | React Flow node with status badge |
| `NodeInspectorSidebar` | Stage artifact viewer and Approve button |
| `*Metadata.jsx` (6) | Per-stage renderers. Jira ingestion and analysis are editable |
| `LiveLogFooter` | Shows `graphState.logs` (updates only when a request returns; not streamed) |
| `LlmUsageSummary`, `ErrorModal`, `ThemeToggle` | Supporting UI |

Observations:

- No Reject control exists, although the API and README support rejection.
- API URLs are hardcoded (`localhost:8000` in `App.jsx`, `127.0.0.1:8000` in two components). The Vite `/api` proxy is unused.
- STP execution shows a hardcoded "3 of 3 Passed (100% Coverage)" panel. STP execution and closure artifacts render as raw JSON.
- After an approve call, `data.error` is not checked; only the start call detects a failed state.
- The graph draws `code_review → stp_execution`, but the backend routes `code_review → stp_preparation`.
- Status logic is duplicated between `App.jsx` and `NodeInspectorSidebar.jsx`.
- No streaming or polling: each stage is one blocking HTTP request.

## 5. Data stores and database integration

**The application has no database.**

| Store | Content | Lifetime |
|---|---|---|
| LangGraph `MemorySaver` | Workflow state per thread | Lost on backend restart or reload |
| `backend/logs/<ticket>_logs.txt` | Full agent inputs and outputs | Deleted when the same ticket restarts |
| `backend/app/attachments/<ticket>/` | Jira attachments | **All tickets' folders deleted** on every ingestion |
| `backend/app/agents/Output/*.xlsx` | STP workbooks, named from the LLM title | Overwritten on name collision |
| `code_analysis_agent/artifacts/` | JSON code index | Rebuilt when sources change |
| `<target repo>/backup/<ticket>/` | Pre-patch file copies | Permanent |
| Qdrant (embedded, local path) | Help-portal vectors | Optional, `RAG=1` only |

`demo_application/database/*.sql` is the schema of the demo target, not of this application.

## 6. External integrations

| Integration | Used by | Direction |
|---|---|---|
| Jira REST API v2 | Ingestion | Read only. **Closure never writes to Jira** |
| LLM provider via LangChain | Jira analysis, code analysis, code development | Outbound |
| Google `genai` SDK directly | Code review, STP preparation | Outbound, separate API keys |
| Help portal via Playwright | RAG build scripts | Offline, manual |
| Office online viewer | `/stp-preview` | Unused by the UI |
| Google Fonts | Frontend | Outbound |

Source code and ticket text leave the machine to the configured LLM providers.

## 7. AI models

| Consumer | SDK | Model selection | Effective with current `.env` |
|---|---|---|---|
| Jira analysis | LangChain | `<PROVIDER>_MODEL`, default `gemini-1.5-flash` | `gemini-3.5-flash-lite` |
| Code analysis | LangChain | `<PROVIDER>_MODEL` or `LLM_MODEL`, required | `gemini-3.5-flash-lite` |
| Code development | LangChain | `GOOGLE_MODEL`, default `gemini-1.5-flash` | `gemini-3.5-flash-lite` |
| Code review | `google.genai` | `CODE_REVIEW_GEMINI_MODEL`, default `gemini-3.7-flash` | default; **key not set** |
| STP preparation | `google.genai` | **Hardcoded** `gemini-3.5-flash-lite` | hardcoded; **key not set** |
| Help-portal chat bot (CLI) | LangChain | Hardcoded `gemini-3.6-flash` | not in the workflow |
| Embeddings | sentence-transformers | `EMBEDDING_MODEL_URL` | `all-MiniLM-L6-v2` |

Whether each model name is currently served has not been checked.

Provider support is inconsistent: Jira analysis and code development accept `groq`; code analysis does not; review and STP are Gemini only.

## 8. Prompts

| Prompt | Location | Output control |
|---|---|---|
| Jira analysis (system + human) | `agents/jira_analysis.py` `_invoke_llm_analysis` | Structured output into `JiraAnalysisOutput`, fallback to JSON parse |
| Code investigation (ReAct-style) | `code_analysis_agent/agent.py` `SYSTEM_PROMPT` | One JSON object per turn; evidence verified against files actually read |
| Patch generation | `agents/code_development.py` `build_patch_prompt` | `PatchProposal`; exactly one replace |
| Semantic review | `code_review/src/code_review_agent/prompt_builder.py` | JSON, validated by `LLMReviewResult` |
| STP generation | `agents/stp_preparation.py` `generate_stp_data` | JSON MIME type + manual validation |
| RAG chat | `help_portal/chat_bot.py` | Free text |

Prompt-level observations:

- The patch and investigation prompts assume Classic ASP/VBScript. This limits "generic" use.
- The patch prompt reads about a dozen report keys (`summary`, `description`, `expected_behavior`, `symptoms`, `root_cause_analysis`, …) that `CodeAnalysisOutput` does not produce. **Most of those prompt lines will be `null`.**
- The review prompt discards the coding-standards profile and static findings (`del standards_findings, profile`).
- Ticket text and repository content are placed in prompts without injection defenses.

## 9. Tools

Only the code analysis agent uses tools. They are a hand-rolled JSON dispatch (not native model tool calling), implemented in `code_analysis_agent/tools.py`, all read-only:

`search_code`, `grep`, `read_function`, `read_lines`, `find_callers`, `find_callees`, `list_includes`, `workspace_symbols`, `find_definition`, `find_references`, `read_symbol`, `list_entry_points`, `trace_reachability`, `impact`

Retrieval is a local BM25 over functions and files, plus symbol and `SequenceMatcher` chunk scoring.

In the workflow, the only write to a target repository is `CodingAgent.apply_patch` (with its backup), called from the approve endpoint.

## 10. Dependencies

### Python (`backend/requirements.txt`)

| Finding | Evidence |
|---|---|
| `openpyxl` is imported but **not declared and not installed** | [V] `import app.graph.workflow` raises `ModuleNotFoundError` |
| `google-genai` is imported but not declared (present transitively) | [V] installed 3.6.1 |
| `typer` is declared by the review sub-package; no import found | [V] `git grep` |
| `google-generativeai`, `rank-bm25` declared; no import found | [V] `git grep` |
| `python-multipart` declared; no upload endpoint | [C] |
| All requirements are lower bounds only; no lock file | [C] |

### JavaScript

- `frontend`: React 19, Vite 8, Tailwind 4, React Flow, lucide, react-markdown, remark-gfm. Lock file present. `node_modules` not installed [V].
- `react-bug-demo`: every dependency pinned to `latest`.

### Test collection [V]

`pytest --collect-only` from `backend/` stops with **9 collection errors**. The failure is verified; the causes below are verified only where marked.

| File | Cause |
|---|---|
| `test_stp_preparation`, `test_workflow_contract` | `openpyxl` missing (traceback seen for the import chain) |
| `test_knowledge_graph`, `test_repository_search_awb` | [C] Import `archive.old_code_analysis_agent`, which is not in the repository |
| `test_help_portal_embeddings`, `_qdrant`, `_retriever` | [C] Likely: they import names the current modules do not define |
| `test_help_portal_chunker` | Not yet examined |
| `code_analysis_agent/tests/test_agent.py` | [V] Imports `backend.app...`, which does not resolve from `backend/` |

The code-review sub-package collects 10 tests when run from its own folder. No frontend tests exist.

## 11. Preliminary risks found during discovery

Later phases must confirm these at runtime.

### Critical

| # | Finding | Location |
|---|---|---|
| 1 | [V] Backend cannot import its graph, so it cannot start here | `stp_preparation.py:13` |
| 2 | Jira ingestion **prints the auth object and headers**; in bearer mode this writes the token to the console | `jira_ingestion.py:217-219` |
| 3 | STP execution is a stub that always reports 3/3 PASSED | `stp_execution.py` |
| 4 | Jira closure posts nothing and reports success text ("Review: Passed", "STP: Passed") regardless of what happened, including external-scope tickets that skip all of it | `jira_closure.py` |
| 5 | No authentication; CORS `*` with credentials; anyone who can reach the API can start runs and apply patches to the target repository | `main.py` |

### High

| # | Finding |
|---|---|
| 6 | If code development fails, approving returns 409 because there is no patch, and the UI offers no other action: the run is stuck |
| 7 | Code development receives mostly empty context (see §8) |
| 8 | Code review and STP need keys that are empty or absent in `.env`. Review would return `REVIEW_INCOMPLETE`; STP raises and the request fails |
| 9 | A review that fails or does not run does not block the pipeline; approval continues to STP |
| 10 | Starting a workflow is a GET with side effects, including deleting every ticket's attachments |
| 11 | Concurrent users share attachment and log folders; state is in memory only |
| 12 | `CODE_ANALYSIS_ARTIFACTS_FOLDER`: the code appends `<project>_artifacts` to it, but the agent README says an explicit value is used directly. The current value already ends in that suffix, so a run would build a nested second index. If the variable is unset, `Path(None)` raises |
| 13 | Ticket and analysis data are logged in full to disk |

### Maintainability

- `indexer.py` (1,130 lines): `build()` duplicates `_index()`; `load()`, `analyze()` and many `get_*` methods appear to have no callers (to be confirmed).
- `agents/code_review.py` and the folder `agents/code_review/` share a name. [V] The module wins import resolution today.
- LLM factory and API-key lookup are implemented three times; token-usage normalization at least twice.
- `__main__` blocks and constants contain another developer's absolute Windows paths.
- `help_portal/__init__.py` is entirely commented out; `_seed_keywords` imports a package (`app.knowlegde_graph`) that does not exist.
- README and `docs/project_overview.md` mention files that do not exist (`fixtures/jira/`, `backend/scripts/`, `backend/test_e2e_flow.py`).
- Apparently unused: `utils.flatten_json`, `utils.log_rag_results`, `jira_ingestion.get_full_description`, `frontend/src/App.css`, `frontend/src/assets/*`, `frontend/public/icons.svg`.

## 12. Requirement versus implementation

| Requirement (PRD) | Implementation |
|---|---|
| STP preparation runs continuously, in parallel with development, then converges | Sequential only; no parallel branch |
| STP execution runs the plan | Hardcoded result |
| Wait for L3 approval, then send to UAT | Generic approve button; no L3 role, no deployment |
| Jira closure closes the ticket | No Jira write |
| Authentication, database, history not required in v1 | Consistent with the PRD |
