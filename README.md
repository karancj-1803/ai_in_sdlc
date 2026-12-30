# SDLC Workflow Orchestrator

A full-stack demonstration platform that takes a Jira ticket through an automated, human-assisted software delivery workflow. It combines a React workflow dashboard, a FastAPI API, LangGraph orchestration, Jira integration, repository analysis, code patch proposals, test-plan generation, and guided approval checkpoints.

## What the application does

The application is designed to reduce the repetitive work involved in moving a Jira issue from intake to UAT readiness.

A typical run follows these stages:

1. **Jira Ingestion** - retrieves the issue, description, comments, status, and supported attachments from Jira.
2. **Jira Analysis** - converts the issue into a structured analysis containing scope, requirements, evidence, root-cause ideas, and a recommended route.
3. **Code Analysis** - searches the configured application repository for the likely cause and decides whether a code change is needed.
4. **Code Development** - creates a patch proposal and, after approval, can apply the patch in place to an approved target file.
5. **Code Review** - provides review feedback for the proposed change.
6. **STP Preparation** - generates a Software Test Plan and test cases, including an Excel workbook for STP execution.
7. **STP Execution** - runs the test cases in a browser with Playwright and writes a Word report with screenshots.
8. **Jira Closure** - drafts a short summary (problem, root cause, fix, tests, result). The reviewer adds any notes, approves it and types `finished`; the comment is then posted to the ticket. The ticket moves to `Fixed` (`JIRA_FIXED_STATUS`) only when code was changed, review passed and all tests passed. The Jira account needs permission to add comments and change the status.

The workflow pauses after agent stages for human review. Users can inspect generated artifacts, edit supported Jira analysis or ingestion data, approve a stage or re-run it, and pause or resume the run.

## Routing behavior

The Jira analysis node identifies whether an issue is:

- **application-related** - continues to code analysis and, when required, code development;
- **external** - routes directly to Jira closure.

The code-analysis node decides whether a code change is required. If it is required, the graph runs code development and code review. Otherwise, it routes directly to STP preparation.

## Human-in-the-loop approvals

Workflow execution is checkpoint-based:

- After Jira ingestion
- After Jira analysis
- After code analysis
- After code development
- After code review
- After STP preparation
- After STP execution
- After Jira closure

An approval resumes the workflow. The stage that is waiting can also be re-run, with an optional reason. A failed code review can be sent back to code development, at most three times. A rejection ends the run; it is available through the API, and the UI has no reject button.

Runs can also be paused at any time. If an agent is executing, pausing stops its isolated worker process immediately; resuming continues from the last durable checkpoint and restarts that agent from its beginning. If an approval or retry is pending, it remains pending while paused. An external action that completed just before the worker stopped may be repeated when resumed, so such actions are not automatically rolled back.

Approved code patches are applied only after confirmation and only when the target file is contained within `BASE_ROOT_DIRECTORY`.

## Technology stack

### Backend

- Python 3.11 or newer
- FastAPI
- LangGraph
- Pydantic
- LangChain provider integrations
- Gemini, OpenAI, Azure OpenAI, Anthropic, or Groq models
- Jira REST API
- python-dotenv
- Playwright and Beautiful Soup for optional help-portal crawling
- Sentence Transformers and Qdrant for optional help-portal RAG
- openpyxl and Excel workbook support for STP outputs

### Frontend

- React 19
- Vite 8
- Tailwind CSS 4
- React Flow
- Lucide React
- React Markdown

## Repository layout

```text
ai_in_sdlc/
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI app: middleware, static folders, routers
│   │   ├── api/                    # REST routes, request models, run lifecycle
│   │   ├── core/                   # Environment config, settings store, logging
│   │   ├── workflow/               # LangGraph state and pipeline construction
│   │   ├── runs/                   # Run store, worker processes and events
│   │   ├── services/               # Approval edits, publishing and previews
│   │   ├── llm/                    # Provider selection, retry and token usage
│   │   ├── agents/                 # One package per agent
│   │   └── help_portal/            # Help-portal crawling and RAG components
│   ├── evals/                      # Code analysis evaluation cases
│   ├── tools/                      # Syntax checker used by code development
│   ├── tests/                      # Backend automated tests
│   ├── pyproject.toml
│   └── requirements.txt
├── demo_application/               # Classic ASP application used for demonstrations
├── docs/                           # Product documentation and repository overview
├── frontend/
│   ├── src/features/               # landing, pipeline, inspector, runs, settings
│   ├── src/components/             # Shared dialogs, buttons and panel parts
│   ├── src/hooks/                  # Theme, layout and saved-run state
│   ├── src/workflow/               # Graph nodes, edges and status rules
│   ├── src/utils/                  # Formatting and timing helpers
│   ├── src/App.jsx                 # Main workflow UI
│   └── package.json
├── .env.example                    # Non-sensitive configuration template
├── .gitignore
└── README.md
```

