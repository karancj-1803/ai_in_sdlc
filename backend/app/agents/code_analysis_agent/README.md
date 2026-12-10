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
- Python
- SQL

This list is what the index extracts functions and hints from. The agent can list,
search and read any text file, whatever its language.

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
    CODE_ANALYSIS_MAX_TURNS=30      (optional, model calls per ticket)
    CODE_ANALYSIS_MAX_TOKENS=300000 (optional, total tokens per ticket)
    CODE_ANALYSIS_PROPOSE_FIX=true  (set false for investigation-only, old behaviour)

## How it works
repository overview + ranked search hints -> the model calls tools natively
(list_dir, glob, grep, read_file, search_index, find_callers; several per turn)
-> repeat within the turn and token budget -> submit_findings. The program verifies
it: evidence must come from lines returned by `read_file`, snippets are re-read from
disk, and enclosing functions are computed from line ranges. When history grows too
large the oldest tool results are dropped whole. Failures are listed in `notes`
("ERROR: ...").

Never shown to the model: .gitignore'd files, dependency and build folders, binary,
minified or very large files, and secret-looking names (`.env*`, `*.pem`, `*.key`,
`*secret*`, ...). Secrets written inside ordinary source or config files are not
detected.

## Tests
    python -m pytest -q    (run from the folder that contains code_analysis_agent/)
