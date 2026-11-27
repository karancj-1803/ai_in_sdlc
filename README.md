# SDLC Workflow Orchestrator

A React + FastAPI + LangGraph prototype for automating the software development lifecycle from Jira ticket intake to UAT closure. The application simulates an autonomous multi-agent pipeline that ingests a ticket, analyzes requirements, evaluates code impact, generates a patch or test plan, executes validation, and closes the loop in Jira.

## Overview

This project demonstrates an AI-driven SDLC orchestration workflow with the following stages:

1. Jira Ingestion Agent
2. Jira Analysis Agent
3. Code Analysis Agent
4. Code Development Agent
5. Code Review Agent
6. STP Preparation Agent
7. STP Execution Agent
8. Jira Closure Agent

The application is built as a full-stack system:

- Frontend: React + Vite + Tailwind CSS
- Backend: FastAPI
- Orchestration: LangGraph
- Workflow behavior: Human-in-the-loop (HITL) and auto-pilot modes

---

## Product vision

The core idea is to reduce manual SDLC effort by automating the path from Jira issue to release readiness.

The intended flow is:

- User provides a Jira ticket ID
- Jira Ingestion Agent fetches the ticket details
- Jira Analysis Agent interprets the requirement and generates an analysis report
- Code Analysis Agent decides whether a code change is required
- If needed, Code Development Agent creates a patch
- Code Review Agent validates the patch
- STP Preparation Agent creates a Software Test Plan
- STP Execution Agent runs the validation flow
- Jira Closure Agent updates the ticket status and marks execution as ready for UAT

The system also supports two execution modes:

- Step-by-step HITL: pause after each node for manual approval
- Auto-pilot: run continuously, only stopping at the final approval gate

---

## Repository structure

```text
jira-agent-main/
├── archive/                 # Legacy implementation retained for reference
├── backend/
│   ├── app/                 # FastAPI application and agents
│   ├── data/runtime/        # Generated runtime data (ignored by Git)
│   ├── scripts/             # Manual diagnostics and maintenance scripts
│   ├── tests/               # Backend test suite
│   ├── .env.example
│   ├── pyproject.toml
│   └── requirements.txt
├── demo_application/        # Classic ASP demo application
├── docs/                    # Product and repository documentation
├── fixtures/jira/           # Jira issue fixtures
├── frontend/                # React/Vite interface
├── scripts/                 # Repository-level utilities
├── .env.example
├── .gitignore
└── README.md
```

Generated logs, reports, indexes, databases, backups, and crawler data belong in ignored runtime locations and must not be committed.

---

## Backend architecture

### FastAPI server
The main backend application is created in [backend/app/main.py](backend/app/main.py). It:

- creates the FastAPI app
- enables CORS for frontend communication
- includes the SDLC router
- exposes a health endpoint at `/`

### Workflow orchestration
The orchestrator is built in [backend/app/graph/workflow.py](backend/app/graph/workflow.py) using LangGraph.

Workflow behavior:

- Flow starts at Jira Ingestion
- Continues through Jira Analysis and Code Analysis
- Branches after Code Analysis
  - if code change is needed, run Code Development and Code Review
  - always continue with STP Preparation
- Converges at STP Execution
- Ends with Jira Closure

This is implemented as a directed graph with conditional branching and interrupt points for human approval.

### State model
The workflow state is defined in [backend/app/graph/state.py](backend/app/graph/state.py). It tracks:

- ticket metadata
- workflow mode
- approved steps
- logs
- completed steps
- per-node step outputs
- current step
- branch decisions like `needs_code_change`

This keeps each execution session consistent and allows the frontend to render live progress.

### API endpoints
The API surface is defined in [backend/app/api/endpoints.py](backend/app/api/endpoints.py). It provides:

- `POST /api/sdlc/start` to start a workflow with a ticket ID and mode
- `GET /api/sdlc/state/{thread_id}` to read workflow status
- `POST /api/sdlc/step/approve` to advance a paused workflow
- `GET /api/sdlc/nodes` to return static graph metadata for the UI

---

## Agent layer

### 1. Jira Ingestion Agent
File: [backend/app/agents/jira_ingestion.py](backend/app/agents/jira_ingestion.py)

Responsibilities:

- fetches the Jira issue through the Jira REST API
- handles Atlassian Document Format (ADF) descriptions
- extracts key issue metadata
- falls back to a generated synthetic ticket payload if Jira config is missing

This is the integration point for real Jira data.

### 2. Jira Analysis Agent
File: [backend/app/agents/jira_analysis.py](backend/app/agents/jira_analysis.py)

Responsibilities:

- transforms ticket data into a structured analysis report
- identifies functional and non-functional requirements
- highlights edge cases and suggested actions

### 3. Code Analysis Agent
File: [backend/app/agents/code_analysis.py](backend/app/agents/code_analysis.py)

Responsibilities:

- determine whether the issue requires code changes
- identify likely files impacted
- produce a code impact assessment

This node is central to the workflow decision tree.

### 4. Code Development Agent
File: [backend/app/agents/code_development.py](backend/app/agents/code_development.py)

