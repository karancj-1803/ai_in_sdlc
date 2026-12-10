"""LLM planner: turns one natural-language test step + a snapshot of the page
into a short list of concrete Playwright actions."""
import json
import re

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
  {"action":"assert_dialog_shown","text":"..."}   (a native alert/confirm/prompt appeared; dialogs are accepted automatically)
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
- If the step has an "expected" outcome, include at least one assert_* action to verify it, even when the
  step itself only clicks or types: assert the resulting state (a mark, message or text that appears).
  Never return only actions for such a step.
- A selector must match exactly ONE element. The page can hold several similar records (rows, cards, list
  items), so scope the selector to the record that contains its unique visible value, for example
  `<row-or-item selector>:has-text('<unique value>') <field selector>`. Prefer data-testid, aria-label or role
  over bare classes or tags. If a previous error says AMBIGUOUS_SELECTOR, narrow the selector.
- Date placeholders ${TODAY}, ${YESTERDAY}, ${TOMORROW}, ${TODAY_PLUS_7} / ${TODAY_MINUS_5} style offsets (a real number) are
  replaced with YYYY-MM-DD dates at run time; pass them through unchanged.
- Verify what EXPECTED actually says, using the exact values from DATA or from PREVIOUS STEPS (the title, date or
  text that was entered). If EXPECTED mentions a date, colour, highlight, count, message or state, assert exactly
  that (the date text inside the record, assert_css for a colour, a class selector with assert_element_visible
  for a state). Asserting only that a title exists is NOT enough for such a step.
- Act only on the record created by an earlier step of this test (find its title under PREVIOUS STEPS), never on
  other records already on the page. Scope every selector to that record.
- Never guess a CSS value. Use assert_css only when the exact value is given in DATA or EXPECTED; otherwise assert a
  class or state selector scoped to the record.
- To check that something is NOT styled or NOT present, assert the normal state positively (assert_css with the
  default value, or a selector with :not(.class) and assert_element_visible) instead of asserting on a
  placeholder or an unrelated string.
- Assertions are evaluated after all non-assert actions, even if they appear earlier in this list.
- Assert on short, distinctive text that really appears in the page, not on whole sentences.
- If a previous attempt failed, you are given the error. Choose a DIFFERENT approach
  (another element, selector, a wait, or a different assertion text).
- Never join several selectors with a comma: a union matches many elements and is rejected as ambiguous. Use ONE selector
  per assertion, scoped to the record (for example `li:has-text('<unique title>') .<real class from TEXT ELEMENTS>`).
- For a colour or highlight, compare the TEXT ELEMENTS: the element of the target record must show the class or computed
  colour that the OTHER records with the same state show. Use that exact class or rgb(...) value from the list, never a guess.