Runtime logs, reports, indexes, databases, backups, crawler output, downloaded attachments, and generated STP files should remain local and must not be committed.

Workflow run metadata, each agent's output, and LangGraph checkpoints are stored in SQLite at `backend/data/run_history.sqlite3` by default. Override the location with `RUN_DATABASE_PATH` in `.env`. The database is local runtime data and is ignored by Git. Pausing at an approval checkpoint takes effect immediately; a pause requested while an agent is running takes effect at the next safe approval checkpoint after that agent finishes. Paused and other incomplete runs appear on the landing page. Resume a paused run there to return to its saved approval or retry checkpoint.

While a run is open, the frontend receives state changes and user-facing agent/retry logs over Server-Sent Events (SSE) at `/api/v1/runs/{run_id}/events` instead of repeatedly polling the run detail endpoint. The initial run load and recovery after a closed stream still use the run detail endpoint. Events are persisted in the same SQLite database so the API can stream updates produced by the isolated workflow worker and replay missed events after reconnecting.

Agent execution logs are also forwarded from the isolated worker to the backend terminal as they are written. They use a shared timestamped format with run ID, ticket ID, agent name, and severity.

The landing page's Settings panel allows local configuration of Jira authentication, RAG, repository analysis, browser/STP, and retry behavior. AI provider, model, and API-key controls are intentionally not exposed there; configure those values directly in `.env`. Settings updates are validated and saved to the ignored repository-root `.env` file. Secret values are write-only in the API and UI (the UI only indicates whether one is configured). Each new run records a safe settings snapshot in SQLite; secret values are excluded, and a resumed run uses the currently configured secrets.

## Prerequisites

Before starting, install:

- Python 3.11 or newer
- Node.js 20.19 or newer (or 22.12 or newer)
- npm
- Git
- Access to Jira, where live Jira integration is required
- An API key for at least one supported LLM provider

Windows PowerShell commands are shown below. They can be adapted for Linux or macOS.

## Initial setup

Clone the repository and open the project directory:

```powershell
cd C:\path\to
git clone https://github.com/karancj-1803/ai_in_sdlc
cd ai_in_sdlc
```

### 1. Configure the backend environment

Copy the environment template into the location used by the application:

```powershell
Copy-Item .env.example .env
```

The backend loads environment variables through `python-dotenv`. Populate `.env` with values appropriate for the Jira instance and selected LLM provider.

Never commit `.env`, API keys, Jira credentials, passwords, generated tokens, or internal hostnames.

### 2. Configure Jira

Jira Cloud using basic authentication:

```dotenv
JIRA_AUTH_MODE=basic
JIRA_DOMAIN=https://your-domain.atlassian.net
JIRA_EMAIL=you@example.com
JIRA_TOKEN=your-jira-api-token
```

Jira Server or Data Center using bearer authentication:

```dotenv
JIRA_AUTH_MODE=bearer
JIRA_DOMAIN=https://jira.example.internal
JIRA_TOKEN=your-bearer-token
JIRA_EMAIL=
```

The Jira domain must be the base URL without a `/rest/api/2/issue/...` suffix.

The ingestion node retrieves REST API issue data and downloads HTTPS attachments only when the attachment host matches the configured Jira domain.

### 3. Configure an LLM provider

Choose one provider and set its matching key:

```dotenv
API_PROVIDER=gemini
LLM_PROVIDER=gemini
LLM_MODEL=gemini-2.0-flash
GEMINI_API_KEY=your-gemini-api-key
```

Agents use centralized primary-model selection: `LLM_MODEL` overrides the model for the
selected provider. If blank, they use that provider's shared `*_MODEL` setting or provider
default. Code Review and STP Preparation remain Gemini-only; they use `LLM_MODEL` when Gemini
is selected and otherwise use `GEMINI_MODEL`.

Supported provider environment variables include:

| Provider | Provider setting | API key variable |
|---|---|---|
| OpenAI | `openai` | `OPENAI_API_KEY` |
| Azure OpenAI | `azure` | `AZURE_OPENAI_API_KEY` |
| Gemini | `gemini` | `GEMINI_API_KEY` |
| Anthropic | `anthropic` | `ANTHROPIC_API_KEY` |
| Groq | `groq` | `GROQ_API_KEY` |

Jira Analysis and Code Development use the shared provider key. Code Analysis uses
`CODE_ANALYSIS_API_KEY` exclusively and does not fall back to a shared key. Set that dedicated
key for the provider selected by `API_PROVIDER`/`LLM_PROVIDER`.
The former `CODE_REVIEW_GEMINI_API_KEY` and `STP_PREPARATION_AGENT_API_KEY` settings are no
longer used; move those credentials to the shared Gemini key if needed.

