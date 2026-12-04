# ASP Code Review Agent

A structured Python code-review agent that compares ticket details with before/after Classic ASP-family code.

## Workflow

1. Load a JSON input containing ticket details and one changed code region.
2. Run deterministic ASP, VBScript, JavaScript, XML, XSLT, TypeScript, and Java checks.
3. Skip Gemini when critical static findings already require failure.
4. Send the ticket and before/after code to Gemini for semantic correctness review.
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
# Edit .env and set GEMINI_API_KEY and GEMINI_MODEL
# GEMINI_MODEL defaults to gemini-3.5-flash-lite
```

## Run

```powershell
asp-review examples/sample-input.json
```

Reports are saved in `reports/<ticket-id>_review_report.json`.

## Input

The agent accepts the existing nested format and the development-agent flat report format.
Flat fields include ticket ID, summary, description, expected and actual output, affected area,
root-cause details, evidence, fix strategies, risks, `Before_code`, and `Developed_code`.
Acceptance criteria are not required.

See `examples/sample-input.json` for an example.

## Tests

```powershell
python -m pytest -q
```
