"""LLM planner: turns one natural-language test step + a snapshot of the page
into a short list of concrete Playwright actions."""
import json

SYSTEM_PROMPT = """You are a senior QA automation engineer driving a web browser with Playwright.
You are given ONE test step in plain English, the current page state (URL, title, a numbered
list of visible interactive elements, and visible page text), and the history of earlier steps.
Decide the best way to execute the step and return ONLY a JSON object:

{"reasoning": "<one or two sentences on the approach>",
 "actions": [ {"action": "...", ...}, ... ]}

Allowed actions:
  {"action":"goto","url":"<absolute or relative url>"}
  {"action":"click","element_id":N}            (also: dblclick, hover)
  {"action":"fill","element_id":N,"value":"text"}
  {"action":"select_option","element_id":N,"value":"option label or value"}
  {"action":"check","element_id":N}            (also: uncheck)
  {"action":"press","key":"Enter"}             (optional "element_id" to focus first)
  {"action":"wait_for_text","text":"..."}
  {"action":"wait","ms":1000}
  {"action":"assert_text_visible","text":"..."}
  {"action":"assert_text_absent","text":"..."}
  {"action":"assert_url_contains","value":"..."}
  {"action":"assert_title_contains","value":"..."}
  {"action":"assert_element_visible","element_id":N}
  {"action":"assert_value","element_id":N,"value":"..."}
  {"action":"assert_css","selector":"<css selector>","property":"color","value":"rgb(...)"}

Rules:
- Use element_id from the provided element list. If an element is not listed, you may use
  "selector" (a CSS selector) instead of element_id.
- element_ids are only valid for the CURRENT page. Never use element_id for an action that comes
  AFTER an action that navigates or re-renders the page; stop after that action and let the next
  step be planned with a fresh snapshot (or use a stable CSS "selector").
- Values from the step's "data" must be used verbatim. Placeholders like ${VAR} must be passed
  through unchanged; they are expanded at run time.
- For "verify / check / should see" steps, use assert_* actions only; do not interact with the page.
- If the step has an "expected" outcome, include at least one assert_* action to verify it.
- Assertions are evaluated after all non-assert actions, even if they appear earlier in this list.
- Assert on short, distinctive text that really appears in the page, not on whole sentences.
- If a previous attempt failed, you are given the error. Choose a DIFFERENT approach
  (another element, selector, a wait, or a different assertion text).
- Keep it minimal: 1-4 actions. Output JSON only."""


def _format_elements(elements):
    lines = []
    for e in elements:
        parts = [f"[{e['id']}] {e['tag']}"]
        for key in ("type", "role", "name", "elid", "testid", "placeholder", "aria", "href", "value"):
            if e.get(key):
                label = "id" if key == "elid" else key
                parts.append(f'{label}="{e[key]}"')
        if e.get("text"):
            parts.append(f'text="{e["text"]}"')
        if e.get("disabled"):
            parts.append("DISABLED")
        if e.get("checked"):
            parts.append("CHECKED")
        lines.append(" ".join(parts))
    return "\n".join(lines) if lines else "(no interactive elements found)"


class Planner:
    def __init__(self, llm):
        self.llm = llm

    def plan(self, step, snapshot, history, last_error=None, call_context="test step"):
        prompt = [
            f"STEP: {step.description}",
            f"DATA: {json.dumps(step.data)}" if step.data else "DATA: (none)",
            f"EXPECTED: {step.expected}" if step.expected else "EXPECTED: (not specified)",
            "",
            f"CURRENT URL: {snapshot['url']}",
            f"PAGE TITLE: {snapshot['title']}",
            "INTERACTIVE ELEMENTS:",
            _format_elements(snapshot["elements"]),
            "",
            f"VISIBLE PAGE TEXT (truncated): {snapshot['text']}",
        ]
        if history:
            prompt += ["", "PREVIOUS STEPS IN THIS TESTCASE:"] + [f"- {h}" for h in history[-6:]]
        if last_error:
            prompt += ["", f"THE PREVIOUS ATTEMPT FAILED WITH: {last_error}", "Choose a different approach."]
        plan = self.llm.generate_json(SYSTEM_PROMPT, "\n".join(prompt), context=call_context)
        if not isinstance(plan.get("actions"), list) or not plan["actions"]:
            raise ValueError(f"Planner returned no actions: {plan}")
        return plan