The shared provider utility handles provider, credential, and primary-model resolution for LLM-backed agents.
Jira Analysis, Code Analysis, Code Development, Jira Closure, and STP Execution use the selected
provider (STP Execution supports Gemini, OpenAI, Azure OpenAI, Anthropic, and Groq). Code Review,
and STP Preparation currently remain Gemini-specific and use the shared Gemini model when
Gemini is selected.

Azure OpenAI also requires:

```dotenv
AZURE_OPENAI_ENDPOINT=https://your-resource.openai.azure.com
AZURE_OPENAI_DEPLOYMENT=your-deployment-name
AZURE_OPENAI_API_VERSION=2024-02-01
```

Code Review and STP Preparation currently use Gemini and the shared Gemini key above.

### 4. Configure repository and code-analysis access

Set the root of the application repository that the code-analysis and patch agents must inspect:

```dotenv
BASE_ROOT_DIRECTORY=C:\path\to\application-repository
CODE_ANALYSIS_ARTIFACTS_FOLDER=
CODE_ANALYSIS_MAX_TURNS=30
CODE_ANALYSIS_PROPOSE_FIX=true
PROJECT_NAME=your-project-name
```

`BASE_ROOT_DIRECTORY` must point to the local source repository containing the code for the Jira issue. For the included demonstration, this can point to `demo_application`:

```dotenv
BASE_ROOT_DIRECTORY=C:\path\to\ai_in_sdlc\demo_application
```

`CODE_ANALYSIS_ARTIFACTS_FOLDER`, `EMBEDDING_MODEL_URL`, and `QDRANT_URL` may be relative to the root of this project (not `BASE_ROOT_DIRECTORY`). The application resolves these paths from that root, regardless of the current working directory. Code-analysis artifacts are stored in a project-specific subfolder under the configured artifacts directory.

Approved patches edit the source files in place. No backup copies are written, so keep the repository under version control to be able to undo a change.

### 5. Configure optional help-portal RAG features

These settings are needed only when using the help-portal crawler or RAG integration:

```dotenv
HELP_PORTAL_BASE_URL=https://help.example.internal
DETAIL_PAGE_URL=https://help.example.internal/detail-page
HELP_PORTAL_USERNAME=your-username
HELP_PORTAL_PASSWORD=your-password
EMBEDDING_MODEL_URL=backend/app/help_portal/model/all-MiniLM-L6-v2
QDRANT_URL=backend/app/help_portal/qdrant_db
QDRANT_COLLECTION_NAME=help_portal_knowledge_with_url
```

The model directory and Qdrant database are local data and are not included in Git. On a new checkout, install/copy the model files into the configured model directory and populate the Qdrant database before using RAG; relative paths locate these files but do not transfer or create their contents. You can use a Sentence Transformers model ID instead of a local model directory if the environment can download it.

Download browser binaries when Playwright is used:

```powershell
cd backend
python -m playwright install chromium
```

## Backend setup

Create and activate a virtual environment:

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Optionally, install the Node syntax checkers that code development uses on patched files (see [backend/tools](backend/tools/README.md)):

```powershell
cd backend/tools
npm install
```

Start the API server:

```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The API has no authentication, so keep it bound to `127.0.0.1`. Browser pages may read responses only from the local UI (`http://localhost:5173` and `http://127.0.0.1:5173`). To serve the UI from another origin, set `CORS_ALLOWED_ORIGINS` to a comma-separated list.

Useful backend URLs:

- API root: <http://127.0.0.1:8000/>
- Swagger UI: <http://127.0.0.1:8000/docs>
- ReDoc: <http://127.0.0.1:8000/redoc>

LangGraph checkpoints and run history are stored in SQLite, so saved runs survive a backend restart. This setup is still intended for local development rather than production use.

## Frontend setup

Open a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>.

The frontend calls the backend at `http://127.0.0.1:8000`. To use another address, set `VITE_API_BASE_URL` in `frontend/.env`.

To produce a frontend build:

```powershell
npm run build
npm run preview
```

## Running the application

1. Start the backend.
2. Start the frontend.
3. Open the React application.
4. Enter a valid Jira ticket ID, from the configured Jira instance.
5. Start the workflow.
6. Inspect each paused stage in the node sidebar.
7. Edit supported Jira ingestion or analysis fields when needed.
8. Approve each stage to advance the workflow, or re-run it. After a failed code review, request rework.
9. Download or preview generated STP Excel files when available.

The workflow may stop with an error if required Jira or provider credentials are missing.

## REST API

### Start a workflow

```http
POST /api/v1/start/{ticket_id}
GET /api/v1/{ticket_id}
```

