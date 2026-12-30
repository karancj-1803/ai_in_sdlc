# ASP Code Review Agent

A structured Python code-review agent that compares ticket details with before/after Classic ASP-family code.

## Workflow

1. Load a JSON input containing ticket details and one changed code region.
2. Run deterministic ASP, VBScript, JavaScript, XML, XSLT, TypeScript, and Java checks.
3. Skip the LLM when critical static findings already require failure.
4. Send the ticket and before/after code to the configured LLM provider for semantic correctness review.
5. Aggregate the results and save a compact JSON report.

## Installation

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

Set credentials:

```powershell
Copy-Item .env.example .env
# Edit .env and set API_PROVIDER/LLM_PROVIDER plus the matching provider key.
# Example: API_PROVIDER=gemini, GEMINI_API_KEY=..., GEMINI_MODEL=gemini-3.5-flash-lite
```

## Run

```powershell
asp-review examples/sample-input.json
```

Reports are saved in `reports/<ticket-id>_review_report.json`.

## Input modes

The agent supports three selectable input sources:

1. **State mode**: use upstream LangGraph agent state from Jira Analysis, Code Analysis, and Code Development. This is the default workflow mode.
2. **JSON mode**: use an existing review/report JSON containing ticket details and before/after code.
3. **Git mode**: read an existing local repository and derive before/after code from the merge base of a base branch and source branch.

State mode is used automatically by `run_code_review(state)` in the LangGraph workflow. JSON and Git mode remain available for standalone CLI runs. If Git mode is selected in the LangGraph workflow, ticket and analysis context come from workflow state, while changed files and before/after code come from the Git diff. Standalone Git CLI mode continues to accept ticket metadata from `--ticket-json`.

### State mode

The normal LangGraph workflow does not require `--mode` or a standalone input file. It reads:

- `jira_raw_data`
- `analysis_report`
- `code_analysis_report`
- `code_patch`

The approved patch must already be applied. State mode reads the complete patched contents of every file listed in `code_patch`; if the repository root or any source file cannot be resolved and read, the review stops with an error instead of sending only patch hunks.

### JSON mode

```powershell
asp-review --mode json examples/sample-input.json
```

### Git mode

```powershell
asp-review --mode git --repo-path C:\path\to\repository --codebase-folder demo_application --base-branch <MAIN_BRANCH> --source-branch <LOCAL_BRANCH> --ticket-json ticket.json
```

The placeholder names `<MAIN_BRANCH>` and `<LOCAL_BRANCH>` must be replaced with real branch names. Optional ticket JSON supplies summary, description, expected/actual output, affected area, and root-cause metadata. Repository changes remain the source of before/after code.

Git mode also supports environment configuration:

```text
CODE_REVIEW_INPUT_MODE=git
CODE_REVIEW_REPOSITORY_PATH=C:\path\to\repository
CODE_REVIEW_CODEBASE_FOLDER=demo_application
CODE_REVIEW_BASE_BRANCH=<MAIN_BRANCH>
CODE_REVIEW_SOURCE_BRANCH=<LOCAL_BRANCH>
CODE_REVIEW_TICKET_JSON=C:\path\to\ticket.json
```

## Tests

```powershell
python -m pytest -q
```
