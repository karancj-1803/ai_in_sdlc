# 02 — Agent Inventory and Responsibility Mapping

Everything here is from reading the code. **No agent has been executed; none is confirmed functional.** "Type" describes what the implementation is, not how well it works.

## Summary

| # | Agent | Entry point (`backend/app/agents/`) | Type | LLM | Writes outside state | Runtime status |
|---|---|---|---|---|---|---|
| 1 | Jira Ingestion | `jira_ingestion.run_jira_ingestion` | Deterministic API client | No | Attachment files | Untested |
| 2 | Jira Analysis | `jira_analysis.run_jira_analysis` | Single LLM call | Yes | Logs | Untested |
| 3 | Code Analysis | `code_analysis_agent/code_analysis.run_code_analysis` | Multi-step agent loop with tools | Yes | Code index | Untested |
| 4 | Code Development | `code_development.run_code_development` | Single LLM call + validators | Yes | Target file and backup, **on approval** | Untested |
| 5 | Code Review | `code_review.run_code_review` → `code_review/src/code_review_agent` | Static rules + single LLM call | Yes | None in workflow | Untested; key not configured |
| 6 | STP Preparation | `stp_preparation.run_stp_preparation` | Single LLM call + Excel writer | Yes | `.xlsx` | **Cannot import** (`openpyxl`); key not configured |
| 7 | STP Execution | `stp_execution.run_stp_execution` | **Stub** | No | None | Hardcoded output |
| 8 | Jira Closure | `jira_closure.run_jira_closure` | **Stub** | No | None | Hardcoded text |

Of the eight, four to five are LLM-driven, one is an API client and two are placeholders. The UI states "8 specialized AI agents". Only code analysis is agentic in the sense of choosing its own actions.

Not part of the workflow: the human approval node (`graph/workflow.human_approval`), the help-portal RAG chat bot (`help_portal/chat_bot.py`, CLI only), and the standalone review CLI (`asp-review`).

## Responsibility mapping

### 1. Jira Ingestion
- **Reads:** `ticket_id`; env `JIRA_AUTH_MODE`, `JIRA_DOMAIN`, `JIRA_EMAIL`, `JIRA_TOKEN`
- **Produces:** `jira_raw_data` (ID, project, summary, description, status, type, priority, due date, attachments, comments)
- **Next:** `jira_analysis`
- **On failure:** friendly `error`, `jira_raw_data = None`
- **To test:** invalid ID, auth modes, attachment host filtering, large attachments
- **Concerns:** prints credentials; main request has no timeout; deletes all attachment folders first; attachments are never read by any later agent

### 2. Jira Analysis
- **Reads:** `jira_raw_data` Summary and Description only (not comments or attachments); optional RAG documents
- **Produces:** `analysis_report`, `issue_scope`, `route`, `decision_reason`, token usage
- **Next:** `code_analysis` (application) or `jira_closure` (external)
- **On failure:** defaults to the application route with `analysis_report = None`
- **To test:** routing accuracy on external vs. application tickets, schema compliance, hallucination with thin tickets
- **Concerns:** exceptions inside the LLM call are swallowed, so the real cause is lost; the keyword fallback treats "token", "incident" or type "Support" as external; RAG results use `page_name`/`url` and are wired through, but RAG is off

### 3. Code Analysis
- **Reads:** Jira data, formatted analysis context, target repository
- **Produces:** `code_analysis_report` (status, confidence, root cause, evidence, impact, fix proposal), `needs_code_change`
- **Next:** `code_development` if a change is required, else `stp_preparation`
- **Loop:** seed search → up to `CODE_ANALYSIS_MAX_STEPS` (8) tool calls → verified final answer; unverifiable evidence is dropped; status and confidence are recomputed by code
- **On failure:** report with `inconclusive`, no code change; with no LLM, a top-ranked function marked inconclusive
- **To test:** root-cause accuracy against the planted bugs, evidence verification, step budget, token use per run, index build/refresh, behavior on the React target
- **Concerns:** artifact path nesting; indexer prints every file; `call_count` in usage records tool calls, not LLM calls; `grep` hits do not count as reads; prompt describes Classic ASP although many languages are indexed; indexer skip list overrides the broader one in `language_registry`

### 4. Code Development
- **Reads:** `code_analysis_report` (needs `ticket_id`, `likely_files[0].line_range`, `single_problem_file.snippet` and `code_fix_suggestion`), target file
- **Produces:** `code_patch` with diff, status `WAITING_APPROVAL`
- **Apply step:** `main.apply_approved_code_patch` → root containment check → backup → replace
- **Next:** `code_review`
- **To test:** patch correctness, matching and indentation, CRLF and encoding preservation, path traversal, re-approval, failure handling
- **Concerns:** prompt context mostly `null`; only one change in one file; the whitespace-insensitive matcher can splice mid-line; structural check is VBScript only; failure leaves the run stuck

### 5. Code Review
- **Reads:** state from Jira, analysis, code analysis and patch
- **Produces:** `review_feedback` (PASS, PASS_WITH_COMMENTS, FAIL, REVIEW_INCOMPLETE, INSUFFICIENT_INPUT)
- **Next:** `stp_preparation` whatever the verdict
- **Config:** `CODE_REVIEW_GEMINI_API_KEY`, `CODE_REVIEW_GEMINI_MODEL` — **neither is in `.env.example` or `.env`**
- **To test:** static rules (true and false positives), LLM verdict accuracy with deliberately wrong patches, missing-key behavior
- **Concerns:** reviews only the changed snippet; any critical static finding skips the LLM; PARTIAL fixes count as ready for merge

### 6. STP Preparation
- **Reads:** ticket, `analysis_report` (requires reported problem, root cause, recommendation), review summary
- **Produces:** `stp_plan`, workbook from `Template/STP_Template.xlsx`
- **Next:** `stp_execution`
- **Config:** `STP_PREPARATION_AGENT_API_KEY` (empty)
- **On failure:** raises, unlike every other agent, so the HTTP request fails
- **To test:** test-case coverage and quality, workbook correctness, missing analysis fields
- **Concerns:** model hardcoded and usage reports a different env value; error message names the wrong variable; reads `review_feedback.summary` but not the verdict

### 7. STP Execution
- **Behavior:** returns 3 fixed passing tests (`TC-AUTH-01..03`), duration 1420 ms. Ignores `stp_plan`.
- **To test:** confirm stub behavior only

### 8. Jira Closure
- **Behavior:** builds a fixed success comment and aggregates token usage. No Jira call.
- **To test:** token aggregation; text accuracy on the external path

## Data dependencies

| State key | Written by | Read by |
|---|---|---|
| `jira_raw_data` | 1 (and user edits) | 2, 3, 5, 6 |
| `analysis_report`, `issue_scope`, `route` | 2 (and user edits) | routing, 3, 5, 6 |
| `code_analysis_report`, `needs_code_change` | 3 | routing, 4, 5, 6, patch application |
| `code_patch` | 4, approve endpoint | 5 |
| `review_feedback` | 5 | 6 |
| `stp_plan` | 6 | none functionally |
| `stp_execution_report` | 7 | none functionally |
| `run_llm_usage` | node wrapper | 8, UI |
