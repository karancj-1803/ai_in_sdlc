# 07 — Code Simplification and Optimization Analysis

Phase 4, 2026-12-04, commit `016274d`. Companion: [06-code-cleanup.md](06-code-cleanup.md).
STP Execution and Jira Closure are excluded. No source or prompt was changed. No live LLM call was made in this phase.

**"Behavior"** column: *Same* means no intended functional change. *Changes* means outputs or API behavior can differ and must be re-tested.

## Top findings

1. **Code Development can be shown the wrong function** (O-01).
2. For small files without a VB function, the whole file is sent **twice** (O-02).
3. 13 prompt lines are always `null` (O-03).
4. Tokens are concentrated in the Code Analysis loop (O-07).
5. There is little to gain from speeding up Python code; model calls dominate the time.

## 1. Prompts and context

| ID | Path | Evidence | Reason | Risk | Proposal | Behavior |
|---|---|---|---|---|---|---|
| O-01 | `code_development.py` `expand_to_function` | Takes the **first** `Function`/`Sub` from 200 lines before the target, not the enclosing one. Asked for the last function in 6 demo include files, it returned an earlier one in **6 of 6** | "Nearest Function/Sub Block" in the prompt is wrong. This is a correctness defect | Low to fix | Search backward from the target line, or use the index's function ranges (already computed) | Changes |
| O-02 | `code_development.py` `execute`, `build_patch_prompt` | `CONTEXT_BUFFER = 200` plus a "block" that falls back to the same window. Identical for 3 of 4 sampled files; the repeat is 43% of the prompt for `login.asp` (3,328 of 7,733 chars), 36% for `App.jsx`, 24% for `TaskForm.jsx` | Pure repetition; large files can send 400+ lines twice | Low | Send one window; add the enclosing function only when it falls outside it | Changes |
| O-03 | `build_patch_prompt` | 13 lines render `null`: `CodeAnalysisOutput` has none of those keys | Wasted text and no ticket context reaches the patch model | Low | Replace with `problem_summary`, `root_cause`, `minimum_safe_change`, `potential_risks`; omit empty lines | Changes |
| O-04 | `build_patch_prompt`; `code_analysis_agent/agent.py` `SYSTEM_PROMPT` | Both describe Classic ASP even for React | Misleading context | Low | Insert the detected language | Changes |
| O-05 | `jira_analysis.py` `_invoke_llm_analysis` | A 1,230-character inline JSON schema is sent **and** the same schema is passed through `with_structured_output` | Schema sent twice on the normal path | Medium: the inline copy serves the fallback call | Include the inline schema only in the fallback | Changes |
| O-06 | `code_review_agent/prompt_builder.py` | Expected output, actual output, affected area and root-cause reason each appear **twice** in a built prompt (`ticket` + top-level keys, `rootCause` + `localizedDefect`) | Redundant | Low | Keep one copy; use the space for the surrounding function (Phase 3) | Changes |
| O-07 | `agent.py` `_render_prompt`, `investigate` | System prompt (2,950 chars, listing 14 tools) and the ticket plus Jira context are resent every turn. Phase 3: 216 calls, 529,037 input tokens over 54 runs. At about 4 chars per token the system prompt alone is roughly 160,000 tokens (about 30%) — **an estimate** | Largest token consumer | Medium: quality may move | Send as a system message; shorten tool help; check whether provider prompt caching applies; send only the Jira fields that help search | Changes |
| O-08 | `code_analysis.py` `_format_jira_analysis_context` | Sends up to 24 sections, including documentation fields that were invented in 5 of 42 Phase 3 runs with RAG off | Adds noise to every turn of O-07 | Low to medium | Send problem, symptoms, hypothesis, expected behavior; drop documentation sections without RAG | Changes |
| O-09 | `orchestrator.py` `_load_profile`; `prompt_builder.py` | Profile is read from disk, then `del`'d | Work with no effect | Low | Either use it in the prompt or stop loading it | Same if removed |

## 2. LLM calls

Calls per ticket today: Jira Analysis 1, Code Analysis about 4 on average (216/54), Development 1, Review 1, STP 1.

