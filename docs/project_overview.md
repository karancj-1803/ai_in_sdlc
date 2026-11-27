# Project Overview: SDLC Workflow Orchestrator

## 1. Project purpose

This project is a prototype of an AI-driven software delivery workflow. Its main idea is to automate the software development lifecycle from a Jira ticket to release readiness using a multi-agent orchestration pattern.

In simple terms, the application tries to do the following:

- read a Jira issue,
- understand what the business requirement is,
- decide whether code change is needed,
- create a patch if required,
- review the patch,
- prepare and run a test plan,
- close the workflow and mark the ticket ready for UAT.

This is more than a normal CRUD app. It is a workflow automation system that combines:

- FastAPI backend,
- LangGraph orchestration,
- Jira API integration,
- React frontend,
- human approval checkpoints.

---

## 2. High-level architecture

The project has two main layers:

### Backend
The backend is under the `backend/` folder. It is responsible for:

- exposing REST APIs,
- orchestrating the workflow,
- retrieving Jira issue data,
- managing state,
- running the agent logic in sequence.

Key backend files:

- `backend/app/main.py` — FastAPI server and main entry point
- `backend/app/graph/state.py` — shared workflow state structure
- `backend/app/graph/workflow.py` — graph/flow orchestration logic
- `backend/app/agents/` — individual agent implementations
- `backend/app/utils.py` — utility helpers

### Frontend
The frontend is under the `frontend/` folder. It is responsible for:

- taking the ticket ID from the user,
- starting the workflow,
- showing the node graph visually,
- rendering live logs,
- showing inspection details for each node,
- approving a paused step when Human-in-the-Loop mode is active.

Key frontend files:

- `frontend/src/App.jsx` — main orchestration screen
- `frontend/src/components/` — UI components such as landing page, header, node cards, sidebar, log area

---

## 3. Core technology stack

This project uses the following stack:

- Python 3
- FastAPI for the API layer
- LangGraph for workflow orchestration
- Jira REST API for live ticket retrieval
- React for the UI
- Vite for frontend tooling
- React Flow for node/graph visualization
- dotenv for environment variables

---

## 4. Workflow design and business flow

The designed lifecycle is as follows:

1. Jira Ingestion Agent
   - fetch ticket details from Jira,
   - access summary, description, status, attachments, comments.

2. Jira Analysis Agent
   - interpret requirements,
   - identify problem context and edge cases,
   - create a human-readable analysis report.

3. Code Analysis Agent
   - determine whether a code change is required,
   - identify impacted files,
   - set the `needs_code_change` decision.

4. Conditional code path
   - if code change is required, proceed to Code Development and Code Review.
   - if no code change is required, skip directly to STP preparation.

5. Code Development Agent
   - generate patch details and proposed file edits.

6. Code Review Agent
   - perform validation and pass/fail checks.

7. STP Preparation Agent
   - generate a Software Test Plan (STP),
   - define test cases and expected results.

8. STP Execution Agent
   - simulate/execute validation,
   - track pass/fail results,
   - wait for L3 approval before final closure.

9. Jira Closure Agent
   - close the ticket or move it toward UAT readiness,
   - produce closure summary.

This is the intended end-to-end environment automation model.

---

## 5. Actual backend implementation details

### 5.1 FastAPI server
The main application is created in `backend/app/main.py`.

Important features:

- creates a FastAPI app named `app`
- enables cross-origin access so the React frontend can call it,
- exposes a root health endpoint at `/`,
- defines a workflow trigger endpoint at `/api/v1/{ticket_id}`,
- defines an approval endpoint at `/api/v1/approve`.

The server also uses `langgraph.types.Command` to pass workflow control signals between nodes.

#### API endpoints exposed right now

- `GET /`
  - health check of the system,
  - returns a JSON object with status and version.

- `GET /api/v1/{ticket_id}`
  - starts the workflow for a given ticket ID,
  - creates a state object and invokes the graph.

- `POST /api/v1/approve`
  - resumes the workflow after an approval pause,
  - accepts JSON like:
    - `ticket_id`
    - `decision` = `approved` or `reject`

### 5.2 Workflow orchestration
The graph is created in `backend/app/graph/workflow.py` using `StateGraph` from LangGraph.

Important characteristics:

