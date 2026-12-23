# Jira Closure Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Draft a short run summary, post it to the Jira ticket on approval, and move the ticket to Fixed.

**Architecture:** The closure node only drafts (reads reports, one small model call, no Jira writes). The
approve endpoint publishes the draft before resuming the graph, the same way it applies the code patch.
Jira writes live in their own module.

**Tech Stack:** FastAPI, LangGraph, `requests`, Jira REST API v2, existing `build_llm`, React.

**Spec:** [2026-12-14-jira-closure-agent-design.md](../specs/2026-12-14-jira-closure-agent-design.md)

## Global Constraints

- Status name is `Fixed` (override: env `JIRA_FIXED_STATUS`). Never Done or Closed.
- Comment lines, in order: `Problem:`, `Root cause:`, `Fix:`, `Tested:`, `Result:`. One line each, value at most 160 characters.
- Nothing is written to Jira before the reviewer approves.
- File names and test counts are copied from reports, never taken from model output.
- No new dependencies. No commits unless the user asks.
- Tests make no real model or Jira calls. Run them from `backend/` with `.venv\Scripts\python.exe -m unittest`.

## Review Focus

- Retry after the comment posted but the status change failed: exactly one comment (Task 2).
- Reject at the closure step: nothing reaches Jira (Task 3).
- Ticket already in Fixed: comment posts, no transition attempted (Task 2).
- Long or multi-line report text: every line stays single and at most 160 characters (Task 1).
- Model unavailable or returns non-JSON: the draft is still built from report text (Task 1).

---

## Addition: developer notes and two-step approval (requested 2026-12-14)

The panel has three stages: (1) the draft summary with an optional notes box and an **Approve** button;
(2) a **Type finished** input, confirmed with Enter; (3) the posted result. Jira is written only at stage 2.

- Notes are sent as `jira_closure_notes` (at most 1000 characters) and added to the comment as
  `Developer notes:` followed by one `- ` line per non-blank line typed. The five summary lines are unchanged.
- The server also refuses a closure approval whose `approval_text` is not a confirmation word (HTTP 409).
- This changes Task 3 (request field, `publish_approved_closure(current_values, thread_id, notes=None)`) and Task 4.

---

### Task 1: Draft the summary

**Files:**
- Modify: `backend/app/agents/jira_closure.py` (replace the placeholder)
- Modify: `backend/app/graph/workflow.py` (`_snapshot_agent_input` for `jira_closure`; usage block in `wrap_agent_node`)
- Modify: `backend/tests/test_jira_analysis.py:229` (remove the old placeholder test), `backend/tests/test_workflow_contract.py:133` (patch the model)
- Test: `backend/tests/test_jira_closure.py` (new)

**Interfaces:**
- Produces: `run_jira_closure(state: AgentState, llm: Any = None) -> Dict[str, Any]`
- Produces: `state["jira_closure_status"]` with keys `ticket_id`, `outcome` (`"fixed"` | `"open"`), `problem`, `root_cause`, `fix`, `tested`, `result`, `comment`, `current_status` (`jira_raw_data.Status`), `target_status` (`"Fixed"` or `None`), `new_status` (`None`), `posted` (`False`), `llm_usage`, `run_llm_usage`

**Where each value comes from:**

| Line | Source, first non-empty | Model may rewrite |
|---|---|---|
| Problem | `analysis_report.issue_summary.reported_problem`, `jira_raw_data.Summary` | yes |
| Root cause | `code_analysis_report.root_cause.reason`, `analysis_report.root_cause_analysis.likely_root_cause`, `Not identified` | yes |
| Fix | when `code_patch.patch_applied` is true: every `code_patch.patches[].patch.summary`, else `code_patch.patch.summary`. Otherwise `None` | yes, only when applied |
| Fix files | `code_patch.files_modified`, shown relative to `code_analysis_report.repo_root` (file name if outside it), appended as ` (a.asp, b.asp)` | no |
| Tested | `stp_execution_report`: `{passed_tests} of {total_tests} passed`, else `Not run` | no |

`outcome` is `"fixed"` only if all hold: `code_patch.patch_applied is True`, `review_feedback.is_passed is True`,
`stp_execution_report.overall_status == "PASSED"`, `total_tests > 0`, `passed_tests == total_tests`.

`result` is `Fixed`, or `Not fixed: <reasons>. Status left unchanged.` Reasons, joined by `; `:
- `issue_scope == "external"`: only `external issue`
- else if no patch was applied: `no code change`
- else if review did not pass: `code review did not pass`
- and in either non-external case: `tests not run` or `tests failed` when that applies

- [ ] **Step 1: Write the failing tests**