| ID | Path | Finding | Reason / evidence | Risk | Proposal | Behavior |
|---|---|---|---|---|---|---|
| O-10 | `jira_analysis.py` | A second call after **any** structured-output error, including rate limits | Phase 3: 2 SDK calls on a rate limit or non-JSON reply. The second call spends quota for the same failure | Low | Retry only on parse or schema errors; back off on 429/503 | Changes (error path) |
| O-11 | `code_review_agent/orchestrator.py` | A comment-only or whitespace-only patch is still sent to the model | Can be decided without a model. The model already failed the comment-only case in Phase 3 (R3), so this saves a call; it does not fix a wrong verdict | Low; comment rules differ by language | Static no-op check before the call | Changes |
| O-12 | `agent.py` | Extra turns are **not** a significant cost: 47 of 54 runs used exactly tool calls + 1 | Recorded runs | – | No change | – |

No stage was found whose model call is wholly redundant. Removing a stage is a product decision. Do not cut Code Review to save calls; fix it (Phase 3).

## 3. Simplifying functions and orchestration

| ID | Path | Evidence | Reason | Risk | Proposal | Behavior |
|---|---|---|---|---|---|---|
| O-13 | `graph/workflow.py` `_snapshot_agent_input` / `_output` | About 110 lines of per-agent `if` branches | Table-shaped logic | Low | `{agent: [keys]}` dictionary. The `human_approval` input snapshot is computed but never logged | Same |
| O-14 | `workflow.py` routing | Routing is split over `approval_next` set by each agent, `resolve_approval_target`, two `route_after_*` functions and `main.py`'s edit handling | Four places decide the next node; agents' `approval_next` is overridden for two stages | Medium: routing is core | One `next_stage(state)` function; agents stop setting `approval_next`. Contract tests exist for part of this | Same if tested |
| O-15 | `graph/state.py` `next_nodes` | Uses a merge reducer, so `[]` cannot clear it and old nodes accumulate (read from code, not run). `App.jsx` reads `next_nodes[0]` as a fallback | A fallback that can point at a finished stage | Low | Use latest-value semantics, or drop it in favor of `pending_approval` | Changes |
| O-16 | `main.py` `approve_workflow` (84 lines) | Reads `graph.get_state` up to four times; mixes decision parsing, patching, edit merging, routing | Hard to follow | Low | Read once; split into `merge_ingestion_edits`, `merge_analysis_edits` | Same |
| O-17 | `jira_analysis.py` `run_jira_analysis` | Normalizes the payload twice and the usage twice; assigns decision variables twice; `_validate_llm_configuration` repeats the key-name table | Redundant | Low | Single pass; one alias table | Same |
| O-18 | `code_development.py` (about 1,010 lines) | File access, prompt, model factory, validation, matching and writing in one class | Too many duties | Medium | Split into `prompt`, `patching`, `agent`; share the factory (06, C-23) | Same |
| O-19 | `code_analysis_agent/code_analysis.py` `build_report` (201 lines) | Manual field-by-field mapping; duplicate "legacy" fields (`needs_code_change`, `target_files`, `proposed_changes`) | Long and repetitive | Medium: UI and agents read these fields | Extract mapping helpers; retire legacy fields after checking readers | Same if fields kept |
| O-20 | `stp_preparation.py` | Input extraction runs twice per call; model name read from env but a literal is used; usage then reports the env value | Misreports the model | Low | Extract once; one `model` variable | Changes (model follows env) |
| O-21 | `code_review.py` `_ticket_context`, `_build_review_input` | Accepts both `snake_case` and `camelCase` keys; edits `sys.path`; uses `importlib` | No agent in the workflow produces camelCase keys, and no test in `backend/tests` uses them (search) | Medium: CLI input uses aliases in its own models | Install the package (`pip install -e`) and import normally; drop camelCase fallbacks in the adapter | Same |

## 4. APIs

| ID | Path | Evidence | Reason | Risk | Proposal | Behavior |
|---|---|---|---|---|---|---|
| O-22 | `main.py` `/stp-output` mount and `/stp-output/{filename}` | The mount is registered first, so the validated route never runs (Phase 2 M06) | Two handlers, one dead | Low | Remove the **mount**, keep the route | Changes: adds filename validation and `Content-Disposition` |
| O-23 | `main.py` `/stp-preview/{filename}` | No caller in the frontend; embeds a `127.0.0.1` URL an external viewer cannot fetch | Not usable | Low: unknown external callers | Remove | Changes |
| O-24 | `main.py` `GET /api/v1/{ticket_id}` | A GET that starts work; also catches stray paths (Phase 2) | Not redundant, but wrong shape | Medium: frontend contract | `POST /api/v1/workflows`, plus a read endpoint for thread state | Changes |

