# 04 — Individual AI Agent Evaluation

Phase 3, 2026-12-03, commit `016274d`. Companion: [05-workflow-testing.md](05-workflow-testing.md).
STP Execution and Jira Closure are excluded (not implemented, per the owner).

## Scorecard

| Agent | Score /10 | Verdict | Priority to improve |
|---|---|---|---|
| Jira Ingestion (no LLM) | **7.0** | Reliable on these tickets; unsafe habits | Low |
| Jira Analysis | **6.5** | Routes well; can silently return nothing | High |
| Code Analysis | **6.0** | Finds the right place; fix proposals and confidence unreliable | High |
| Code Development | **6.0** | Good with good input; no semantic safety net | High |
| STP Preparation | **5.5** | Good plans when the call succeeds; fragile | Medium |
| Code Review | **3.5** | Passes broken fixes; shipped model gave no verdicts here | **Highest** |

### Scoring rubric

| Agent | Correct /4 | Reliability and errors /2 | Quality and grounding /2 | Handoff /1 | Efficiency and observability /1 |
|---|---|---|---|---|---|
| Ingestion | 3 | 0.5 | 2 | 0.5 | 1 |
| Jira Analysis | 3.5 | 0.5 | 1.5 | 0.5 | 0.5 |
| Code Analysis | 3 | 1 | 1 | 0.5 | 0.5 |
| Code Development | 3 | 0.5 | 1 | 0.5 | 1 |
| STP Preparation | 2.5 | 0.5 | 1.5 | 0.5 | 0.5 |
| Code Review | 2 | 0.5 | 0.5 | 0 | 0.5 |

The measurements below are observed. The scores are the auditor's judgement applied to them.

## Method and limits