- it builds a workflow using a typed state object,
- it includes a `human_approval` node for Human-in-the-Loop control,
- it uses `interrupt()` to pause the workflow at approval points,
- it supports continue/resume patterns using `Command(...)`.

The workflow is conceptually built around these nodes:

- `jira_ingestion`
- `jira_analysis`
- `code_analysis`
- `code_development`
- `code_review`
- `stp_preparation`
- `stp_execution`
- `jira_closure`

### 5.3 State management
The state model is defined in `backend/app/graph/state.py`.

The state captures:

- `ticket_id`
- `hitl_mode`
- `hitl_approved_steps`
- `jira_raw_data`
- `analysis_report`
- `code_analysis_report`
- `needs_code_change`
- `code_patch`
- `review_feedback`
- `stp_plan`
- `stp_execution_report`
- `l3_approval_status`
- `jira_closure_status`
- `logs`
- `completed_steps`
- `step_outputs`
- `current_step`
- `pending_approval`
- `human_decision`
- `approval_next`
- `error`

This structure is critical because it keeps all workflow execution details in one place and allows the frontend to draw live status and show node output artifacts.

### 5.4 Real implementation status
This project is a prototype and not a fully completed production-grade workflow.

Important reality check:

- The graph file currently contains many nodes commented out.
- In the active workflow, only `jira_ingestion` and `jira_analysis` are wired in.
- The `human_approval` node is used as the pause/resume gate.
- The rest of the SDLC pipeline is structured for future expansion but is not currently fully connected in the active runtime graph.

So the workflow is partially operational and partially simulated.

---

## 6. Agent-by-agent explanation

### 6.1 Jira Ingestion Agent (`backend/app/agents/jira_ingestion.py`)
This is the integration layer to Jira.

Main responsibilities:

- reads environment variables such as `JIRA_EMAIL`, `JIRA_TOKEN`, and `JIRA_DOMAIN`,
- calls the Jira REST API for a specific issue ID,
- extracts fields like summary, status, description, comments, and attachments,
- saves attachments to the local `backend/app/attachments` folder,
- writes flattened issue data to `parameters.txt` for debugging/inspection.

Safety logic included:

- validates attachment URLs,
- sanitizes filenames,
- restricts downloaded files to safe paths.

This is one of the most important modules because it is the real data acquisition stage.

### 6.2 Jira Analysis Agent (`backend/app/agents/jira_analysis.py`)
This agent uses the Jira payload and transforms it into a structured analysis summary.

It is designed to:

- analyze requirements,
- identify edge cases,
- understand the ticket better before deciding on a code change.

In the current implementation, it still follows the Jira retrieval flow and prepares analysis output fields such as `analysis_report`.

### 6.3 Code Analysis Agent (`backend/app/agents/code_analysis.py`)
This module simulates the decision gate for whether the ticket requires implementation work.

It returns:

- `needs_code_change`
- impacted file names
- impact assessment text
- proposed changes

The idea is to decide whether the issue is a code fix or just a requirement/documentation review.

### 6.4 Code Development Agent (`backend/app/agents/code_development.py`)
This module creates a synthetic patch summary.

It is a demo patch generator, not a real code mutator, and produces objects like:

- file paths,
- diff snippets,
- summary of changes.

This is important because the system demonstrates the review workflow even without actually writing code to the repository.

### 6.5 Code Review Agent (`backend/app/agents/code_review.py`)
This agent performs static/demo validation feedback.

It produces results like:

- pass/fail status,
- security audit rating,
- syntax and lint review,
- reviewer comments.

This validates the quality of the reasoning or patch before moving to test plan creation.

### 6.6 STP Preparation Agent (`backend/app/agents/stp_preparation.py`)
This module generates a Software Test Plan.

It includes:

- plan version,
- test case IDs,
- procedures,
- expected results,
- test environment.

The goal is to define the validation strategy before execution.

### 6.7 STP Execution Agent (`backend/app/agents/stp_execution.py`)
This module simulates the execution of the test plan.

It returns:

- total tests,
- passed tests,
- failed tests,
- duration,
- per-test status,
- overall status.

The utility is to represent a formal verification phase before final closure.

### 6.8 Jira Closure Agent (`backend/app/agents/jira_closure.py`)
This final node builds the closure summary and final status message.

It tracks:

- ticket ID,
- new status,
- closure/comment text,
- time of closure.