`GET /` is a harmless health check.

## 5. Backend performance

Measured on the demo repositories only.

| ID | Path | Evidence | Reason | Risk | Proposal | Behavior |
|---|---|---|---|---|---|---|
| O-25 | `artifact_manager.ensure_artifacts`, `code_analysis.build_report` | The index is loaded inside `ensure_artifacts` and again right after; all sources are re-hashed. Warm calls took 47–52 ms (`demo_application`) and 14–17 ms (React) | Redundant, but **negligible** next to a 34 s median analysis. One first load took 7.6 s and did not recur; cause unknown | Low | Return the loaded index; defer unless large repositories show a problem | Same |
| O-26 | `indexer.py` `save` | 23 JSON files, 3.8 MB for 91 KB of source; `reference_index.json` 2.4 MB, `analysis_symbols.json` 0.8 MB | May grow badly on large repositories (not tested) | Medium: tools read these | Measure on a large repository; deduplicate references; stop writing indexes nothing reads | Same if tools unaffected |
| O-27 | `jira_ingestion.py` | Attachments are downloaded on every run and no later agent reads them | Wasted time and exposure | Low: the UI links to them | Download on demand | Changes |
| O-28 | `utils.py` ticket logs; `workflow.wrap_agent_node` | Full inputs and outputs are written synchronously for every node, and again inside two agents | Duplicate logging of ticket content | Low | One log point; log summaries by default | Changes (log content) |

## 6. Frontend

| ID | Path | Evidence | Reason | Risk | Proposal | Behavior |
|---|---|---|---|---|---|---|
| O-29 | build | One JS bundle, 657 kB (195 kB gzip), over Vite's 500 kB warning (Phase 2) | Everything loads on the landing page | Low | `React.lazy` for the canvas and for markdown rendering; measure after | Same |
| O-30 | `App.jsx` (683 lines) | Graph constants, status rules, two API calls and error handling in one component | Hard to change | Medium | `workflow/graph.js`, `workflow/status.js`, `useWorkflow` hook, `api.js` | Same |
| O-31 | `App.jsx`, two metadata components | API host hardcoded as `localhost` and `127.0.0.1`; the Vite `/api` proxy is unused | Breaks outside this machine | Low to medium: `/attachments` and `/stp-output` also need proxy entries | One `VITE_API_URL` | Same locally |
| O-32 | `JiraAnalysisMetadata.jsx`, `JiraIngestionMetadata.jsx` | 22 draft fields mapped by hand twice; effects with missing dependencies | Verbose; stale-draft risk | Medium: editing flow | Field-definition array driving display, edit and save | Same |
| O-33 | `App.jsx` `syncNodesWithState`, `edges` | Node and edge state is copied from `graphState` with effects and manual calls | Derived data stored as state | Low | Derive with `useMemo`; keep only positions in state | Same |

Rendering performance was not profiled; with eight nodes no problem is expected or claimed.

## Recommended order

| # | Items | Why first | Verify with |
|---|---|---|---|
| 1 | O-01, O-02, O-03 | Correctness of patch context, and fewer tokens | Re-run the Phase 3 Development cases and compare |
| 2 | O-10, O-22, O-23 | Small, contained | API tests |
| 3 | O-13, O-16, O-17, O-20 | Same-behavior simplification | Existing tests |
| 4 | O-05, O-06, O-07, O-08 | Token savings | Phase 3 evaluation sets, before and after |
| 5 | O-14, O-18, O-19, O-30 | Larger refactors | Add tests first |

Fix the failures from Phases 2 and 3 (authentication, token printing, review gating, retries) **before** optimization; they matter more.

## Not measured

- Token savings from any proposal; none was implemented or run.
- Large-repository behavior.
- Per-tool usage frequency in the investigation loop (not recorded in the Phase 3 results), so no tool is recommended for removal.
