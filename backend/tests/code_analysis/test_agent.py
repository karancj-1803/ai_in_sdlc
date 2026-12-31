"""Run:  python -m pytest -q   (from the folder that contains code_analysis_agent/)"""
import json
import os
import sys
import textwrap
from pathlib import Path

import pytest

sys.path.append(str(Path(__file__).resolve().parents[4] / "tests"))
from fake_llm import Scripted, call, read  # noqa: E402

from app.agents.code_analysis_agent.agent import finalize, investigate
from app.agents.code_analysis_agent.code_analysis import (
    _format_jira_analysis_context,
    run_code_analysis,
)
from app.agents.code_analysis_agent.indexer import RepositoryIndexer
from app.agents.code_analysis_agent.repo_index import RepoIndex
from app.agents.code_analysis_agent.repo_tools import RepoTools
from app.agents.code_analysis_agent.artifact_manager import ensure_artifacts, migrate_flat_artifacts, validate_artifacts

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
def test_save_never_creates_project_name_subfolder(tmp_path):
    root = tmp_path / "DemoProject"
    root.mkdir()
    (root / "sample.asp").write_text("<% Sub Main() %>", encoding="utf-8")
    out = tmp_path / "artifacts"

    RepositoryIndexer(root).save(out, project_name="DemoProject")

    assert (out / "file_index.json").exists()
    assert not (out / "DemoProject_artifacts").exists()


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
    tools = RepoTools(index.repo_root)
    tools.read_file("orders/Calc.asp", 11, 14)
    answer = {"status": "confirmed", "confidence": 90, "root_cause": "CInt overflows",
              "primary_location": {"file": "orders/calc.asp", "start_line": 11, "end_line": 14},
              "evidence": [{"file": "Orders/Calc.asp", "start_line": 11, "end_line": 14, "explanation": "CInt"}],
              "call_chain": ["ProcessOrder", "CalcTotal"],
              "alternatives": [{"cause": "bad input", "why_rejected": "input is constant"}],
              "validation_steps": ["run overflow regression test"],
              "proposed_fix": {"minimum_safe_change": "use CLng", "code_change": "CalcTotal = CLng(...)"},
              "fixes": [{"file": "orders/Calc.asp", "start_line": 11, "end_line": 14,
                         "old_code": "  CalcTotal = CInt(GetPrice(id) * GetQty(id))",
                         "new_code": "  CalcTotal = CLng(GetPrice(id) * GetQty(id))"}]}
    out = finalize(answer, index, tools, propose_fix=True, review={"verdict": "supported", "reasons": []})
    # computed from the checks, not the model's 90: evidence, location, chain, fix, reviewer
    assert out["status"] == "confirmed" and out["confidence"] >= 85 and out["confidence"] != 90
    assert out["evidence"][0]["function"] == "orders/Calc.asp::CalcTotal"   # real enclosing function
    assert "CInt" in out["evidence"][0]["snippet"]
    assert out["code_change_required"] is True


def test_evidence_not_read_is_dropped_and_status_is_consistent(index):
    tools = RepoTools(index.repo_root)  # reads nothing
    answer = {"status": "confirmed", "confidence": 95, "root_cause": "guess",
              "evidence": [{"file": "orders/Calc.asp", "start_line": 11, "end_line": 14, "explanation": "x"}]}
    out = finalize(answer, index, tools, propose_fix=True)
    assert out["evidence"] == [] and out["dropped_evidence"] == 1
    assert out["status"] == "inconclusive" and out["confidence"] <= 25
    assert "no source evidence was verified" in out["root_cause"]
    assert out["proposed_fix"] == {"strategy": "", "minimum_safe_change": "", "code_change": "", "risks": []}
    assert out["code_change_required"] is False