`POST` returns as soon as the run starts, and progress arrives on the run's event stream; the UI uses it. `GET` waits until the first stage is ready.

Example:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/DEMO-101"
```

The response includes the ticket ID, LangGraph thread ID, workflow state, step outputs, and pending approval information.

### Approve or reject a workflow stage

```http
POST /api/v1/approve
Content-Type: application/json
```

Example:

```json
{
  "ticket_id": "DEMO-101",
  "thread_id": "your-thread-id",
  "decision": "approved",
  "approval_text": null,
  "jira_ingestion_edits": null,
  "jira_analysis_edits": null,
  "jira_closure_notes": null
}
```

Supported decisions are `approved`, `approve`, `rejected`, `reject`, and `rework` (only after a failed code review).

### Re-run a workflow stage

```http
POST /api/v1/rerun
Content-Type: application/json
```

```json
{
  "ticket_id": "DEMO-101",
  "thread_id": "your-thread-id",
  "rerun_reason": "Optional: what to do differently"
}
```

### STP preview and download

```text
GET /stp-output/{filename}
GET /stp-preview/{filename}
GET /stp-preview-data/{filename}
```

STP filename access is restricted to generated `.xlsx` files located in the configured STP output directory.

## Demo application

The `demo_application/` directory contains a Classic ASP application and SQL scripts. It provides a realistic local target for code analysis and patch demonstrations.

Database setup:

- Create a SQL Server database named `DemoClassicAsp`.
- Execute `demo_application/database/schema.sql`.
- Execute `demo_application/database/seed.sql`.
- Update `demo_application/includes/config.inc` if SQL Server Express is not running on `localhost\SQLEXPRESS` or Windows authentication is unavailable.

The demo application is a separate test target and is not required to run the FastAPI or React interface.

## Testing

Run backend tests from the `backend` directory:

```powershell
cd backend
pytest
```

Run the lint and frontend build checks:

```powershell
cd frontend
npm run lint
npm run build
```

Tests cover workflow contracts, Jira ingestion, Jira analysis, code analysis and development, STP preparation, help-portal components, and repository search behavior.

## Generated files and cleanup

Generated runtime paths may include:

- `backend/logs/`
- `backend/data/` (SQLite run history)
- `backend/app/attachments/`
- `backend/app/agents/Output/`
- `backend/app/help_portal/output/`
- `backend/app/help_portal/qdrant_db/`
- `backend/app/help_portal/crawler_logs.txt`
- `backend/app/agents/code_analysis_agent/artifacts/`
- `backend/app/agents/stp_execution_agent/artifacts/` (execution reports and screenshots)

Review these directories before publishing artifacts. STP workbooks and Jira logs can contain issue descriptions, internal hostnames, ticket identifiers, test details, or downloaded documents.

## Security recommendations

- Store credentials only in ignored environment files or a secret manager.
- Restrict CORS and add authentication before exposing the API outside a trusted development network.
- Rotate any API key or Jira token that may have been committed or shared.
- Restrict network access to Jira, LLM providers, Qdrant, and help portals.
- Review code patches and generated test artifacts before applying or publishing them.
- Keep runtime data outside version control.

## Troubleshooting

### The backend cannot read environment values

Confirm that `.env` is in the repository root or that the variables are set in the current process. Restart the backend after changing environment variables.

### Jira authentication fails

Check:

- `JIRA_AUTH_MODE` is `basic` or `bearer`.
- Jira Cloud uses `JIRA_EMAIL` plus `JIRA_TOKEN`.
- Jira Server/Data Center uses `JIRA_TOKEN` with bearer authentication.
- `JIRA_DOMAIN` is the exact base URL.
- The account can access the requested issue and attachments.

### No LLM response is produced

Verify:

- `API_PROVIDER` and `LLM_PROVIDER` match.
- The matching API key variable is populated.
- `LLM_MODEL` is valid for the provider.
- Code Analysis has `CODE_ANALYSIS_API_KEY` set; other agents use the matching shared provider key.
- Code Review and STP Preparation have the shared Gemini key configured.

### Code analysis cannot find the repository

Verify `BASE_ROOT_DIRECTORY` is an absolute path and points to the repository or application directory that should be inspected.

### The frontend cannot reach the backend

Verify that:

- FastAPI is running on port `8000`.
- Vite is running on port `5173`.
- Browser requests are not blocked by firewall or proxy settings.

### An attachment is not downloaded

Only HTTPS URLs with a host matching `JIRA_DOMAIN` are allowed. Confirm the Jira attachment metadata contains a supported HTTPS URL and the Jira account can access it.

## Further documentation

- [Project overview](docs/project_overview.md)
- [Product requirements](docs/Product_Requirement_Document.txt)
- [Learning path for the code base](docs/LEARNING_PATH.md)
- [Backend configuration example](.env.example)
