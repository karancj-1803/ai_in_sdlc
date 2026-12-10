# 04 — Testing Prerequisites and Environment Requirements

Environment checked on 2026-12-03. No secret values were recorded.

## Current machine state [verified]

| Item | State |
|---|---|
| OS | Windows 11 |
| Python | 3.14.3 (system and `backend/.venv`). README asks 3.11+; 3.14 compatibility of the full stack is unproven |
| Node / npm | 24.13.0 / 11.6.2 |
| Backend packages | All checked packages installed **except `openpyxl`** |
| Backend import | **Fails** on `openpyxl` |
| `frontend/node_modules` | Absent |
| `react-bug-demo/node_modules` | Absent |
| Ports 8000 / 5173 | Nothing listening |
| `.env` | Present at repository root |
| Code index | Present for `demo_application` (29 files, 67 functions, 92 diagnostics), built 2026-11-29 |
| `logs/`, `attachments/`, `Output/` | Not present, which suggests no completed run from this checkout |
| Qdrant DB, embedding model folder | Not present |

## Configuration state

| Variable | State | Needed for |
|---|---|---|
| `JIRA_AUTH_MODE`, `JIRA_DOMAIN`, `JIRA_EMAIL`, `JIRA_TOKEN` | Set (validity untested) | Ingestion |
| `API_PROVIDER`, `LLM_PROVIDER` | `google` | Analysis, development |
| `GOOGLE_API_KEY` | Set (validity untested) | Analysis, development |
| `GOOGLE_MODEL` | `gemini-3.5-flash-lite` | Same |
| `GROQ_API_KEY` | Set | Only if the provider is switched |
| `CODE_REVIEW_GEMINI_API_KEY` | **Absent** | Code review LLM step |
| `STP_PREPARATION_AGENT_API_KEY` | **Empty** | STP preparation |
| `BASE_ROOT_DIRECTORY` | `...\demo_application` | Code analysis, development |
| `CODE_ANALYSIS_ARTIFACTS_FOLDER` | Set to a path already ending in `demo-app_artifacts` | See risk 12 in report 01 |
| `RAG` | Not set, treated as off | RAG |
| `HELP_PORTAL_*`, `QDRANT_URL` | Empty | RAG only |

## Needed from you before runtime testing

1. **Install approval:** `openpyxl` into `backend/.venv`, and `npm ci` in `frontend`. Both download packages.
2. **Keys:** values for `CODE_REVIEW_GEMINI_API_KEY` and `STP_PREPARATION_AGENT_API_KEY`, added to `.env` by you. They can be the same Google key. Without them, review and STP cannot be evaluated.
3. **Jira test tickets:** IDs of non-production tickets, ideally one per planted bug plus one external-dependency ticket and one invalid ID. The repository has no Jira fixtures.
4. **LLM spend approval:** a full run makes about 4 calls plus up to roughly 9–12 in the code-analysis loop. State any quota or cost limit.
5. **Patch target:** confirm that a disposable copy of `demo_application` may be used, so tracked files are not modified by approvals.
6. **RAG:** in scope or not. It needs help-portal access that is not configured.

## Safety constraints for the testing phases

- Run patch application only against a **copy** of a target repository, by overriding `BASE_ROOT_DIRECTORY`.
- Override `CODE_ANALYSIS_ARTIFACTS_FOLDER` to a temporary location to leave the existing index untouched.
- Use `JIRA_AUTH_MODE=basic` knowing ingestion prints the auth object; in bearer mode do not capture console output into reports.
- Redact logs before quoting them: they contain full ticket content.
- Jira use is read-only by implementation.

## Test targets available

| Target | Planted defects | Notes |
|---|---|---|
| `demo_application/` | DEMO-101 login case, DEMO-102 tax omitted, DEMO-103 SQL injection, DEMO-104 oversell | Running it needs IIS + SQL Server; code-level evaluation does not. README references `includes/config.asp`; the file is `config.inc` |
| `react-bug-demo/` | BUG-001..004 | `BUGS.md` contains the answers. The indexer reads `.js`/`.jsx`, not `.md`, so they will not leak into retrieval, but do not paste the answer blocks into tickets |

## Commands (for the next phase; not yet run unless noted)

```powershell
backend\.venv\Scripts\python.exe -m pip install openpyxl
```

```powershell
npm --prefix frontend ci
```

From `backend/`:

```powershell
.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
```

```powershell
npm --prefix frontend run dev
```

```powershell
.venv\Scripts\python.exe -m pytest -p no:cacheprovider
```

Frontend testing: browser automation against `http://localhost:5173`. API testing: `httpx` (installed) or FastAPI `TestClient`.

## Evaluation method proposed for agents

| Measure | How |
|---|---|
| Correctness | Compare with the documented planted defects and fixes |
| Output quality | Rubric per artifact: schema, grounding, completeness, no invention |
| Time | Wall clock per approve request |
| Tokens | `run_llm_usage`, cross-checked, since some values are estimated |
| Reliability | At least 3 repeats per ticket per LLM agent |