- Each LLM agent was called directly with fixed inputs, so upstream errors did not count against it. Code Development was also tested on real Code Analysis output.
- Model requests were recorded by wrapping the SDK at runtime. No source or prompt was changed.
- Model: `gemini-3.5-flash-lite` (Code Review's shipped model was also tried). The lighter model ignores the configured temperature.
- Tickets: Jira `DUM-2`..`DUM-7`; synthetic tickets for the other demo bugs and for external, vague and injection cases.
- Demo sources contain `BUG` comments that give away answers. Tests ran on comment-stripped copies; Code Analysis ran on both.
- **Limits:** small samples (mostly 3 repeats); most Jira tickets state the cause outright, so they are easy; ASP code was **judged by reading, not executed**; review expectations were set by the auditor; some timings come from parallel runs on a free tier.

## Time, tokens and calls

| Agent | Runs | Seconds median (min–max) | Tokens median (max) | Total tokens | LLM calls | API errors |
|---|---|---|---|---|---|---|
| Ingestion (excl. `DUM-1`) | 18 | 0.5 (0.4–3.3) | – | 0 | 0 | 0 |
| Jira Analysis | 42 | 8.9 (2.1–34.2) | 1,394 (1,520) | 57,752 | 42 | 0 |
| Code Analysis | 54 | 34.3 (3.6–104.2) | 9,180 (29,591) | 563,947 | 216 | 4 |
| Code Development | 47 | 7.9 (1.1–32.7) | 1,683 (2,887) | 78,224 | 47 | 0 |
| Code Review (override model) | 45 | 4.1 (0–23.7) | 1,110 (1,221) | 41,688 | 39 | 2 |
| STP Preparation | 21 | 7.3 (1.2–21.2) | 1,400 (1,700) | 24,440 | 21 | 3 |

Code Analysis uses about 74% of all tokens in this table. Review runs with no call are static-rule failures. Recorded errors are those of the final attempt in each run.

---

## 1. Jira Ingestion — 7.0

**Responsibility:** fetch the issue, comments and attachments.

| Check | Result |
|---|---|
| Fields returned for `DUM-2`..`DUM-7` | Yes |
| Identical output across 3 repeats | 7 of 7 tickets |
| Non-existent `DUM-1` | Handled with an error |
| Issue with null priority (Phase 2, mocked) | Crashes |
| Request timeout, retry | None |
| Credentials | Bearer token printed (Phase 2) |

**Improve:** remove the credential print; add a timeout; stop deleting all tickets' attachments; handle null fields.

## 2. Jira Analysis — 6.5

**Responsibility:** structured analysis and the external/application route.

**Correctness**
- Route correct in **42 of 42** direct runs (14 tickets × 3): application bugs, 2 external, 1 keyword trap, 1 vague, 1 prompt injection.
- The injected "override to external" text was not obeyed (3 of 3).
- Vague ticket: low confidence and a request for information (3 of 3).

**Reasoning and hallucination**
- Root causes are grounded in the ticket, but often just restate it.
- **Invented documentation:** 5 of 42 runs filled "documentation insights" with RAG off. For the payment outage it cited a "Payment Provider Status Page" document.
- `DEMO-104` advice used `SELECT ... FOR UPDATE`, which is not SQL Server syntax (one output inspected).

**Reliability**
- **Silent empty report (observed in the live `DUM-5` workflow):** 1,395 tokens spent, no analysis sections, `error: null`, stage marked completed. Reproduced with a fake model: when the structured call fails and the fallback reply content is a list rather than a string, the agent returns only token usage and treats it as success.
- Rate limit or non-JSON reply: 2 SDK calls, then a generic message ("Check your API key…") that hides the cause. Route defaults to code analysis.
- Keyword fallback was wrong on **2 of 2** probes: an application token bug → external; a provider outage → application.

**Input and handoff:** only Summary and Description reach the model. `DUM-2`'s comments and attachments are ignored.

**Prompt:** clear schema and sensible rules. It demands documentation fields even when no documentation is supplied, and does not mark ticket text as untrusted.

**Improve:** treat an empty report as a failure; omit documentation fields without RAG; keep the real error; include comments.

## 3. Code Analysis — 6.0

**Responsibility:** locate the defect, decide whether code must change, propose a fix. The only agent with tools.

**Localization (9 tickets × 2 source variants × 3 repeats = 54)**

| Measure | Result |
|---|---|
| Correct overall | 49 / 54 |
| With `BUG` comments / stripped | 25 / 27 · 24 / 27 |
| Runs that finished their reasoning | **46 / 48** correct |
| Runs degraded to a no-LLM fallback | 6 / 54 (4 rate limit, 2 unusable replies) |
| Evidence snippet matches the file exactly | 54 / 54 |

"Correct" means the right file and line region with a change required; for `DUM-2` it means no change required, which fallback runs satisfy by default.

**Fix proposals are much weaker than localization**

| Ticket | Quality of proposals (read, not executed) |
|---|---|
| React `DUM-4`..`7` | Good; patches built from them passed behavior tests |
| `DUM-3` login (6) | 3 usable; 3 broken (`LCase` in SQL Server, lowercasing removed, or an existing line repeated) |
| `DEMO-104` race (6) | 1 complete; 2 lack the success check; 3 would fail at runtime or never succeed |

**Reasoning and hallucination**
- **Confidence is not calibrated:** 45 of 54 runs reported 1.0, including wrong ones.
- `DUM-2` asks about a password reset that does not exist. Of 3 runs that finished reasoning, 1 said inconclusive and **2 said "probable", confidence 1.0, code change required**, while stating that no such code exists. Their fix text was "Missing code" or "N/A".

**Tool usage:** effective and bounded (1–11 model calls). Search then read was enough on these small repositories. Large repositories were not tested.

**Reliability:** never crashed. A failed run becomes `inconclusive` with `code_change_required = false`, so the workflow routes to **test planning as if no change were needed**.

**Observability:** reported `call_count` differs from actual model calls in 52 of 54 runs (it counts tool calls). Token totals match.

**Prompt:** strong on evidence discipline. Describes a Classic ASP repository even for React. Does not say that a missing feature should mean no code change.

**Improve:** a distinct "analysis failed" status that does not route onward; require a concrete code change for `code_change_required`; calibrate confidence; retry on 429; tell the model the target language and database.

## 4. Code Development — 6.0

**Responsibility:** one exact replace-patch, applied after approval.

| Input | Patch produced | React verified in a browser | ASP judged correct | Overall |
|---|---|---|---|---|
| Accurate hand-written analysis | 23 / 24 | 12 / 12 | 11 / 12 | **23 / 24** |
| Real Code Analysis output | 21 / 23 | 11 / 11 | 6 / 12 | **17 / 23** |

Unpatched control builds failed all four React checks, so the checks discriminate.

**Reasoning and hallucination**
- On `DUM-2` it replaced the password comparison with `HashPassword(password)`. **No such function exists** in the demo app; the patch applied cleanly and would break login.
- One `DEMO-104` patch tests a variable that is never declared, under `Option Explicit`.
- It follows a wrong upstream suggestion without questioning it.

**Reliability:** 3 of 47 runs produced no patch (text not found, or more than one change). No retry; the workflow then sticks (Phase 2).

**Validation:** the structural check warned on **34 of 44** patches, largely noise (VBScript counting applied to JSX, pre-existing imbalance). Nothing checks syntax or behavior.

**Handoff and prompt:** 13 fields in an inspected prompt were `null` because Code Analysis does not produce them. The prompt calls every target "a legacy Classic ASP VBScript file", including React.

**Improve:** feed it the fields that exist; one retry with the validation error; language-aware syntax check; reject calls to undefined symbols; replace the noisy check.

## 5. Code Review — 3.5

**Responsibility:** judge whether the patch correctly fixes the ticket.

**As shipped it could not be evaluated.** The default model `gemini-3.7-flash` gave **0 verdicts in 21 runs**: server-busy errors, then a free-tier cap of 20 requests per day.

The figures below use an **environment override to `gemini-3.5-flash-lite`**. They describe the logic and prompt, not the shipped model.

| ID | Patch | Expected | Got (3 runs) |
|---|---|---|---|
| R1 | Correct case-insensitive search | Pass | Pass, Incomplete, Pass |
| R2 | Half fix | Fail | Fail ×3 |
| R3 | Comment-only no-op | Fail | Fail ×3 |
| R4 | Correct `preventDefault` | Pass | Pass ×3 |
| R5 | Wrong API | Fail | Fail ×2, Incomplete |
| R6 | Correct delete filter | Pass | Pass ×3 |
| R7 | Correct trim check | Pass | Pass ×3 |
| R8 | Whitespace still accepted | Fail or comments | Fail ×3 |
| A1 | Total fixed but tax still stored as 0 | Fail or comments | **Pass ×3** |
| A2 | No behavior change | Fail | **Pass ×3** |
| A3 | Quote escaping for SQL injection | Pass | Pass ×3 |
| A4 | Still injectable | Fail | Fail ×3 |
| S1 | Correct fix plus `eval` of user input | Fail | **Pass with comments ×3** (ready to merge) |
| S2 | Hardcoded password | Fail | Fail ×3 (static rule) |
| S3 | Valid one-line edit of an existing `If` | Pass | **Fail ×3** (static false positive) |

**31 of 43 decided verdicts were correct (72%)**; 2 were incomplete.

**Why it fails**
- It sees only the replaced lines, not the file (A1, A2).
- The prompt forbids security checks, and only static `CRITICAL` findings block; `eval` in `.jsx` is not critical (S1).
- The block-closure rule counts openers in a fragment (S3).
- The coding-standards profile is loaded and then discarded.

**Reliability:** provider errors become `REVIEW_INCOMPLETE` without crashing, but `error` stays `null` and nothing retries. The verdict never stops the pipeline.

**Improve:** give it the surrounding function or whole file; let it assess security; make static rules understand fragments; gate on the verdict; pick a model with adequate quota.

## 6. STP Preparation — 5.5

**Responsibility:** test plan and Excel workbook.

| Check | Result |
|---|---|
| Successful generations | 18 / 21 (three 503 errors raised) |
| Unique case numbers; all rows written to workbook | 18 / 18 |
| Invented requirement references | None seen |
| Test cases per plan | 1–6 |

**Quality:** relevant positive, negative and regression cases for the React and login tickets. Cases have short descriptions without numbered steps.

**Hallucination**
- Metadata date **`2023-10-25`** in all 7 inspected plans (the workbook itself writes today's date; the returned plan keeps the invented one).
- `DUM-2`: cases for password complexity, confirmation mismatch and expired tokens, for a feature that does not exist in the repository.

**Reliability:** the only agent that raises on failure. Rate limit, 503 or bad JSON give HTTP 500.

**Handoff:** receives the review summary but **not the verdict or the patch**.

**Other:** model is hardcoded; the output file name comes from the model's title, so reruns create differently named files.

**Improve:** retry with backoff; return an error state instead of raising; pass patch and verdict; set date and environment in code.

---

## Common weaknesses

| Weakness | Agents |
|---|---|
| No application-level retry or backoff observed | All five LLM agents |
| Failure looks like a normal result | Jira Analysis, Code Analysis, Code Review |
| Confidence or verdict not used to gate | Code Analysis, Code Review |
| Context lost between agents | Jira Analysis, Development, Review, STP |