Responsibilities:

- create a code patch summary
- list patch targets and diffs
- produce a development artifact for review

### 5. Code Review Agent
File: [backend/app/agents/code_review.py](backend/app/agents/code_review.py)

Responsibilities:

- validate generated code
- check for basic syntax/lint/security quality
- return pass/fail review feedback

### 6. STP Preparation Agent
File: [backend/app/agents/stp_preparation.py](backend/app/agents/stp_preparation.py)

Responsibilities:

- design a software test plan
- create test cases and expected results
- specify the validation environment

### 7. STP Execution Agent
File: [backend/app/agents/stp_execution.py](backend/app/agents/stp_execution.py)

Responsibilities:

- simulate execution of the test plan
- record pass/fail metrics
- set the approval gate to wait for L3 action

### 8. Jira Closure Agent
File: [backend/app/agents/jira_closure.py](backend/app/agents/jira_closure.py)

Responsibilities:

- generate tickets closure/update notes
- transition issue status toward UAT readiness
- document completion summary

---

## Frontend architecture

### Main app shell
File: [frontend/src/App.jsx](frontend/src/App.jsx)

This file is the user-facing orchestration screen. It includes:

- workflow state management
- node status synchronization with backend state
- start workflow logic
- approve-and-advance workflow logic
- node selection and inspection
- live execution logging integration

### Landing page
File: [frontend/src/components/HeroLanding.jsx](frontend/src/components/HeroLanding.jsx)

This component provides the “launch screen” with:

- ticket ID input
- workflow mode selection
- quick-start UI for demo use
- polished branding for the autonomous SDLC concept

### Header controls
File: [frontend/src/components/HeaderBar.jsx](frontend/src/components/HeaderBar.jsx)

This component provides:

- ticket ID editing
- HITL vs Auto-Pilot toggle
- restart pipeline button
- workflow state display

### Node visualization
File: [frontend/src/components/AgentNodeCard.jsx](frontend/src/components/AgentNodeCard.jsx)

This component renders each workflow node with:

- badge status (pending, running, paused, completed, skipped)
- icon mapping
- conditional branch styling
- node handles for the workflow graph

### Node details panel
File: [frontend/src/components/NodeInspectorSidebar.jsx](frontend/src/components/NodeInspectorSidebar.jsx)

This is a key product feature because it lets the user inspect the artifact generated by each node and optionally modify it before approval.

It contains:

- JSON artifact viewer
- editable artifact mode
- status banner
- approve-and-advance action
- re-run agent button

### Execution log console
File: [frontend/src/components/LiveLogFooter.jsx](frontend/src/components/LiveLogFooter.jsx)

This gives users a live operational console with logs for workflow events, status updates, and agent actions.

---

## Frontend styling and design system

The UI is styled with Tailwind and supports a dark command-center aesthetic.

Relevant styles:

- [frontend/src/index.css](frontend/src/index.css)
- [frontend/src/App.jsx](frontend/src/App.jsx)

The product uses a technical, mission-control visual theme designed to feel like an operations dashboard and workflow console.

---

## Configuration

The backend expects Jira environment variables configured in a `.env` file.

Example values are provided in [backend/.env.example](backend/.env.example):

```bash
JIRA_URL=https://your-domain.atlassian.net
JIRA_EMAIL=your-email@company.com
JIRA_API_TOKEN=your-atlassian-api-token
```

If these values are not set, the system falls back to a synthetic ticket payload so the workflow can still run in demo mode.

---

## Current maturity level

This project is best classified as a product prototype or workflow demo.

### Strengths

- strong product story
- clear workflow decomposition
- working multi-stage orchestration
- polished UI for demo storytelling
- active-state graph with HITL approval points

### Gaps

- agent logic is mostly static/mock rather than true AI-driven behavior
- no real repo integration
- no database or persistent job tracking
- no authentication/authorization
- no production-grade release/deployment integration
- no real end-to-end automated test execution against a target environment

---

## Suggested next steps

1. Integrate real LLM or agent frameworks for each stage
2. Connect to real Jira, GitHub/GitLab, and CI/CD APIs
3. Add persistent workflow storage with jobs and history
4. Add auth/authorization and user roles
5. Replace simulated test execution with actual service validation
6. Add deployment gates and release approval workflows
7. Add observability, telemetry, and run analytics

---

## How to run locally

### Backend

```bash
cd backend
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Then open the frontend in the browser, typically at:

- http://localhost:5173

The frontend is already configured to proxy requests to the backend.

---

## E2E smoke test

A simple end-to-end flow script is included in [backend/test_e2e_flow.py](backend/test_e2e_flow.py). It starts the workflow, advances through the graph, and prints the final state and logs.

---

## Conclusion

This repository is a strong concept demonstration for an autonomous SDLC workflow orchestration system. It transforms a standard ticket-driven engineering lifecycle into a visual, guided, and controllable AI workflow. While the current implementation is a prototype, its architecture and UX are a solid foundation for a real enterprise-grade SDLC copilot product.
