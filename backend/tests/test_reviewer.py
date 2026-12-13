"""Phase 3, Task 6: a second model tries to refute the findings; confidence comes from checks."""
import pytest

from app.agents.code_analysis_agent.agent import investigate
from app.agents.code_analysis_agent.artifact_manager import ensure_artifacts
from app.agents.code_analysis_agent.repo_index import RepoIndex
from fake_llm import Scripted, call, location, read, submit

TICKET = {"summary": "total is wrong"}
HERE = location("first.js", 1, 5)


@pytest.fixture(autouse=True)
def no_model_retries(monkeypatch):
    monkeypatch.setenv("LLM_MAX_RETRIES", "0")


def verdict(kind, *reasons):
    return call("submit_review", verdict=kind, reasons=list(reasons))


def finding(**fields):
    return submit(HERE, HERE, **fields)


@pytest.fixture
def index(tmp_path, monkeypatch):
    root = tmp_path / "Proj"
    root.mkdir()
    (root / "first.js").write_text("".join(f"// first.js line {n}\n" for n in range(1, 61)), encoding="utf-8")
    monkeypatch.setenv("BASE_ROOT_DIRECTORY", str(root))
    monkeypatch.setenv("CODE_ANALYSIS_ARTIFACTS_FOLDER", str(tmp_path / "art"))
    ensure_artifacts(root, tmp_path / "idx")
    return RepoIndex.load(tmp_path / "idx", root)


def run(index, answer, *verdicts, **kwargs):
    model = Scripted(read("first.js"), answer)
    reviewer = Scripted(*verdicts)
    return investigate(TICKET, index, model, reviewer=reviewer, **kwargs), model, reviewer


def test_refuted_finding_is_not_confirmed(index):
    result, _, _ = run(index, finding(status="confirmed", confidence=99), verdict("refuted", "the lines are never run"))
    assert result["status"] == "inconclusive"
    assert result["fixes"] == []
    assert result["review"]["verdict"] == "refuted"
    assert "never run" in " ".join(result["review"]["reasons"])


def test_refuted_finding_still_needs_development(index):
    """A disputed finding is not proof that the code is fine: the places go on, marked as unaccepted."""
    result, _, _ = run(index, finding(status="confirmed"), verdict("refuted", "incomplete"))
    assert result["code_change_required"] is True
    [place] = result["rejected_fixes"]
    assert place["file"] == "first.js" and "reviewer" in place["problem"]


def test_refutation_reopens_the_investigation_once(index):
    result, model, reviewer = run(index, finding(), verdict("refuted", "wrong function"), verdict("supported", "now it holds"))
    assert len(model.seen) == 3 and len(reviewer.seen) == 2  # read, submit, submit again
    assert "wrong function" in model.text(2)
    assert result["review"]["verdict"] == "supported" and result["status"] == "probable"
    assert result["code_change_required"] is True


def test_a_second_refutation_does_not_reopen_again(index):
    _, model, reviewer = run(index, finding(), verdict("refuted", "no"))
    assert len(model.seen) == 3 and len(reviewer.seen) == 2


def test_confidence_ignores_model_claim(index):
    high, _, _ = run(index, finding(confidence=100), verdict("unsure"))
    low, _, _ = run(index, finding(confidence=1), verdict("unsure"))
    assert high["confidence"] == low["confidence"] > 1


def test_supported_review_raises_confidence(index):
    supported, _, _ = run(index, finding(), verdict("supported"))
    unsure, _, _ = run(index, finding(), verdict("unsure"))
    assert supported["confidence"] > unsure["confidence"]


def test_unreviewed_findings_cannot_reach_confirmed(index):
    result = investigate(TICKET, index, Scripted(read("first.js"), finding(status="confirmed", confidence=100)))
    assert result["review"]["verdict"] == "not_reviewed"
    assert result["status"] == "probable"


def test_reviewer_starts_from_fresh_context(index):
    _, model, reviewer = run(index, finding(), verdict("supported"))
    seen = reviewer.text(0)
    assert "total is wrong" in seen and "first.js line 3" in seen  # ticket and cited code
    assert "first.js line 1 fixed" in seen                          # the proposed edit
    assert "Call a tool" not in seen and "list_dir" not in seen    # none of the investigator's rules or tools
    assert [t["function"]["name"] for t in reviewer.tools] == ["submit_review"]
    assert len(reviewer.seen[0]) == 2  # one system message, one human message


def test_reviewer_failure_does_not_stop_the_run(index):
    result, _, _ = run(index, finding(), RuntimeError("503"))
    assert result["review"]["verdict"] == "unsure" and "503" in " ".join(result["review"]["reasons"])
    assert result["status"] == "probable"


def test_reviewer_reply_without_a_verdict_is_unsure(index):
    result, _, _ = run(index, finding(), "looks fine to me")
    assert result["review"]["verdict"] == "unsure"


def test_no_defect_answers_are_not_reviewed(index):
    none = submit(None, status="no_code_change", fixes=[])
    result, _, reviewer = run(index, none, verdict("refuted"))
    assert reviewer.seen == [] and result["status"] == "no_code_change"


def test_reviewer_tokens_are_counted(index):
    result, _, _ = run(index, finding(), verdict("supported"))
    assert result["review_calls"] == 1 and result["token_usage"]["total"] > 0


def test_the_reviewer_sees_every_cited_file(tmp_path):
    from app.agents.code_analysis_agent.repo_tools import RepoTools
    from app.agents.code_analysis_agent.reviewer import _cited_code

    names = [f"f{n}.js" for n in range(9)]
    for name in names:
        (tmp_path / name).write_text("".join(f"// {name} line {n}\n" for n in range(1, 90)), encoding="utf-8")
    # one file cited many times must not crowd the others out
    spans = [("f0.js", n, n) for n in range(1, 80, 12)] + [(name, 1, 2) for name in names[1:]]
    result = {"evidence": [{"file": f, "start_line": s, "end_line": e} for f, s, e in spans], "fixes": []}
    shown = _cited_code(RepoTools(tmp_path), result)
    assert all(f"--- {name} lines" in shown for name in names)


def test_the_reviewer_is_told_about_places_whose_edit_failed_the_check(tmp_path):
    """DUM-32: one of three edits failed its check, so the reviewer saw two and called the cause incomplete."""
    from app.agents.code_analysis_agent.repo_tools import RepoTools
    from app.agents.code_analysis_agent.reviewer import review_message

    (tmp_path / "App.jsx").write_text("".join(f"// App line {n}\n" for n in range(1, 40)), encoding="utf-8")
    result = {"evidence": [], "fixes": [], "rejected_fixes": [
        {"file": "App.jsx", "start_line": 18, "end_line": 20, "why": "store it as dueDate",
         "new_code": "dueDate: dueDate || null,", "problem": "App.jsx: old_code not found in lines 18-20."}]}
    seen = review_message("due dates are not saved", result, RepoTools(tmp_path))
    pending = seen.split("PLACES STILL TO BE EDITED:")[1]
    assert "App.jsx lines 18-20" in pending and "dueDate: dueDate || null," in pending
    assert "App line 18" in seen  # the reviewer can read the code there


def test_a_missing_edit_alone_is_not_grounds_for_refuting():
    from app.agents.code_analysis_agent.reviewer import REVIEW_PROMPT

    assert "missing edit is not a reason to refute" in REVIEW_PROMPT
