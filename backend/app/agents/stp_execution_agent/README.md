# Workflow STP Execution Agent

This package executes approved STP preparation test cases inside the LangGraph workflow.
It is not a standalone CLI. The workflow node is `run_stp_execution()` in `stp_execution.py`.

## Setup

```powershell
pip install -r backend/requirements.txt
python -m playwright install chromium
```

Set `STP_APPLICATION_URL` to the application under test (the locally served, patched build).
The run navigates only within that host.
For Git-enabled runs, `STP_PREVIEW_READY_URL` can override it; otherwise the local application URL
is reused. The selected URL must use HTTP, localhost or 127.0.0.1, and an explicit port.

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

## Plan contract (works for any application)

The STP plan is the only interface between STP preparation and STP execution, so any web application is handled the same way.

**Test case:** `tc_no`, `description`, `precondition`, `expected_result`, `execution_steps`, optional `requires_setup`.
**Step:** `step` (intent), `expected`, optional `data`, `phase` (`setup` or `test`) and optional `actions`.
A step without `actions`, or whose `actions` fail with `ERROR`, is planned by the LLM on the live page.

**Actions:** `goto`, `click`, `dblclick`, `hover`, `fill`, `select_option`, `check`, `uncheck`, `press`, `wait_for_text`, `wait`,
`assert_text_visible`, `assert_text_absent` (not visible to a user), `assert_url_contains`, `assert_title_contains`,
`assert_element_visible`, `assert_value`, `assert_css`, `assert_dialog_shown`.
Rules that apply to every app:
- Assertions in a step run after its other actions, so check an intermediate state in its own step.
- A selector must match exactly one element, so scope it to the row or item that holds a unique value the test created.
- Native dialogs are accepted automatically (`STP_DIALOG_POLICY=dismiss` cancels them); verify with `assert_dialog_shown`.
- Login is part of the plan: setup steps that use `${APP_USERNAME}` and `${APP_PASSWORD}`. It is never done implicitly.
- Pages are waited on for load and network idle after navigation and after each interaction (`NETWORK_IDLE_TIMEOUT_MS`).

**Outcomes:** `PASS`; `FAIL` (the app behaved differently from the expected result, never re-planned); `ERROR` (the step could
not be carried out: missing or ambiguous element, a failed setup step, LLM unavailable); `SKIPPED` (after an earlier failure).

`tests/test_stp_generic_apps.py` exercises this contract against three unrelated demo apps in `tests/fixtures/stp_apps/`.

## Placeholders and selectors

- Dates: `${TODAY}`, `${YESTERDAY}`, `${TOMORROW}`, `${TODAY_PLUS_N}`, `${TODAY_MINUS_N}` become `YYYY-MM-DD` (local date) at run time.
- Secrets: only `${APP_USERNAME}` and `${APP_PASSWORD}` (plus names in `STP_ALLOWED_ENV`) are expanded.
- Selectors must match exactly one element (`STP_STRICT_SELECTORS`, default true). A selector that matches several is an `ERROR` (`AMBIGUOUS_SELECTOR`) and is re-planned on the live page, instead of testing the first match.
- Results: `FAIL` is a product result and is never re-planned; `ERROR` means the step could not be carried out.

## Reliability behaviour

- **Pre-flight:** before any case runs, the application is opened once. HTTP errors, a blank page, or missing `STP_EXPECTED_TEXT` (comma list, identifies the build) end the run as an environment failure.
- **Unique data:** `${RUN_ID}` in a plan becomes a short id per run; titles that include it never collide with seed data or a repeated run.
- **Entry step:** every case without a `goto` gets a deterministic first step that opens the application.
- **Safe retries:** once a step's clicks/typing ran, a retry only re-checks (assertions); it never repeats them.
- **Blocked vs failed:** an assertion whose selector matches nothing is `ERROR` (`ELEMENT_NOT_FOUND`), never `FAIL`.
- **Reset:** optional `STP_RESET_URL` (+ `STP_RESET_METHOD`) is called before each case to reset server-side data. Browser storage is already fresh per case.
- **Audit:** `execution_input.json` and `execution_report.json` keep the actions (`plan_actions` per step).
- **Priority and gate:** cases carry `priority` (critical/high/medium/low). `exit_criteria` is met when every critical/high case passed and the pass rate reaches `STP_MIN_PASS_RATE` (default 100).
- **Traceability:** `brs`, `use_case`, `vps`, `trs`, `rfc` from the plan appear per case in the JSON and the docx.
- **Retest:** run with `state["stp_rerun_failed"] = True` to re-run only cases that did not pass; earlier passes are kept in the merged JSON report.
- **Live selectors:** STP preparation snapshots `STP_APPLICATION_URL` and gives the model its real ids/names, when reachable.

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
