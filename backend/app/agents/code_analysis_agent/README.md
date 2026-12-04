# code_analysis_agent: verified, Copilot-style code analysis

## Supported source scope

- Java
- .NET C#
- PHP
- JavaScript and TypeScript
- React JSX/TSX
- Angular TypeScript
- HTML
- CSS
- XML
- Classic ASP, INC and VBScript

## Install into your project
1. Copy this folder next to your other agent code (e.g. `app/knowlegde_graph/code_analysis_agent/`).
2. In your LangGraph graph, import the node from here:
   `from <your.path>.code_analysis_agent.code_analysis import run_code_analysis`
3. Retire the old files: `repo_builder`, `bm25`, `repo_search`, `function_search`,
   `investigate_engine`, `content_compressor`, `root_cause_*`, old `code_analysis`.
4. `pip install pydantic` plus your provider package (`langchain-openai`, `langchain-google-genai` or `langchain-anthropic`).

## Rebuild the index (REQUIRED: the old artifacts have a different format)
    python -m code_analysis_agent.indexer <path-to-asp-repo> <artifacts-folder>

## Environment
    BASE_ROOT_DIRECTORY=<path-to-current-asp-repo>
    PROJECT_NAME=<optional project name override>
    CODE_ANALYSIS_ARTIFACTS_FOLDER=<optional explicit override>

Artifacts are stored in `<root>/<sanitized-project-name>_artifacts`, where `<root>`
is `CODE_ANALYSIS_ARTIFACTS_FOLDER`, or `<code_analysis_agent>/artifacts` when that
is unset or empty. The per-project subfolder is always added because the indexer
replaces its whole output folder. Changing `BASE_ROOT_DIRECTORY`
therefore automatically switches to that project's index.

    API_PROVIDER=openai|azure|google|anthropic
    <PROVIDER>_API_KEY=...          (or API_KEY)
    LLM_MODEL=<a currently available model name>   (or <PROVIDER>_MODEL; no stale defaults)
    CODE_ANALYSIS_MAX_STEPS=8       (optional)
    CODE_ANALYSIS_PROPOSE_FIX=true  (set false for investigation-only, old behaviour)

## How it works
seed search -> LLM picks a tool (search_code / grep / read_function / read_lines /
find_callers / find_callees / list_includes) -> real code is read -> repeat (<= max steps)
-> final answer, which the program verifies: evidence must come from a range opened
by `read_function`, `read_lines`, or `read_symbol`, snippets are re-read from disk,
and enclosing functions are computed from line ranges. Search and grep matches remain
observation signals, not final evidence. Status/confidence are derived from verified
results and failures are listed in `notes` ("ERROR: ...").

## Tests
    python -m pytest -q    (run from the folder that contains code_analysis_agent/)
