# Workflow STP Execution Agent

This package executes approved STP preparation test cases inside the LangGraph workflow.
It is not a standalone CLI. The workflow node is `run_stp_execution()` in `stp_execution.py`.

## Workflow input

The node requires:

- `state.ticket_id`
- `state.stp_plan`
- `STP_APPLICATION_URL` or `APP_BASE_URL` in the application `.env`

The STP plan must contain a non-empty `test_cases` list. Each test case requires `tc_no`, `description`, `expected_result`, and `execution_steps`; `precondition` is optional.

## Workflow output

The node returns:

- `stp_execution_report`
- `step_outputs.stp_execution`
- `completed_steps`
- `pending_approval`
- `approval_next`
- `l3_approval_status`
- `llm_usage`
- `logs`
- `error`

## Execution behavior

For each prepared test case:

1. Convert the STP test case into a browser testcase.
2. Capture the browser page snapshot.
3. Ask the configured LLM to plan Playwright actions.
4. Execute browser actions.
5. Run assertion actions separately.
6. Retry failed steps.
7. Capture screenshots.
8. Generate `Test_Execution_Report.docx` and `execution_report.json`.

Infrastructure or configuration failures terminate the workflow branch. Measured testcase failures complete execution and wait for L3 approval.

## Layout

```text
stp_execution.py   LangGraph node and state contract
conversions.py     STP plan-to-testcase conversion
execution.py       Playwright execution service
models.py          Existing execution dataclasses
agent/             Planner, executor, LLM, and reporter modules
artifacts/         Per-ticket execution artifacts
```

## Configuration

```text
LLM_PROVIDER=gemini
LLM_MODEL=
GEMINI_API_KEY=
STP_APPLICATION_URL=https://application.example
HEADLESS=true
STEP_TIMEOUT_MS=10000
NETWORK_IDLE_TIMEOUT_MS=3000
MAX_RETRIES_PER_STEP=2
LLM_MIN_INTERVAL_SEC=6
VIEWPORT_WIDTH=1366
VIEWPORT_HEIGHT=768
APP_USERNAME=
APP_PASSWORD=
```

Secrets should be represented in testcase data as `${APP_USERNAME}` or `${APP_PASSWORD}`. The executor expands environment placeholders locally and does not send the real values to the LLM.

## Tests

```powershell
cd backend
python -m pytest tests/test_stp_execution.py -q
```