This represents the final handoff to UAT or closure stage.

---

## 7. Utility and support files

### `backend/app/utils.py`
This file has a helper named `flatten_json`. It converts nested JSON objects into flattened key-value pairs.

This helps with:

- debugging,
- writing logs,
- storing normalized metadata in `parameters.txt`.

### `backend/parameters.txt`
This file appears to store the flattened ticket metadata from Jira. It acts as a debug/inspection artifact.

### `backend/test_e2e_flow.py`
This file is an end-to-end test script for the workflow. It tries to simulate a full workflow run by calling the backend routes using `urllib.request`.

It demonstrates the expected flow:

- start workflow,
- read next node,
- approve each step,
- finish the pipeline.

This file shows the intended end-to-end pattern but does not match the exact current runtime route names in the backend exactly.

---

## 8. Frontend overview

### Main React app
`frontend/src/App.jsx` is the core UI file. It manages:

- workflow start,
- workflow approval,
- graph state sync,
- selected node inspection,
- live logs,
- running status updates.

Important UI functionality:

- starts workflow when user enters ticket ID,
- sets initial node states,
- calls backend endpoint `/api/v1/{ticket_id}`,
- updates node colors/status depending on graph state,
- displays the flow graph visually in a React Flow canvas,
- renders a right-side node inspector panel,
- shows a live log footer console.

### UI components
The frontend is built using modular components:

- `HeroLanding.jsx` — landing screen where the workflow can be started
- `HeaderBar.jsx` — top controls for ticket ID and workflow control
- `AgentNodeCard.jsx` — node card UI for each workflow step
- `NodeInspectorSidebar.jsx` — detailed view for the selected node and approval button
- `LiveLogFooter.jsx` — activity log display
- `JiraIngestionMetadata.jsx` — specialized display for Jira metadata

The UI is designed to look like a node-based orchestration dashboard, similar to workflow automation tools.

---

## 9. Human-in-the-loop behavior

One of the major features of the project is the Human-in-the-Loop design.

The application pauses at approval points by using `interrupt()`. The workflow is designed to:

- ask the user for approval before moving forward,
- send the output artifact of the current node,
- wait for `approved` or `reject` decision,
- continue or stop the pipeline based on response.

This is implemented in the `human_approval` function in `workflow.py`.

This is important in enterprise automation because it allows a human to validate AI-produced decisions, instead of blindly continuing.

---

## 10. Configuration and environment

The project expects Jira-related environment variables as part of runtime configuration.

Examples are stored in:

- `backend/.env.example`
- `backend/.env`

Typical variables include:

- `JIRA_EMAIL`
- `JIRA_TOKEN`
- `JIRA_DOMAIN`

This project uses `.env` values so the backend can authenticate to the Jira instance and call the issue API.

---

## 11. Current project maturity and design message

This repository is best described as a workflow prototype and a demonstration platform.

What is strong:

- good separation between agents, graph, and state,
- clear orchestration style,
- visual dashboard for process visibility,
- real Jira integration for issue ingestion,
- human approval workflow design,
- extensible multi-agent structure.

What is still partial or simulated:

- not all agents are connected in the active runtime graph,
- patch generation is simulated rather than real code editing,
- test execution is a mock-style result object,
- workflow acts like a demo pipeline rather than a full autonomous software engineering system.

So the project is conceptually excellent for enterprise AI automation experimentation, but still in an early-to-mid implementation stage.

---

## 12. Summary for a fresher

If you look at the whole project simply:

- The frontend is the dashboard.
- The backend is the engine.
- LangGraph is the orchestrator.
- Each agent is a step in the lifecycle.
- Jira is the source of truth for the issue.
- The system tries to automate a ticket from analysis to final closure.
- Human approval acts as the checkpoint before moving ahead.

This project is a good example of how AI and workflow automation can be combined to reduce manual work in software delivery pipelines.

---

## 13. Final takeaway

This project demonstrates a practical architecture for AI-powered SDLC automation:

- issue intake,
- requirement analysis,
- code impact assessment,
- patch workflow,
- validation,
- L3 approval,
- closure to UAT.

Even though the implementation is partially simulated and not fully connected in runtime, it is an excellent reference for understanding how multi-agent workflow systems, state management, and human approval mechanisms can be designed in a real-world engineering environment.
