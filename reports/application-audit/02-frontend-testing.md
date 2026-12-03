# 02 — Frontend Functional Testing

Phase 2, 2026-12-03, commit `016274d`. Scope excludes the STP Execution and Jira Closure agents (not implemented, per the owner).

## Setup

| Item | Value |
|---|---|
| Server | Vite dev server on `:5173`, already running when the phase started |
| Browser | Playwright (Chromium), 1440×900 unless stated |
| Backend | Real backend on `:8000` (F01–F14, J series, U17); mocked responses (F15–F18, U01–U12) |
| LLM | `gemini-3.5-flash-lite` for live runs |

**Mocked** means the browser intercepted or delayed the request. A mocked response proves UI behavior, not backend behavior. F17 and F18 delay a real request.

## Result totals

| Passed | Failed | Blocked | Skipped |
|---|---|---|---|
| 36 | 19 | 3 | 4 |

## Static checks

| ID | Test | Result | Evidence |
|---|---|---|---|
| S01 | `npm run lint` | PASS | No errors; warnings for unused variables and parameters |
| S02 | `vite build` (output outside the repo) | PASS | 2304 modules; JS bundle 657 kB (195 kB gzip), over the 500 kB warning |

## F — Landing page, validation, errors, loading

| ID | Test | Result | Evidence |
|---|---|---|---|
| F01 | Page loads | PASS | 1.27 s to network idle |
| F02 | Landing content renders | PASS | |
| F03 | Theme toggle | PASS | |
| F04 | Empty submit blocked | PASS | Native "Please fill out this field", no request |
| F05 | Whitespace-only submit gives feedback | **FAIL** | No request, but no message either |
| F06 | Input is uppercased | PASS | `dum-3` → `DUM-3` |
| F07 | Ticket input has an associated label | **FAIL** | `labels: 0`, no `aria-label` |
| F08 | Unknown ticket shows error modal | PASS | "Ticket not found" |
| F09 | Modal exposes dialog role | **FAIL** | No `role="dialog"` |
| F10 | Escape closes modal | **FAIL** | |
| F11 | "Go to Home" returns to landing | PASS | |
| F12 | Theme persists across Home | PASS | |
| F13 | Ticket containing `/` is handled | **FAIL** | Not URL-encoded; request goes to `/api/v1/DUM-3/EXTRA` → 404, generic error |
| F14 | Ticket containing `?` is handled | **FAIL** | Sent raw; the part after `?` becomes a query string, so a different ticket (`DUM-3`) runs with no warning |
| F15 | Backend unreachable | PASS | Modal shown. Message blames the ticket |
| F16 | HTTP 500 with text body | PASS | Modal shown; console `SyntaxError ... is not valid JSON` |
| F17 | Loading state | PASS | "Running now", "Running Agent...", header button disabled |
| F18 | "New Ticket" during a request returns to landing | PASS | See U12 for the late-response problem |

## J — Live journey with ticket DUM-3

| ID | Test | Result | Evidence |
|---|---|---|---|
| J01 | Node statuses after ingestion | PASS | |
| J02 | Sidebar shows ticket data | PASS | |
| J03 | All stages visible at 1440×900 | **FAIL** | Last two nodes clipped; `fitView` is off |
| J04 | Log footer expands | PASS | 210 px, 17 lines |
| J05 | Log footer resizes | PASS | 210 → 333 px |
| J06 | Sidebar closes | PASS | |
| J07 | Locked node shows empty state | PASS | |
| J08 | Edit ticket, save, approve sends edits | PASS | Edited summary was in the POST body and reached Code Analysis |
| J09 | Running state while an agent works | PASS | |
| J10 | Jira analysis renders | PASS | 12.2 s |
| J11 | Analysis edit form opens | PASS | 22 fields, 2 selects. Saving was not exercised in the browser |
| J12 | User can reject a stage | **FAIL** | No Reject control found |
| J13 | Code analysis panel renders | PASS | 50.6 s |
| J14 | Patch panel with diff renders | PASS | 15.2 s |
| J15 | Double-click on Approve sends one request | PASS | One POST per stage |
| J16 | Review panel renders | PASS | `REVIEW_INCOMPLETE`, key missing |
| J17 | STP preparation failure is explained | **FAIL** | Backend 500 has no CORS header; console shows a CORS block; user sees "Workflow update failed". The STP node stays "Running" |