# ---- full loop with a scripted model ---------------------------------------------
CALC_FIX = {"file": "orders/Calc.asp", "start_line": 11, "end_line": 14,
            "old_code": "  CalcTotal = CInt(GetPrice(id) * GetQty(id))",
            "new_code": "  CalcTotal = CLng(GetPrice(id) * GetQty(id))", "why": "CInt overflows"}

FINAL = call("submit_findings", **{
    "status": "confirmed", "confidence": 90,
    "root_cause": "CalcTotal narrows the product with CInt, which overflows above 32767.",
    "primary_location": {"file": "orders/Calc.asp", "start_line": 11, "end_line": 14},
    "evidence": [{"file": "orders/Calc.asp", "start_line": 11, "end_line": 14, "explanation": "CInt narrowing"}],
    "call_chain": ["ProcessOrder", "CalcTotal"],
    "affected_functions": ["CalcTotal"], "affected_files": ["orders/Calc.asp"],
    "fixes": [CALC_FIX],
    "proposed_fix": {"strategy": "Use a wider type", "minimum_safe_change": "Replace CInt with CLng",
                     "code_change": "CalcTotal = CLng(GetPrice(id) * GetQty(id))", "risks": ["CLng also has a limit"]},
    "alternatives": [{"cause": "GetPrice returns bad data", "why_rejected": "returns constant 40000"}],
    "impact": {"level": "medium", "affected_screens": ["Order summary"], "notes": ""},
    "validation_steps": ["Order with price 40000 x qty 2"]})

OPEN_IT = read("orders/Calc.asp", 11, 14)


def test_full_loop_end_to_end(repo, index):
    llm = Scripted(OPEN_IT, FINAL)
    out = investigate({"summary": "List value overflows for large numbers", "description": "wrong total"},
                      index, llm, max_turns=5,
                      reviewer=Scripted(call("submit_review", verdict="supported", reasons=["CInt overflows"])))
    assert out["errors"] == [] and out["steps_used"] == 1
    assert out["status"] == "confirmed" and out["evidence"] and out["call_chain"] == [
        "orders/Calc.asp::ProcessOrder", "orders/Calc.asp::CalcTotal"]
    assert "CLng" in out["proposed_fix"]["code_change"]
    assert "CalcTotal" in llm.text(1)   # observations fed back


def test_llm_failure_is_reported_not_silent(index):
    out = investigate({"summary": "list value overflow"}, index, Scripted(RuntimeError("model not found")))
    assert any("model not found" in e for e in out["errors"])
    assert out["status"] == "analysis_failed"


def test_state_node_contract(repo, monkeypatch):
    monkeypatch.setenv("BASE_ROOT_DIRECTORY", str(repo[0]))
    monkeypatch.setenv("CODE_ANALYSIS_ARTIFACTS_FOLDER", str(repo[1]))
    state = {"ticket_id": "LIST-4317", "jira_raw_data": {"Summary": "List value overflows",
             "Description": "large computed value is converted incorrectly"}}
    out = run_code_analysis(state, Scripted(OPEN_IT, FINAL))
    report = out["code_analysis_report"]
    assert out["route"] == "code_development" and out["needs_code_change"] is True
    # no reviewer was injected, so nothing independent has checked it: never "confirmed"
    assert report["investigation_status"] == "probable" and 0 <= report["confidence"] <= 1
    assert report["evidence"][0]["line_range"] == "11-14"
    assert out["error"] is None


def test_mixed_language_repository_is_indexed(tmp_path):
    root = tmp_path / "mixed"
    root.mkdir()
    (root / "Service.java").write_text("class Service {\n  public int calculate(int value) { return value * 2; }\n}\n", encoding="utf-8")
    (root / "OrderService.cs").write_text("public class OrderService { public int Calculate(int value) { return value * 2; } }", encoding="utf-8")
    (root / "processor.php").write_text("<?php function calculateTotal($value) { return $value * 2; }", encoding="utf-8")
    (root / "processor.ts").write_text("export function calculateTotal(value: number): number { return value * 2; }", encoding="utf-8")

    art = tmp_path / "artifacts"
    RepositoryIndexer(root).save(art)
    index = RepoIndex.load(art, root)

    assert index.file_index["Service.java"]["language"] == "java"
    assert index.file_index["OrderService.cs"]["language"] == "csharp"
    assert index.file_index["processor.php"]["language"] == "php"
    assert index.file_index["processor.ts"]["language"] == "typescript"
    assert "Service.java::calculate" in index.function_index
    assert "processor.php::calculateTotal" in index.function_index
    assert "processor.ts::calculateTotal" in index.function_index


