"""A browser tab title is not text on the page, so a plan must not look for it there."""
import json
from types import SimpleNamespace
from unittest.mock import patch

from app.agents.stp_preparation import agent as prep
from app.agents.stp_preparation import live_outline as outline

TITLE = "TaskPilot Bug Demo"


def _plan(*actions):
    step = {"step": "Open the app", "expected": "The app is loaded", "actions": list(actions)}
    case = {"tc_no": "TC001", "precondition": "none", "description": "d", "expected_result": "r",
            "execution_steps": [step]}
    return {"summary": {"title": "STP"}, "metadata": {}, "test_cases": [case]}


def _actions(plan):
    return plan["test_cases"][0]["execution_steps"][0]["actions"]


def test_outline_says_the_tab_title_is_not_visible_text():
    section, _ = outline.build_outline(TITLE, "[0] button", "TaskPilot")

    assert f"BROWSER TAB TITLE: {TITLE}" in section
    assert "not text on the page" in section
    assert "assert_title_contains" in section


def test_title_is_hidden_only_when_the_page_does_not_show_it():
    assert outline.build_outline(TITLE, "", "DAILY WORKFLOW\nTaskPilot").hidden_title == TITLE
    assert outline.build_outline(TITLE, "", "Welcome to taskpilot bug demo").hidden_title == ""


def test_looking_for_the_hidden_title_becomes_a_title_check():
    for name in ("assert_text_visible", "wait_for_text"):
        plan = _plan({"action": name, "text": " taskpilot bug demo "})

        assert outline.fix_title_checks(plan, TITLE) == 1
        assert _actions(plan) == [{"action": "assert_title_contains", "value": TITLE}]


def test_other_checks_are_left_alone():
    actions = [{"action": "assert_text_visible", "text": "TaskPilot"},
               {"action": "assert_text_absent", "text": TITLE}]
    plan = _plan(*[dict(action) for action in actions])

    assert outline.fix_title_checks(plan, TITLE) == 0
    assert outline.fix_title_checks(plan, "") == 0
    assert _actions(plan) == actions


@patch.dict("os.environ", {"STP_MIN_TEST_CASES": "1"})
@patch("app.agents.stp_preparation.agent.live_outline")
@patch("app.agents.stp_preparation.agent._get_client")
def test_generated_plan_is_corrected_and_prompt_has_the_rule(mock_client, mock_outline):
    mock_outline.return_value = outline.build_outline(TITLE, "", "TaskPilot")
    captured = {}

    def generate(model, contents, config):
        captured["prompt"] = contents
        return SimpleNamespace(text=json.dumps(_plan({"action": "assert_text_visible", "text": TITLE})))

    mock_client.return_value = SimpleNamespace(close=lambda: None,
                                               models=SimpleNamespace(generate_content=generate))

    plan = prep.generate_stp_data("req")

    assert _actions(plan) == [{"action": "assert_title_contains", "value": TITLE}]
    assert "never for the browser tab title" in captured["prompt"]
