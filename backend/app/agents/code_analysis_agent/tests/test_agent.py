"""Run:  python -m pytest -q   (from the folder that contains code_analysis_agent/)"""
import json
import os
import textwrap
from pathlib import Path

import pytest

from backend.app.agents.code_analysis_agent.agent import finalize, investigate, parse_json_object
from backend.app.agents.code_analysis_agent.code_analysis import run_code_analysis
from backend.app.agents.code_analysis_agent.indexer import RepositoryIndexer
from backend.app.agents.code_analysis_agent.repo_index import RepoIndex
from backend.app.agents.code_analysis_agent.tools import CodeTools

FILES = {
    "orders/Calc.asp": '''
        <!-- #include file="../lib/common.inc" -->
        <%
        Sub ProcessOrder(id)
          ValidateOrder id
          total = CalcTotal(id)
          Response.Write FormatAmount(total)
        End Sub
        Sub ValidateOrder(id)
          ' check the order exists
        End Sub
        Function CalcTotal(id)
          ' the list value is narrowed to a 16-bit integer: overflows above 32767
          CalcTotal = CInt(GetPrice(id) * GetQty(id))
        End Function
        %>
        <script type="text/javascript">
          function validateForm() {
            return true;
          }
          function otherThing() { return 1; }
        </script>
    ''',
    "lib/common.inc": '''
        <%
        Function GetPrice(id)
          GetPrice = 40000
        End Function
        Function GetQty(id)
          GetQty = 2
        End Function
        Function FormatAmount(v)
          FormatAmount = FormatNumber(v, 2)
        End Function
        %>
    ''',
    # same function name in two files: must not overwrite each other
    "lib/a.inc": "<%\nFunction Helper(x)\n  Helper = 1\nEnd Function\n%>\n",
    "lib/b.inc": "<%\nFunction Helper(x)\n  Helper = 2\nEnd Function\n%>\n",
}


@pytest.fixture(scope="module")
def repo(tmp_path_factory):
    root = tmp_path_factory.mktemp("repo")
    for rel, body in FILES.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(body).lstrip("\n"), encoding="utf-8")
    art = tmp_path_factory.mktemp("art")
    RepositoryIndexer(root).save(art)
    return root, art


@pytest.fixture(scope="module")
def index(repo):
    return RepoIndex.load(repo[1], repo[0])


# ---- indexer fixes ---------------------------------------------------------
def test_duplicate_function_names_are_both_kept(index):
    assert "lib/a.inc::Helper" in index.function_index
    assert "lib/b.inc::Helper" in index.function_index


def test_inline_js_is_js_with_correct_bounds(index):
    vf = index.function_index["orders/Calc.asp::validateForm"]
    other = index.function_index["orders/Calc.asp::otherThing"]
    assert vf["lang"] == "js" and vf["type"] == "JS_FUNCTION"
    assert "otherThing" not in vf["body"]          # no swallowing the rest of the file
    assert vf["end_line"] < other["start_line"]


def test_parenless_sub_calls_are_in_call_graph(index):
    calls = index.function_call_graph["orders/Calc.asp::ProcessOrder"]
    assert "orders/Calc.asp::ValidateOrder" in calls          # `ValidateOrder id`
    assert "orders/Calc.asp::CalcTotal" in calls
    assert "lib/common.inc::FormatAmount" in calls            # resolved through #include


def test_comments_do_not_create_calls(index):
    # ValidateOrder's body only has a comment mentioning 'order'; CalcTotal comment mentions nothing callable
    assert "orders/Calc.asp::ValidateOrder" not in index.function_call_graph


def test_search_finds_the_real_defect_first(index):
    top = index.search("list value overflow integer narrowed")[0]
    assert top["id"] == "orders/Calc.asp::CalcTotal"


def test_registered_extensions_are_analyzed(index):
    assert all(index.file_index[file]["language"] for file in index.file_index)