def test_react_and_angular_sources_are_indexed(tmp_path):
    root = tmp_path / "web-app"
    root.mkdir()
    (root / "OrderPanel.tsx").write_text(
        "export function OrderPanel() { return <button onClick={submitOrder}>Submit</button>; }",
        encoding="utf-8",
    )
    (root / "order.component.ts").write_text(
        "@Component({selector: 'order-panel', templateUrl: './order.html'})\n"
        "export class OrderComponent { submitOrder() { return true; } }",
        encoding="utf-8",
    )

    art = tmp_path / "artifacts"
    RepositoryIndexer(root).save(art)
    index = RepoIndex.load(art, root)

    assert index.file_index["OrderPanel.tsx"]["language"] == "typescript"
    assert index.file_index["order.component.ts"]["language"] == "typescript"
    assert "OrderPanel.tsx::OrderPanel" in index.function_index
    assert "order.component.ts::submitOrder" in index.function_index

    # Check that the files are correctly indexed and the functions are detected
    assert index.file_index["OrderPanel.tsx"]["language"] == "typescript"
    assert index.file_index["order.component.ts"]["language"] == "typescript"
    assert "OrderPanel.tsx::OrderPanel" in index.function_index
    assert "order.component.ts::submitOrder" in index.function_index


def test_p2_qualified_and_framework_metadata(tmp_path):
    root = tmp_path / "p2"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src" / "Service.java").write_text(
        "import com.example.Helper;\n"
        "public class Service {\n"
        "  public void run() { Helper.help(); }\n"
        "  public void help() { }\n"
        "}\n",
        encoding="utf-8",
    )
    (root / "src" / "OrderPanel.tsx").write_text(
        "import React from 'react';\nexport function OrderPanel() { return <div />; }",
        encoding="utf-8",
    )

    art = tmp_path / "artifacts"
    RepositoryIndexer(root).save(art)
    index = RepoIndex.load(art, root)

    assert "src::run" in index.qualified_symbols
    assert index.resolve_function("src::run")
    assert "src/Service.java" in index.import_index
    assert any("react" in value["entries"] for value in index.framework_index.values())


# ---- artifact lifecycle tests ------------------------------------------------
def test_artifact_lifecycle_builds_missing_folder(tmp_path):
    root = tmp_path / "Project"
    root.mkdir()
    (root / "main.java").write_text("class Main { void run() {} }", encoding="utf-8")
    art = tmp_path / "Project_artifacts"

    lifecycle = ensure_artifacts(root, art)

    assert lifecycle["action"] == "built"
    assert lifecycle["refreshed"] is True
    assert (art / "file_index.json").is_file()
    assert validate_artifacts(root, art)[0] is True


def test_artifact_lifecycle_loads_unchanged_folder(tmp_path):
    root = tmp_path / "Project"
    root.mkdir()
    (root / "main.asp").write_text("<% Sub Main() %>", encoding="utf-8")
    art = tmp_path / "Project_artifacts"

    assert ensure_artifacts(root, art)["action"] == "built"
    lifecycle = ensure_artifacts(root, art)

    assert lifecycle["action"] == "loaded"
    assert lifecycle["refreshed"] is False


