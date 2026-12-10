# 03 — Complete Application Execution Flow

Derived from the code. Not yet observed at runtime (the backend does not currently import).

## Graph shape

Every agent node has a static edge to `human_approval`. That node raises an interrupt, and on resume chooses the next node with `Command(goto=...)`. There are no LangGraph conditional edges. It also has a static edge to `END`.

```mermaid
flowchart TD
    S([Start]) --> JI[1 Jira Ingestion]
    JI -->|approve| JA[2 Jira Analysis]
    JA -->|approve: external| JC[8 Jira Closure]
    JA -->|approve: application| CA[3 Code Analysis]
    CA -->|approve: change needed| CD[4 Code Development]
    CA -->|approve: no change| SP[6 STP Preparation]
    CD -->|approve: patch applied| CR[5 Code Review]
    CR -->|approve: any verdict| SP
    SP -->|approve| SE[7 STP Execution]
    SE -->|approve| JC
    JC -->|approve, typed 'finished'| E([End])
```

Every arrow is a human approval. A `rejected` decision at any gate goes to End (API only).

## Request sequence

### Start
1. User enters a ticket ID; the UI calls `GET http://localhost:8000/api/v1/{ticket}`.
2. API deletes the old ticket log, creates `thread_id` (UUID), calls `graph.invoke({ticket_id})`.
3. Ingestion runs: clears all attachments, fetches the issue, downloads attachments.
4. `human_approval` interrupts; the state is returned with `thread_id`.
5. UI treats `error` (or empty Jira data with failure logs) as "Ticket not found".

### Approve
1. `POST /api/v1/approve`.
2. Decision normalized from `approval_text`, then `decision`.
3. If the pending stage is `code_development`, the patch is applied to the target repository **before** the graph resumes.
4. Edits are merged into state. For Jira analysis, `issue_scope` and `route` are recomputed from the edited decision.
5. Graph resumes; the next agent runs inside this request; the graph interrupts again.
6. UI replaces its state. While waiting it shows an optimistic "next node running" state.

### Node wrapper (every node)
Log start and input → run → normalize token usage and merge into `run_llm_usage` → log output → return. Exceptions are logged and re-raised.

## Data flow

```
Ticket ID
  -> Jira REST -> jira_raw_data ----------------+--> logs/<ticket>_logs.txt
  -> [LLM] analysis_report, issue_scope, route  |
       (optional: Qdrant help-portal context)   |
  -> index(BASE_ROOT_DIRECTORY) -> [LLM loop + tools] -> code_analysis_report
  -> read target file -> [LLM] patch proposal -> (approve) -> backup + write file
  -> static rules + [LLM] review_feedback
  -> [LLM] stp_plan -> Output/<title>.xlsx -> served at /stp-output
  -> stub execution report
  -> closure summary + token totals
```

## Routing rules

| From | Condition | To |
|---|---|---|
| Ingestion | success | Jira analysis |
| Ingestion | failure (`pending_approval = None`) | interrupt, then End on resume |
| Jira analysis | `issue_scope == external` | Closure |
| Jira analysis | otherwise, including analysis failure | Code analysis |
| Code analysis | `needs_code_change` true | Development |
| Code analysis | false | STP preparation |
| Development | patch present | apply on approve, then Review |
| Development | **failed** | approve returns **409**; run cannot advance |
| Review | any result | STP preparation |
| STP preparation | success | STP execution |
| STP preparation | exception | request fails |
| Closure | approve | End |

## Failure paths to exercise in testing

- Backend restart mid-run: the thread is lost (`MemorySaver`). Behavior of approve on an unknown thread is unknown.
- `approve` without `thread_id` falls back to the ticket ID, which never matches a started thread.
- Unrecognized decision raises `ValueError` (HTTP 500, not 400).
- Agents that return `error` still request approval, so a user can continue past a failed stage.
- Double-click or repeated approval of the same stage.
- Long LLM stages held open in a single HTTP request.

## Offline pipeline: help-portal RAG (manual, optional)

`rag_builder.py` (crawl, needs portal credentials) → `extractor.py` → `chunker.py` → `embeddings.py` → `qdrant.py` → used at runtime by `retriever.py` when `RAG=1`.

As written this chain is not portable: `embeddings.py` and `qdrant.py` hardcode another machine's paths; `qdrant.py` writes to `./qdrant_db` and a fixed collection name while the retriever reads `QDRANT_URL` (a path) and `QDRANT_COLLECTION_NAME`; its logger call has `%s` placeholders without arguments.