def test_live_refresh_adds_and_updates_supported_source(repo):
    root, art = repo
    live = root / "orders" / "Live.inc"
    live.write_text("<%\nDim LiveValue\nLiveValue = 1\n%>\n", encoding="utf-8")
    current = RepoIndex.load(art, root)
    assert current.refresh_if_needed(art) is True
    refreshed = RepoIndex.load(art, root)
    assert "orders/Live.inc" in refreshed.file_index

    live.write_text("<%\nDim LiveValue\nLiveValue = 2\n%>\n", encoding="utf-8")
    assert refreshed.refresh_if_needed(art) is True
    updated = RepoIndex.load(art, root)
    assert any(symbol["name"] == "LiveValue" for symbol in updated.analysis_symbols.values())


# ---- verification (bug 3 and 4) ------------------------------------------------
def test_mixed_case_file_path_evidence_is_kept(index):
    tools = CodeTools(index)
    tools.run("read_function", {"function": "CalcTotal"})
    answer = {"status": "confirmed", "confidence": 90, "root_cause": "CInt overflows",
              "primary_location": {"file": "orders/calc.asp", "start_line": 12, "end_line": 15},
              "evidence": [{"file": "Orders/Calc.asp", "start_line": 12, "end_line": 15, "explanation": "CInt"}],
              "call_chain": ["ProcessOrder", "CalcTotal"],
              "alternatives": [{"cause": "bad input", "why_rejected": "input is constant"}],
              "validation_steps": ["run overflow regression test"],
              "proposed_fix": {"minimum_safe_change": "use CLng", "code_change": "CalcTotal = CLng(...)"}}
    out = finalize(answer, index, tools, propose_fix=True)
    assert out["status"] == "confirmed" and out["confidence"] == 90
    assert out["evidence"][0]["function"] == "orders/Calc.asp::CalcTotal"   # real enclosing function
    assert "CInt" in out["evidence"][0]["snippet"]
    assert out["code_change_required"] is True


def test_evidence_not_read_is_dropped_and_status_is_consistent(index):
    tools = CodeTools(index)  # reads nothing
    answer = {"status": "confirmed", "confidence": 95, "root_cause": "guess",
              "evidence": [{"file": "orders/Calc.asp", "start_line": 12, "end_line": 15, "explanation": "x"}]}
    out = finalize(answer, index, tools, propose_fix=True)
    assert out["evidence"] == [] and out["dropped_evidence"] == 1
    assert out["status"] == "inconclusive" and out["confidence"] <= 25
    assert "no source evidence was verified" in out["root_cause"]
    assert out["proposed_fix"] == {"strategy": "", "minimum_safe_change": "", "code_change": "", "risks": []}
    assert out["code_change_required"] is False


# ---- full loop with a scripted model ---------------------------------------------
class ScriptedLLM:
    def __init__(self, replies):
        self.replies, self.prompts = list(replies), []

    def invoke(self, prompt):
        self.prompts.append(prompt)
        return self.replies.pop(0)


FINAL = {"action": "final", "answer": {
    "status": "confirmed", "confidence": 90,
    "root_cause": "CalcTotal narrows the product with CInt, which overflows above 32767.",
    "primary_location": {"file": "orders/Calc.asp", "start_line": 12, "end_line": 15},
    "evidence": [{"file": "orders/Calc.asp", "start_line": 12, "end_line": 15, "explanation": "CInt narrowing"}],
    "call_chain": ["ProcessOrder", "CalcTotal"],
    "affected_functions": ["CalcTotal"], "affected_files": ["orders/Calc.asp"],
    "proposed_fix": {"strategy": "Use a wider type", "minimum_safe_change": "Replace CInt with CLng",
                     "code_change": "CalcTotal = CLng(GetPrice(id) * GetQty(id))", "risks": ["CLng also has a limit"]},
    "alternatives": [{"cause": "GetPrice returns bad data", "why_rejected": "returns constant 40000"}],
    "impact": {"level": "medium", "affected_screens": ["Order summary"], "notes": ""},
    "validation_steps": ["Order with price 40000 x qty 2"]}}


