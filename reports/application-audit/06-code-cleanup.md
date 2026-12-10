# 06 — Codebase Cleanup Analysis

Phase 4, 2026-12-04, commit `016274d`. Companion: [07-code-optimization.md](07-code-optimization.md).
STP Execution and Jira Closure files are excluded (owner's instruction). **Nothing was deleted or modified.**

## Method

| Check | How |
|---|---|
| Python imports and definitions | AST scan of all tracked `.py` files, then text search for each candidate name |
| Dynamic use | Searched for `getattr` / `importlib` dispatch. Tool methods (`tools._*`), pydantic validators and route handlers look unused to a scan but are **in use**; they are not listed |
| Safe removal | Removed the definitions in C-01 to C-04 from a **scratch copy**, then compared index output and test results |
| Frontend | `oxlint`, import search |
| Packages | `git grep` for imports, installed-package metadata in `backend/.venv` |

Search cannot see callers outside this repository.

### Removal experiment

| Measure | Before | After |
|---|---|---|
| Lines removed | – | 513 (437 in `indexer.py`) |
| Index output hash, `demo_application` | `435afaa77bf58d66` | identical |
| Index output hash, `react-bug-demo` | `ec5e35b007af8c39` | identical |
| `tests` + code-analysis agent tests | 85 passed, 6 failed, 6 import errors | identical counts |
| Code-review package tests | 10 passed | 10 passed |

The hash excludes build metadata. This does not exercise live LLM runs.

## Confidence levels

- **A** — no caller found and covered by the removal experiment
- **B** — no caller found by search; not removed experimentally
- **C** — standalone or manual entry point; the owner must decide
- **Keep** — looks removable but is not

## 1. Dead code

| ID | Path | Evidence | Reason | Risk | Proposal | Level |
|---|---|---|---|---|---|---|
| C-01 | `backend/app/agents/code_analysis_agent/indexer.py`, `get_*` methods (about lines 703–1083) | Names occur only at their definitions. One test mentions `get_function_callers`, but it targets a missing `archive` package | `_count`, `_by_file`, `_by_pattern` variants with no caller | Low | Delete the block | A |
| C-02 | Same file: `load`, `analyze`, `index`, `_process`, `_index` | No external caller; `build()` repeats the work of `_index`. `load()` reads `functions.json`, but `save()` writes `function_index.json`, so it could not work | Leftover earlier design; two copies of the indexing logic invite drift | Low | Delete; `RepoIndex.load` is the real loader. With C-01 the file goes from 1,130 to about 690 lines | A |
| C-03 | `backend/app/agents/code_development.py`: `CodePatchOutput`, `validate_vbscript_structure`, `generate_report` | Definition only | Unused | Low | Delete | A |
| C-04 | `backend/app/utils.py`: `flatten_json`, `log_rag_results`; `agents/jira_ingestion.py`: `get_full_description`; `agents/stp_preparation.py`: `load_input_data` | Definition only (recursion aside) | Unused | Low | Delete | A |
| C-05 | `agents/code_development.py` `__main__` block (line 884 to end, about 130 lines); `code_analysis_agent/code_analysis.py` line 533 to end | Hardcoded local Windows paths and sample ticket text; writes result files | Debug harness inside production modules; sample text reads like real incident data | Low for the app; loses a manual runner | Delete, or move to `scripts/` with synthetic data. Check whether the sample text may stay in git history | B |
| C-06 | `agents/stp_preparation.py`: `confirm_gemini_submission`, parameter `approval_callback` | `generate_workbook` never calls the callback | Suggests a consent step that does not happen | Low; changes a signature | Remove both. If consent is wanted, add it at the approval gate | B |
| C-07 | `agents/stp_preparation.py` `_generate_stp_plan` non-tuple branch; `written_by` default | `with_usage=True` always returns a tuple; the default is a personal name that the only caller overrides | Unreachable branch; personal data in a default | Low | Remove the branch; use a neutral default | B |
| C-08 | `help_portal/crawler.py` `_extract_main_content_html`; `help_portal/extractor.py` `extract_help_pages_from_urls` | No production caller. A test calls the first as a method, which does not exist, and fails | Orphaned | Low to medium: RAG scripts were not run | Delete with the stale test, after the RAG decision (C-20) | B |
| C-09 | `help_portal/__init__.py` | All 77 lines are comments or blank | No effect | None | Keep an empty file (package marker) | B |
| C-10 | `code_analysis_agent/code_analysis.py` `_seed_keywords` | Imports `app.knowlegde_graph`, which does not exist. Always returns `[]` and logs the failure | Dead integration | Low: same behavior without it | Remove the function and the `seed_keywords` argument at the call site | B |
| C-11 | `backend/app/main.py`: imports `AgentState`, `run_jira_analysis`; list `WORKFLOW_ORDER` | Never used in the file | Noise | None | Delete | B |
| C-12 | Unused imports: `stp_preparation.py` `argparse`; `extractor.py` `Iterator`; `analysis_model.py` `Tuple`; `llm.py` `Optional`; `static_analyzer.py` `json` | AST scan | Noise | None | Delete; add `ruff` rule F401 | B |
| C-13 | `graph/state.py`: `hitl_approved_steps`, `branch_status`, `approval_queue`, `l3_feedback` | Declared; no read or write elsewhere | Leftover parallel-branch design | Low | Delete. `merge_approval_queue` is also used by `next_nodes`, so keep the function | B |
| C-14 | `graph/workflow.py` `build_sdlc_graph(interrupt_nodes=None)` | Parameter unused in the body | Misleading | Low | Remove the parameter | B |
| C-15 | `agents/code_development.py` `generate_patch` | Takes seven arguments and immediately `del`s six | Signature suggests context that is ignored | Low; check test mocks | Pass `patch_prompt` only | B |

`print` debugging also remains: `llm.py` (`llm found`), `indexer.py` (one line per file; 57 lines of output for the demo build) and `jira_analysis.py`'s error path. Replace with logging.

## 2. Unused and potentially unused files

| ID | Path | Evidence | Reason | Risk | Proposal | Level |
|---|---|---|---|---|---|---|
| C-16 | `frontend/src/App.css` | Empty, not imported | Template leftover | None | Delete | B |
| C-17 | `frontend/src/assets/hero.png`, `react.svg`, `vite.svg`; `frontend/public/icons.svg` | No reference in `frontend`, README or docs | Unused assets, about 31 kB | Low: files in `public/` can be linked from outside | Delete | B |
| C-18 | `backend/tests/test_knowledge_graph.py`, `test_repository_search_awb.py` | Import `archive.…`, which is not in this checkout (`archive/` is git-ignored) | Cannot run here | Loses intent if `archive` exists elsewhere | Delete or rewrite against the current index | B |
| C-19 | `backend/app/help_portal/test_qdrant.py` | Manual script inside the app package; hardcoded paths on another machine; outside `testpaths` | Not a test of this checkout | Low | Delete or move to `scripts/` | C |
| C-20 | `backend/app/help_portal/` (`crawler`, `extractor`, `chunker`, `embeddings`, `qdrant`, `rag_builder`, `chat_bot`) | The app imports only `retriever`, and only when `RAG=1` (off) | Offline, optional pipeline with hardcoded paths | **Medium: may be a planned feature** | Decide: keep as an isolated optional package with its own requirements, or remove with its tests | C |
| C-21 | `code_review/src/code_review_agent/cli.py`, `report_writer.py`; `code_review/scripts/gemini_healthcheck.py` | Used only by the `asp-review` command or by hand; package not installed in the venv | Not part of the workflow | Low to medium | Keep if the CLI is used; otherwise remove | C |
| C-22 | `frontend/README.md` | Short generic text | Low value | None | Replace or delete | C |

### Keep

| Path | Why |
|---|---|
| `frontend/public/favicon.svg` | Referenced by `index.html` |
| `code_review/standards/classic-asp-team.json` | Read at runtime (its content is then discarded, see 07 O-09) |
| `agents/Template/STP_Template.xlsx` | Runtime template |
| `demo_application/`, `react-bug-demo/` | Test targets used by this audit |
| `code_analysis_agent/__init__.py` re-exports | Public package surface |
| `code_analysis_agent/tests/test_agent.py` | **Correction to earlier reports:** it can run. With the repository root also on `PYTHONPATH`, its 24 tests pass. Only the `backend.app…` import prefix breaks the default run |

Local runtime output (`backend/logs/`, `attachments/`, `agents/Output/`, `.playwright-mcp/`, `artifacts/`) is git-ignored and is not repository clutter. Some came from audit testing.

## 3. Duplicate code

| ID | Paths | Evidence | Reason | Risk | Proposal |
|---|---|---|---|---|---|
| C-23 | `jira_analysis.py` `_get_api_key`, `_build_langchain_model`; `code_development.py` same names; `code_analysis_agent/llm.py` | Three model factories | They differ: temperature 0.2 / 0.1 / 0.1; model default `gemini-1.5-flash` in two, required in one; no `groq` in `llm.py` | **Medium: merging changes behavior unless these stay configurable** | One factory based on `llm.py`, temperature as an argument; decide `groq` and defaults explicitly |
| C-24 | `utils.normalize_llm_usage`; `jira_analysis.extract_llm_usage` (122 lines); `agent._add_usage` | Three token-metadata parsers | Same job | Medium: usage numbers must stay equal | Use `normalize_llm_usage`; keep estimation in the agent. Add tests with recorded metadata first |
| C-25 | `indexer.py`, `artifact_manager.py`, `code_analysis.py`: `_project_name` | Three versions; `code_analysis`'s treats generic folder names (`src`, `app`, …) specially, the other two shown do not | Can compute different folder names for one repository | Medium: changes artifact paths | One shared function |
| C-26 | `static_analyzer.py` and `orchestrator.py` `_deduplicate` | Identical bodies | Duplicate | None | One helper |
| C-27 | `code_development.py` `apply_changes_for_preview`, `apply_patch` | Same replace loop twice | Preview and applied result can drift | Low | `apply_patch` calls the preview function, then writes |
| C-28 | `code_review.py` and `code_analysis.py` `_as_dict`; `_first`, `_first_text`, `_first_present` | Same helpers under different names | Duplicate | Low | Shared module |
| C-29 | Six frontend `*Metadata.jsx` files | `formatText` defined 6 times, `normalizeList` 4, `Section` / `Detail` / `DetailRow` 3 each | Copy-paste; already differ (empty arrays do not render alike) | Low; check empty values | `components/shared/` |
| C-30 | `App.jsx` `INITIAL_EDGES`, `getRouteAwareEdges` | Nine edges written out twice | Every graph fix is needed twice (see the wrong Review edge, Phase 2 U08) | Low | One edge list plus an `isActive` rule |
| C-31 | `App.jsx` `getWorkflowNodeStatus`; `NodeInspectorSidebar.jsx` `isUnlocked` | Two status rules that disagree for `stp_preparation` (sidebar requires `needs_code_change === false`) | Node and sidebar can show different states | Medium: pick the correct rule | Derive once and pass down |
| C-32 | `NodeInspectorSidebar.jsx` lines 63 and 232 | Same confirmation word list twice; `workflow.normalize_human_decision` holds a similar third | Duplicate | Low | One constant |

## 4. Frontend dead code

| ID | Path | Evidence (`oxlint` plus reading) | Risk | Proposal |
|---|---|---|---|---|
| C-33 | `JiraAnalysisMetadata.jsx` | `pick`, `llmUsageEntries` unused | None | Delete |
| C-34 | `STPPreparationMetadata.jsx` | `DetailRow`, `ticketId` unused | None | Delete |
| C-35 | `JiraIngestionMetadata.jsx` | `expandedAttachment` state and `authorName` unused | None | Delete |
| C-36 | `App.jsx` | `currentRunningNode` set but never read; `nextNodes` parameter ignored; commented-out `getNodeStatus`; constant `hitlMode` passed through | Low | Delete |
| C-37 | `HeaderBar.jsx`, `LiveLogFooter.jsx`, `NodeInspectorSidebar.jsx` | Unused `currentStep`, `isDark` | None | Delete |

Reason for all: unused code that hides real state. `llmUsageEntries` may be an unfinished display; confirm before deleting. The unused `node` parameters in the markdown renderers strip a prop on purpose; keep them.

## 5. Dependencies

| ID | File | Dependency | Evidence | Reason | Risk | Proposal |
|---|---|---|---|---|---|---|
| D-01 | `backend/requirements.txt` | `google-generativeai` | No import; nothing installed requires it | Unused (code uses `google-genai`) | Low | Remove |
| D-02 | same | `rank-bm25` | No import; BM25 is implemented in `repo_index.py` | Unused | Low | Remove |
| D-03 | same | `python-multipart` | No import, no form or upload endpoint | Unused | Low; needed again if uploads are added | Remove |
| D-04 | same | `sentence-transformers`, `qdrant-client`, `playwright`, `beautifulsoup4`, `langchain-text-splitters`, `tqdm` | Imported only by `help_portal` | RAG only. Installed here: `torch` 553 MB, `playwright` 122 MB, `transformers` 120 MB | Medium: `RAG=1` users need the extra file | Move to `requirements-rag.txt` |
| D-05 | same | `langchain-openai`, `-anthropic`, `-groq` | Lazy imports for non-default providers | Optional | Medium if someone switches provider | Move to optional extras |
| D-06 | same | `google-genai` | Imported by review and STP; present only through `langchain-google-genai` | **Missing declaration** | None | Declare it |
| D-07 | same | `openpyxl`, `pytest` | `openpyxl` is a runtime import placed under "dev/test", with no trailing newline (added outside this audit, uncommitted) | Misfiled | None | Move to runtime; move `pytest` to a dev file; add upper bounds or a lock file |
| D-08 | `backend/app/agents/code_review/pyproject.toml` | `typer` | Package uses `argparse` | Unused declaration | Low | Remove |
| D-09 | `frontend/package.json` | `@types/react`, `@types/react-dom` | No TypeScript in the project | Editor hints only | Low | Optional removal |
| D-10 | `react-bug-demo/package.json` | all pinned `latest` | Unrepeatable installs | Test target can change | Low | Pin versions |

All other frontend runtime dependencies are imported or used by the build.

## Suggested order

1. C-01 to C-04, C-11, C-12, C-16 (verified or trivial).
2. D-01 to D-03, D-06, D-07; then install into a fresh venv and run the tests.
3. Frontend: C-33 to C-37, then C-29 and C-30.
4. Add tests, then consolidate C-23 to C-25.
5. Owner decisions on RAG (C-20, D-04) and the review CLI (C-21).
