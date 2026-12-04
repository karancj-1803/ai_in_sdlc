"""Phase 1 correctness rules for the Code Analysis agent. No real model is called."""
import json

import pytest
from langgraph.graph import END

from app.agents.code_analysis_agent import code_analysis as ca
from app.agents.code_analysis_agent.agent import investigate
from app.agents.code_analysis_agent.artifact_manager import ensure_artifacts
from app.agents.code_analysis_agent.repo_index import RepoIndex
from app.agents.code_analysis_agent.tools import CodeTools
from app.graph.workflow import route_after_code_analysis


class Reply:
    def __init__(self, content):
        self.content, self.usage_metadata = content, {}


class Scripted:
    def __init__(self, *actions):
        self.actions, self.prompts = list(actions), []

    def invoke(self, prompt):
        self.prompts.append(prompt)
        action = self.actions.pop(0)
        if isinstance(action, Exception):
            raise action
        return Reply(json.dumps(action))


def read(file, start=1, end=40):
    return {"action": "read_lines", "args": {"file": file, "start": start, "end": end}}


def location(file, start, end):
    return {"file": file, "start_line": start, "end_line": end}


def final(primary, *evidence):
    return {"action": "final", "answer": {
        "status": "probable", "confidence": 80, "root_cause": "cause",
        "primary_location": primary,
        "evidence": [{**item, "explanation": "why"} for item in evidence],
        "proposed_fix": {"strategy": "s", "minimum_safe_change": "m", "code_change": "c"}}}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    root = tmp_path / "Proj"
    root.mkdir()
    for name in ("first.js", "second.js"):
        (root / name).write_text(
            "".join(f"// {name} line {n}\n" for n in range(1, 61)), encoding="utf-8")
    monkeypatch.setenv("BASE_ROOT_DIRECTORY", str(root))
    monkeypatch.setenv("CODE_ANALYSIS_ARTIFACTS_FOLDER", str(tmp_path / "art"))
    monkeypatch.delenv("PROJECT_NAME", raising=False)
    return root


@pytest.fixture
def index(repo, tmp_path):
    ensure_artifacts(repo, tmp_path / "idx")
    return RepoIndex.load(tmp_path / "idx", repo)


# D1
def test_citation_must_be_inside_a_read_range(index):
    tools = CodeTools(index)
    tools.run("read_lines", {"file": "first.js", "start": 1, "end": 1})
    assert tools.covers_direct_read("first.js", 1, 1)
    assert not tools.covers_direct_read("first.js", 1, 50)


def test_adjacent_reads_are_merged(index):
    tools = CodeTools(index)
    tools.run("read_lines", {"file": "first.js", "start": 11, "end": 20})
    tools.run("read_lines", {"file": "first.js", "start": 1, "end": 10})
    assert tools.covers_direct_read("first.js", 5, 15)


# D2
def test_rejected_primary_is_not_replaced(index):
    bad = final(location("second.js", 1, 5), location("first.js", 1, 5))
    llm = Scripted(read("first.js"), bad, bad)
    result = investigate({"summary": "line"}, index, llm)
    assert result["primary_location"] == {}
    assert result["code_change_required"] is False
    assert len(llm.prompts) == 3  # asked once to read and resubmit
    assert "primary_location" in llm.prompts[2].split("INVESTIGATION SO FAR")[1]


def test_primary_is_accepted_after_reading_it(index):
    answer = final(location("second.js", 1, 5), location("first.js", 1, 5))
    llm = Scripted(read("first.js"), answer, read("second.js"), answer)
    result = investigate({"summary": "line"}, index, llm)
    assert result["primary_location"]["file"] == "second.js"


# D3
def test_primary_leads_handoff(repo):
    llm = Scripted(read("first.js"), read("second.js"), final(
        location("second.js", 10, 12), location("first.js", 1, 5), location("second.js", 10, 12)))
    report = ca.build_report({"ticket_id": "T", "jira_raw_data": {"Summary": "line"}}, llm)
    assert report["likely_files"][0]["file"] == "second.js"
    assert report["likely_files"][0]["line_range"] == "10-12"
    assert report["target_files"] == ["second.js", "first.js"]
    assert report["evidence"][0]["file"] == "second.js"
    assert report["single_problem_file"]["snippet"].splitlines()[0] == "// second.js line 10"