- Keep it minimal: 1-4 actions. Output JSON only."""


def _format_texts(texts):
    """Visible text elements with their real classes and computed colour, so styles are asserted from facts."""
    lines = []
    for t in texts or []:
        cls = "." + ".".join(t["cls"].split()) if t.get("cls") else ""
        lines.append(f'{t["tag"]}{cls} in {t.get("parent") or "?"} text="{t["text"]}" color={t["color"]}')
    return "\n".join(lines) if lines else "(none)"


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


# Words in an EXPECTED outcome that describe how something looks or what state it is in. Checking that some text
# exists cannot prove them, so such a step needs a style, class, value or visibility assertion as well.
STATE_WORDS = re.compile(
    r"\b(red|green|blue|orange|yellow|grey|gray|colou?r|highlight\w*|styl\w*|bold|italic|strike\w*|underline\w*|"
    r"disabled|enabled|checked|unchecked|selected|hidden|not visible|visible|empty|focused|expanded|collapsed)\b",
    re.I,
)
STATE_ASSERTIONS = {"assert_css", "assert_element_visible", "assert_value"}


def weak_assertion_reason(step, plan):
    """Why the planned assertions cannot prove the EXPECTED outcome, or '' when they can."""
    expected = str(getattr(step, "expected", "") or "")
    words = sorted({m.group(1).lower() for m in STATE_WORDS.finditer(expected)})
    asserts = [str(a.get("action") or "") for a in plan.get("actions", []) if str(a.get("action") or "").startswith("assert_")]
    if words and asserts and not any(a in STATE_ASSERTIONS for a in asserts):
        return (
            f"EXPECTED mentions {', '.join(words)}, but your assertions only check that text exists. "
            "Add assert_element_visible on a class or state selector scoped to the record (for example '<record>.overdue' or '<record>:not(.overdue)'), using only class names you can see in the page. Use assert_css only if the exact value is given in DATA or EXPECTED; never guess a colour value."
        )
    return ""


# A narrower list than STATE_WORDS, for steps whose actions came from the plan: only an outcome about how something
# LOOKS must not be left proven by "the title text exists".
STYLE_WORDS = re.compile(
    r"\b(red|green|blue|orange|yellow|grey|gray|colou?r|highlight\w*|styl\w*|bold|italic|strike\w*|underline\w*)\b",
    re.I,
)


def weak_style_assertion(step, actions):
    """True when EXPECTED is about styling but the supplied assertions never look at a class, style or value."""
    if not STYLE_WORDS.search(str(getattr(step, "expected", "") or "")):
        return False
    asserts = [str(a.get("action") or "") for a in actions if str(a.get("action") or "").startswith("assert_")]
    return bool(asserts) and not any(a in STATE_ASSERTIONS for a in asserts)


class Planner:
    def __init__(self, llm):
        self.llm = llm

    def plan(self, step, snapshot, history, last_error=None, call_context="test step", case_goal="", actions_already_ran=False, failed_assertions=None):
        prompt = [
            f"TEST CASE: {case_goal}" if case_goal else "TEST CASE: (not specified)",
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
            "",
            "TEXT ELEMENTS (tag.class in parent, text, computed colour; use these REAL class names and colours):",
            _format_texts(snapshot.get("texts")),
        ]
        if history:
            prompt += ["", "PREVIOUS STEPS IN THIS TESTCASE:"] + [f"- {h}" for h in history[-6:]]
        if last_error:
            prompt += ["", f"THE PREVIOUS ATTEMPT FAILED WITH: {last_error}", "Choose a different approach."]
            if failed_assertions:
                prompt += [
                    "THE ASSERTIONS THAT COULD NOT BE CHECKED WERE: " + json.dumps(failed_assertions),
                    "Your new assertions must verify the SAME fact (the same class or state, text or value) with a "
                    "corrected selector or element. Never replace them with a check that only proves some element "
                    "exists or is visible; that would pass even when the behaviour is wrong.",
                ]
            if "AssertionError" in str(last_error) or actions_already_ran:
                prompt += [
                    "The actions of the previous attempt ALREADY RAN on this page and their effects are still there.",
                    "Do NOT repeat clicks, typing or submits (that would create the record twice). Return ONLY assert_* "
                    "actions that check the current page, using a different selector or text.",
                ]
        plan = self.llm.generate_json(SYSTEM_PROMPT, "\n".join(prompt), context=call_context)
        if not isinstance(plan.get("actions"), list) or not plan["actions"]:
            raise ValueError(f"Planner returned no actions: {plan}")
        weak = weak_assertion_reason(step, plan)
        if weak:
            # One more try: a step that only proves "some text exists" would pass even when the bug is still there.
            retry_prompt = "\n".join(prompt + ["", f"YOUR PREVIOUS PLAN WAS TOO WEAK: {weak}", "Return the corrected plan."])
            better = self.llm.generate_json(SYSTEM_PROMPT, retry_prompt, context=call_context + " (stronger assertions)")
            if isinstance(better.get("actions"), list) and better["actions"] and not weak_assertion_reason(step, better):
                plan = better
        return plan