def test_full_loop_end_to_end(repo, index):
    llm = ScriptedLLM([
        json.dumps({"thought": "open it", "action": "read_function", "args": {"function": "CalcTotal"}}),
        "Sure! ```json\n" + json.dumps(FINAL) + "\n```",       # fenced reply must still parse
    ])
    out = investigate({"summary": "List value overflows for large numbers", "description": "wrong total"},
                      index, llm, max_steps=5)
    assert out["errors"] == [] and out["steps_used"] == 1
    assert out["status"] == "confirmed" and out["evidence"] and out["call_chain"] == [
        "orders/Calc.asp::ProcessOrder", "orders/Calc.asp::CalcTotal"]
    assert "CLng" in out["proposed_fix"]["code_change"]
    assert "STEP 1" in llm.prompts[1] and "CalcTotal" in llm.prompts[1]   # observations fed back


def test_llm_failure_is_reported_not_silent(index):
    class Boom:
        def invoke(self, prompt):
            raise RuntimeError("model not found")
    out = investigate({"summary": "list value overflow"}, index, Boom())
    assert any("model not found" in e for e in out["errors"])
    assert out["status"] == "inconclusive"


def test_state_node_contract(repo, monkeypatch):
    monkeypatch.setenv("BASE_ROOT_DIRECTORY", str(repo[0]))
    monkeypatch.setenv("CODE_ANALYSIS_ARTIFACTS_FOLDER", str(repo[1]))
    llm = ScriptedLLM([
        json.dumps({"action": "read_function", "args": {"function": "CalcTotal"}}),
        json.dumps(FINAL),
    ])
    state = {"ticket_id": "LIST-4317", "jira_raw_data": {"Summary": "List value overflows",
             "Description": "large computed value is converted incorrectly"}}
    out = run_code_analysis(state, llm)
    report = out["code_analysis_report"]
    assert out["route"] == "code_development" and out["needs_code_change"] is True
    assert report["investigation_status"] == "confirmed" and 0 <= report["confidence"] <= 1
    assert report["evidence"][0]["line_range"] == "12-15"
    assert out["error"] is None


def test_parse_json_object_variants():
    assert parse_json_object('text {"a": {"b": "}"}} trailing') == {"a": {"b": "}"}}
    assert parse_json_object("no json here") is None


def test_mixed_language_repository_is_indexed(tmp_path):
    root = tmp_path / "mixed"
    root.mkdir()
    (root / "service.py").write_text("def calculate_total(value):\n    return value * 2\n", encoding="utf-8")
    (root / "Service.java").write_text("class Service {\n  public int calculate(int value) { return value * 2; }\n}\n", encoding="utf-8")
    (root / "worker.go").write_text("package main\nfunc Process(value int) int { return value * 2 }\n", encoding="utf-8")

    art = tmp_path / "artifacts"
    RepositoryIndexer(root).save(art)
    index = RepoIndex.load(art, root)

    assert index.file_index["service.py"]["language"] == "python"
    assert index.file_index["Service.java"]["language"] == "java"
    assert index.file_index["worker.go"]["language"] == "go"
    assert "service.py::calculate_total" in index.function_index
    assert "worker.go::Process" in index.function_index


def test_live_refresh_adds_and_updates_supported_source(repo):
    root, art = repo
    live = root / "orders" / "Live.inc"
    live.write_text("<%\nDim LiveValue\nLiveValue = 1\n%>\n", encoding="utf-8")
    current = RepoIndex.load(art, root)
    assert current.refresh_if_needed(art) is True
    refreshed = RepoIndex.load(art, root)
    assert "orders/Live.inc" in refreshed.file_index

    live.write_text("<%\nDim LiveValue\nLiveValue = 2\n%>\n", encoding="utf-8")
    assert refreshed.refresh_if_needed(art) is True
    updated = RepoIndex.load(art, root)
    assert any(symbol["name"] == "LiveValue" for symbol in updated.analysis_symbols.values())