```python
def test_all_passed_drafts_a_fixed_summary(self):
    out = run_jira_closure(fixed_state(), llm=FakeLLM('{"problem":"P","root_cause":"R","fix":"F"}'))
    s = out["jira_closure_status"]
    self.assertEqual((s["outcome"], s["target_status"], s["posted"]), ("fixed", "Fixed", False))
    self.assertEqual(s["comment"], "Problem: P\nRoot cause: R\nFix: F (orders/Calc.asp)\nTested: 3 of 3 passed\nResult: Fixed")
    self.assertEqual(out["pending_approval"], "jira_closure")

def test_failed_tests_leave_status_unchanged(self):
    # stp: 2 of 3, FAILED
    self.assertIsNone(s["target_status"])
    self.assertEqual(s["result"], "Not fixed: tests failed. Status left unchanged.")

def test_external_issue_has_no_fix(self):
    # issue_scope="external", no code_patch, no stp report
    self.assertEqual((s["fix"], s["tested"]), ("None", "Not run"))
    self.assertEqual(s["result"], "Not fixed: external issue. Status left unchanged.")

def test_review_not_passed_is_not_fixed(self):
    # review_feedback None
    self.assertEqual(s["outcome"], "open")

def test_long_multiline_text_is_one_short_line(self):
    # model returns a 500-character problem containing newlines
    self.assertNotIn("\n", s["problem"])
    self.assertLessEqual(len(s["problem"]), 160)

def test_model_failure_falls_back_to_report_text(self):
    # FakeLLM raises RuntimeError; then one returning "not json"
    self.assertEqual(s["problem"], "List value overflows for large numbers")
```

`fixed_state()` is a helper in the test file holding the keys in the table above. `FakeLLM(reply)` has `invoke(prompt)` returning an object with `.content`, or raising `reply` if it is an exception.

- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m unittest tests.test_jira_closure -v`. Expected: FAIL, no `llm` argument.
- [ ] **Step 3: Implement `run_jira_closure`** using `build_llm` and `response_text` from `app.agents.code_analysis_agent.llm`, and `normalize_llm_usage`. Build the model inside a `try` so a missing key falls back too, and log that the fallback was used. Drop `l3_approval_status` and `closed_at`.
- [ ] **Step 4: Count the model call.** In `wrap_agent_node`, set `run_usage = merge_llm_usage(state.get("run_llm_usage"), "jira_closure", <the node's llm_usage>)` before building `{"overall", "by_agent"}`; today the node's own usage is overwritten. Add a test asserting `by_agent` contains `jira_closure`.
- [ ] **Step 5: Run** `.venv\Scripts\python.exe -m unittest tests.test_jira_closure tests.test_workflow_contract tests.test_jira_analysis -v`. Expected: PASS.

---

### Task 2: Write to Jira

**Files:**
- Create: `backend/app/jira_publish.py`
- Test: `backend/tests/test_jira_publish.py`

**Interfaces:**
- Consumes: `build_jira_auth`, `get_jira_auth_mode` from `app.agents.jira_ingestion`; env `JIRA_DOMAIN`, `JIRA_EMAIL`, `JIRA_TOKEN`
- Produces: `class JiraPublishError(RuntimeError)`
- Produces: `publish_closure(ticket_id: str, comment: str, run_ref: str, target_status: str | None, session=requests) -> Dict[str, Any]` returning `{"comment": str, "status": str}` (the posted text and the ticket's status afterwards)

**Calls use `{JIRA_DOMAIN}/rest/api/2` with `timeout=30`:**

1. `GET /issue/{ticket_id}/comment?orderBy=-created&maxResults=50`. Find a retry by its comment property
   `ai-in-sdlc.run-ref`, whose value stores `run_ref`.
2. `POST /issue/{ticket_id}/comment` with `{"body": comment}`. The run reference is not included in the visible text.
3. `PUT /comment/{comment_id}/properties/ai-in-sdlc.run-ref` with `{"key": "ai-in-sdlc.run-ref", "value": {"run_ref": run_ref}}`.
   If a prior attempt posted the exact comment but did not save its property, attach the metadata to that comment
   rather than posting a duplicate. Existing legacy comments with a `Run:` footer are updated without the footer.
4. `GET /issue/{ticket_id}?fields=status`. If `target_status` is `None` or already the current status (case-insensitive), stop here.
5. `GET /issue/{ticket_id}/transitions`. Pick the one whose `to.name`, else `name`, equals `target_status` (case-insensitive).
6. `POST /issue/{ticket_id}/transitions` with `{"transition": {"id": ...}}`. Success is 204.

**Errors:** any other status code or `requests.RequestException` raises `JiraPublishError` with the step and code,
never the token. No matching transition raises:
`Comment posted, but Jira has no move to 'Fixed' from '<current>'. Available: <names>.`

- [ ] **Step 1: Write the failing tests** with a `FakeSession` that records calls and returns canned responses:

```python
def test_posts_comment_then_moves_to_fixed(self):
    result = publish_closure("T-1", "Problem: P", "abc12345", "Fixed", session=fake)
    self.assertEqual(result, {"comment": "Problem: P", "status": "Fixed"})
    self.assertEqual(fake.posted_transition_id, "41")

def test_retry_does_not_post_twice(self):        # fake comment has the matching retry property
    self.assertEqual(fake.comment_posts, 0)

def test_already_fixed_skips_transition(self):
    self.assertIsNone(fake.posted_transition_id)

def test_no_target_status_only_comments(self):
    self.assertEqual(result["status"], "In Progress")

def test_missing_transition_names_what_is_available(self):
    with self.assertRaisesRegex(JiraPublishError, "Available: Done"): ...

def test_permission_error_and_timeout_raise_publish_error(self):
    with self.assertRaisesRegex(JiraPublishError, "403"): ...
    with self.assertRaises(JiraPublishError): ...   # session raises requests.Timeout
```

- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m unittest tests.test_jira_publish -v`. Expected: FAIL, module not found.
- [ ] **Step 3: Implement `publish_closure`** as specified above.
- [ ] **Step 4: Run** the same command. Expected: PASS.

---

### Task 3: Publish on approval

**Files:**
- Modify: `backend/app/main.py` (next to `apply_approved_code_patch`, and inside `approve_workflow`)
- Modify: `.env.example`, `README.md` (add `JIRA_FIXED_STATUS=Fixed`, the Jira permissions needed: add comments, transition issues; update the closure description)
- Test: `backend/tests/test_closure_approval.py`

**Interfaces:**
- Consumes: `publish_closure`, `JiraPublishError`, `jira_closure_status` from Tasks 1 and 2
- Produces: `publish_approved_closure(current_values: Dict[str, object], thread_id: str) -> Dict[str, object]`: the status dict with `posted=True`, `comment_posted`, `new_status`, `posted_at`

Behavior: `run_ref` is `thread_id[:8]`. A missing `jira_closure_status` is HTTP 409. `JiraPublishError` is HTTP 502
with its message, raised before the graph resumes, so the run stays paused and approving again retries.
When approved and `pending == "jira_closure"`, put the returned dict in `update_payload["jira_closure_status"]`
and `update_payload["step_outputs"]["jira_closure"]`.

- [ ] **Step 1: Write the failing tests**, patching `main.graph` with a fake and `main.publish_closure`:

```python
def test_approval_publishes_and_records_it(self):
    self.assertEqual(update["jira_closure_status"]["new_status"], "Fixed")
    self.assertTrue(update["jira_closure_status"]["posted"])

def test_jira_failure_keeps_the_run_paused(self):
    self.assertEqual(ctx.exception.status_code, 502)
    fake_graph.invoke.assert_not_called()

def test_rejection_posts_nothing(self):
    publish.assert_not_called()
```

- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m unittest tests.test_closure_approval -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the helper and the branch in `approve_workflow`.
- [ ] **Step 4: Run** `.venv\Scripts\python.exe -m unittest discover -s tests`. Expected: no new failures compared with a run before Task 1.

---

### Task 4: Show it in the UI

**Files:**
- Modify: `frontend/src/components/NodeInspectorSidebar.jsx:227-235` (card) and `:293-294` (approve text)
- Modify: `frontend/src/components/LandingStory.jsx:13-21` (demo says `Fixed`, not `Closed`)

- [ ] **Step 1: Card.** Title `Summary to post` before posting, `Posted to Jira` after. Show `comment` (or `comment_posted`) with line breaks kept, and `Status`: `{current_status} → Fixed`, or `{current_status} (unchanged)`; after posting, `new_status`.
- [ ] **Step 2: Approve text.** With a `target_status`: `Approving posts this comment to Jira, moves the ticket to Fixed, and ends this run.` Without: `Approving posts this comment to Jira, leaves the status unchanged, and ends this run.` Keep the `finished` confirmation.
- [ ] **Step 3: Check errors surface.** Confirm a 502 `detail` from approve appears on screen (`handleApproveStep` → `showFriendlyError('approve', ...)`); if the text is replaced by a generic message, pass it through.
- [ ] **Step 4: Run** `npm run build` in `frontend/`. Expected: build succeeds. Then view the closure panel in the browser.

---

## After the tasks

One live check needs your go-ahead, because it writes to real Jira: run a test ticket to the end, approve,
and confirm the comment and the `Fixed` status in Jira.