def test_artifact_lifecycle_refreshes_modified_source(tmp_path):
    root = tmp_path / "Project"
    root.mkdir()
    source = root / "main.inc"
    source.write_text("<% Function OldName(x) %>", encoding="utf-8")
    art = tmp_path / "Project_artifacts"

    ensure_artifacts(root, art)
    source.write_text("<%\nFunction NewName(x)\n  NewName = x\nEnd Function\n%>", encoding="utf-8")
    lifecycle = ensure_artifacts(root, art)

    assert lifecycle["action"] == "refreshed"
    assert lifecycle["refreshed"] is True
    index = RepoIndex.load(art, root)
    assert any(value["name"] == "NewName" for value in index.function_index.values())


def test_artifact_lifecycle_rebuilds_corrupt_artifacts(tmp_path):
    root = tmp_path / "Project"
    root.mkdir()
    (root / "main.php").write_text("<?php function process() {} ?>", encoding="utf-8")
    art = tmp_path / "Project_artifacts"

    ensure_artifacts(root, art)
    (art / "file_index.json").write_text("{broken", encoding="utf-8")
    lifecycle = ensure_artifacts(root, art)

    assert lifecycle["action"] == "built"
    assert validate_artifacts(root, art)[0] is True


def test_migrate_flat_artifacts_to_project_subfolder(tmp_path, monkeypatch):
    monkeypatch.delenv("PROJECT_NAME", raising=False)  # a local .env must not rename the folder
    root = tmp_path / "DemoProject"
    root.mkdir()
    (root / "main.java").write_text("class Main { void run() {} }", encoding="utf-8")
    artifact_container = tmp_path / "artifacts"

    RepositoryIndexer(root).save(artifact_container)

    assert migrate_flat_artifacts(root, artifact_container) is True
    project_artifacts = artifact_container / "DemoProject_artifacts"
    assert (project_artifacts / "file_index.json").is_file()
    assert not (artifact_container / "file_index.json").exists()


def test_format_jira_analysis_context_includes_investigation_findings():
    analysis = {
        "issue_summary": {
            "reported_problem": "CInt overflow",
            "affected_area": "orders/Calc.asp",
            "actual_output": "overflow",
            "expected_output": "80000",
        },
        "evidence_analysis": {
            "symptoms": ["total is negative"],
            "errors": ["overflow error"],
            "observations": ["occurs above 32767"],
            "missing_information": ["production data range"],
        },
        "root_cause_analysis": {
            "likely_root_cause": "CInt truncates the product",
            "supporting_evidence": ["CInt appears in CalcTotal"],
            "alternative_hypotheses": ["bad source prices"],
            "confidence": {"confidence_level": "medium", "explanation": "source evidence exists"},
        },
        "recommended_action": {"primary_recommendation": "Use CLng", "risks": ["compatibility"]},
        "verification_plan": {"validation_steps": ["test 40000 x 2"], "regression_checks": ["normal totals"]},
        "documentation_insights": {"relevant_pages": ["Order summary"], "key_findings": ["uses ASP"]},
        "jira_decision": {"issue_scope": "application", "route": "code_analysis", "decision_reason": "application defect"},
    }

    context = _format_jira_analysis_context(analysis)

    assert "JIRA ANALYSIS CONTEXT" in context
    assert "total is negative" in context
    assert "CInt truncates the product" in context
    assert "test 40000 x 2" in context
    assert "hypothesis" in context.lower()


def test_full_loop_receives_rich_jira_context_in_prompt(repo, index):
    llm = Scripted(OPEN_IT, FINAL)
    jira_context = _format_jira_analysis_context({
        "issue_summary": {"reported_problem": "CInt overflow", "affected_area": "orders/Calc.asp"},
        "evidence_analysis": {"symptoms": ["negative total"], "missing_information": ["production range"]},
    })

    investigate({"summary": "List value overflow", "description": "wrong total", "extra": jira_context},
               index, llm, max_turns=5)

    assert "JIRA ANALYSIS CONTEXT" in llm.text(0)
    assert "negative total" in llm.text(0)
    assert "production range" in llm.text(0)