# D5
def test_comments_and_attachments_reach_prompt(repo, tmp_path, monkeypatch):
    (tmp_path / "att" / "T").mkdir(parents=True)
    (tmp_path / "att" / "T" / "trace.log").write_text("LOG_MARKER", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("OUTSIDE_MARKER", encoding="utf-8")
    monkeypatch.setattr(ca, "ATTACHMENTS_ROOT", tmp_path / "att")
    llm = Scripted(RuntimeError("stop"))
    ca.build_report({"ticket_id": "T", "jira_raw_data": {
        "Summary": "s",
        "Comments": [{"author_name": "AUTHOR_MARKER", "comment": "COMMENT_MARKER"}],
        "Attachment": [
            {"filename": "trace.log", "download_url": "/attachments/T/trace.log"},
            {"filename": "x.txt", "download_url": "/attachments/../secret.txt"},
        ]}}, llm)
    prompt = llm.prompts[0]
    assert "COMMENT_MARKER" in prompt and "trace.log" in prompt and "LOG_MARKER" in prompt
    assert "OUTSIDE_MARKER" not in prompt and "AUTHOR_MARKER" not in prompt


# D8
def test_unchanged_repo_with_build_output_is_not_rebuilt(repo, tmp_path):
    (repo / "dist").mkdir()
    (repo / "dist" / "bundle.js").write_text("function b() {}", encoding="utf-8")
    ensure_artifacts(repo, tmp_path / "idx")
    assert ensure_artifacts(repo, tmp_path / "idx")["action"] == "loaded"


def test_packages_folder_is_still_indexed(repo, tmp_path):
    (repo / "packages").mkdir()
    (repo / "packages" / "lib.js").write_text("function shared() {}", encoding="utf-8")
    ensure_artifacts(repo, tmp_path / "idx")
    assert "packages/lib.js" in RepoIndex.load(tmp_path / "idx", repo).file_index


# D10
@pytest.mark.parametrize("value", [None, "", "  "])
def test_default_artifact_folder(repo, monkeypatch, value):
    if value is None:
        monkeypatch.delenv("CODE_ANALYSIS_ARTIFACTS_FOLDER")
    else:
        monkeypatch.setenv("CODE_ANALYSIS_ARTIFACTS_FOLDER", value)
    folder = ca._artifact_folder()
    assert folder.name == "Proj_artifacts"
    assert folder.parent == ca.DEFAULT_ARTIFACTS_ROOT


# failure routing
@pytest.mark.parametrize("llm", [
    Scripted(RuntimeError("429 rate limit")),
    Scripted("not json", "not json", "not json"),
])
def test_failure_does_not_route_onward(repo, llm):
    # a searchable function, so the no-model fallback has something to point at
    (repo / "line.js").write_text("function drawLine() {\n  return 1\n}\n", encoding="utf-8")
    out = ca.run_code_analysis({"ticket_id": "T", "jira_raw_data": {"Summary": "line"}}, llm)
    report = out["code_analysis_report"]
    assert report["investigation_status"] == "analysis_failed"
    assert report["code_change_required"] is False
    assert out["approval_next"] is None and out["completed_steps"] == []
    assert out["error"]
    assert route_after_code_analysis(out) == END
    # a failed run has found nothing, so it names no place and proposes nothing
    assert report["single_problem_file"]["file"] == ""
    assert report["likely_files"] == [] and report["target_files"] == []
    assert report["evidence"] == []


def test_failure_reports_the_real_cause(repo):
    out = ca.run_code_analysis({"ticket_id": "T", "jira_raw_data": {"Summary": "line"}},
                               Scripted(RuntimeError("429 rate limit")))
    assert "429 rate limit" in out["decision_reason"]


def test_crash_is_also_analysis_failed(repo, monkeypatch):
    monkeypatch.setattr(ca, "build_report", lambda *a: 1 / 0)
    out = ca.run_code_analysis({"ticket_id": "T"}, Scripted())
    assert out["code_analysis_report"]["investigation_status"] == "analysis_failed"
    assert route_after_code_analysis(out) == END


def test_ungrounded_answer_stays_inconclusive(repo):
    answer = final(location("first.js", 1, 5), location("first.js", 1, 5))
    out = ca.run_code_analysis({"ticket_id": "T", "jira_raw_data": {"Summary": "line"}},
                               Scripted(answer, answer, answer))
    assert out["code_analysis_report"]["investigation_status"] == "inconclusive"
    assert out["approval_next"] == "stp_preparation"
