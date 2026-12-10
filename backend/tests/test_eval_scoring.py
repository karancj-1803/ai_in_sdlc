"""Scoring rules for the Code Analysis evaluation harness."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals" / "code_analysis"))

from scoring import score_case  # noqa: E402

EXPECTED = {"file": "src/App.jsx", "bug_line": 30, "change_required": True,
            "fix_patterns": [r"toLowerCase|toUpperCase"]}


def report(file="src/App.jsx", line_range="29-31", change=True,
           fix="task.title.toLowerCase().includes(query.toLowerCase())"):
    return {"code_change_required": change,
            "single_problem_file": {"file": file, "line_range": line_range,
                                    "code_fix_suggestion": fix}}


def test_correct_report_passes_every_check():
    assert score_case(report(), EXPECTED) == {
        "file_hit": True, "line_overlap": True,
        "change_flag_correct": True, "fix_matches": True}


def test_wrong_file_scores_zero():
    score = score_case(report(file="src/components/TaskList.jsx"), EXPECTED)
    assert score["file_hit"] is False
    assert score["line_overlap"] is False
    assert score["fix_matches"] is False


def test_range_missing_the_bug_line_is_not_a_hit():
    assert score_case(report(line_range="13-17"), EXPECTED)["line_overlap"] is False


def test_range_covering_the_whole_file_is_not_a_hit():
    assert score_case(report(line_range="1-103"), EXPECTED)["line_overlap"] is False


def test_single_line_range_is_accepted():
    assert score_case(report(line_range="30"), EXPECTED)["line_overlap"] is True


def test_missing_change_flag_is_wrong():
    assert score_case(report(change=False), EXPECTED)["change_flag_correct"] is False


def test_fix_without_the_needed_change_fails():
    assert score_case(report(fix="task.title.includes(query)"), EXPECTED)["fix_matches"] is False


def test_empty_report_fails_without_raising():
    assert not any(score_case({}, EXPECTED).values())