## U — Edge states, layout and security

| ID | Test | Result | Evidence |
|---|---|---|---|
| U01 | Error at a later stage is labelled correctly | **FAIL** | A code-development error on the start response shows "Ticket not found" |
| U02 | `error` in an approve response is shown | **FAIL** | Not shown; sidebar says "No artifact generated yet" and Approve stays enabled |
| U03 | Code development failure is explained and recoverable | **FAIL** | Error text not shown; approving gives 409 → generic modal; only exit is Home |
| U04 | External-scope statuses | PASS | Code stages locked |
| U05 | No-code-change statuses | PASS | Development "Skipped" (Review shows "Locked", not "Skipped") |
| U06 | STP panel offers workbook link | PASS | Correctly encoded URL, hardcoded `127.0.0.1:8000` |
| U07 | All test cases visible | **FAIL** | 6 of 9 shown, no "more" indication |
| U08 | Graph matches backend routing | **FAIL** | Draws Review → STP Execution; backend goes Review → STP Preparation |
| U09 | Approve is guarded on a FAIL review | **FAIL** | Enabled, no warning |
| U10 | Run survives page reload | **FAIL** | Returns to landing; the thread cannot be resumed from the UI |
| U11 | Restart with empty ticket gives feedback | **FAIL** | Button enabled, nothing happens |
| U12 | Late response cannot replace a newer ticket | **FAIL** | Header shows `FAST-2`, sidebar shows data of `SLOW-1` |
| U13 | Script injection through ticket text | PASS | Nothing executed, no `javascript:` links |
| U14 | Canvas usable on small screens | **FAIL** | Fully visible nodes outside the sidebar: 5 of 8 at 1280, 0 at 768 and 375; sidebar fixed at 384 px; header overflows at 375 |
| U15 | Landing fits at 375 px | PASS | No horizontal scroll |
| U16 | Keyboard opens a node | PASS | |
| U17 | Real attachment links work (DUM-2) | PASS | 2 links, both 200 |
| U18 | Favicon is served | PASS | |

## Blocked

| ID | Test | Reason |
|---|---|---|
| FB1 | Real STP plan and workbook download in the UI | `STP_PREPARATION_AGENT_API_KEY` missing |
| FB2 | Review verdicts from the real reviewer | `CODE_REVIEW_GEMINI_API_KEY` missing |
| FB3 | External-scope ticket, live | No such ticket found in project `DUM` |

## Skipped

| Test | Reason |
|---|---|
| STP Execution and Jira Closure screens | Out of scope |
| Firefox and WebKit | Not run |
| Screen-reader and contrast audit | Not run |
| Frontend unit tests | None exist |

## Console and network summary

- Live stages up to Code Review: no console errors observed in the DUM-3 journey.
- Failures seen: CORS block on a 500 response; 404 for an unencoded ticket ID; 409 on approving a failed patch.
- No uncaught page errors were recorded.

## Defects, by severity

| Severity | Defect | Tests |
|---|---|---|
| High | Agent errors after the first request are not shown | U02, U03 |
| High | Server errors appear as a generic message and the run is lost | J17, F16 |
| High | Late response mixes two tickets | U12 |
| High | A different ticket can run than the one displayed | F14 |
| Medium | No Reject control | J12 |
| Medium | A FAIL review can be approved with no warning | U09 |
| Medium | Reload loses the run | U10 |
| Medium | Not usable at tablet or phone width; graph clipped on desktop | J03, U14 |
| Medium | Wrong routing shown in the graph | U08 |
| Low | Accessibility gaps; missing feedback; truncated test cases; mislabelled errors | F05, F07, F09, F10, U01, U07, U11 |

For U12, the code also replaces the stored thread ID with the late response's, so a following approval would act on the older run. That approval was not executed.
