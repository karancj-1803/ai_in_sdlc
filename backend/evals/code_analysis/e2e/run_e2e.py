"""End to end: ticket -> Jira Analysis -> Code Analysis -> Code Development -> approve and apply -> check.

Uses the real model and the real agents. The demo applications are copied first; patches are
applied to the copy, so the originals never change. Cases already recorded are skipped.

    backend/.venv/Scripts/python.exe backend/evals/code_analysis/e2e/run_e2e.py [--cases ASP-TAX PY ...]
"""
import argparse
import contextlib
import io
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
EVALS = HERE.parent
LOCAL = EVALS / "local"
WORK = LOCAL / "work_e2e"
sys.path[:0] = [str(HERE), str(EVALS), str(ROOT / "backend")]

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / "backend" / ".env")
load_dotenv(ROOT / ".env")

import big_project  # noqa: E402
import run_eval  # noqa: E402
from cases import CASES  # noqa: E402

RESULTS = LOCAL / "e2e_results.json"
ANSWER_KEY = re.compile(r"BUG[ -]?(DEMO|\d)|BUG-\d+")


def source_repo(name: str) -> Path:
    """A pristine copy of the application with its answer key (BUG comments, docs) removed."""
    target = WORK / "source" / name
    if target.exists():
        return target
    if name == "react":
        shutil.copytree(run_eval.build_repo("small"), target)
    elif name == "asp":
        shutil.copytree(ROOT / "demo_application", target,
                        ignore=shutil.ignore_patterns("*.md", "fixtures", "backup"))
        for path in target.rglob("*"):
            if path.is_file() and path.suffix.lower() in (".asp", ".inc", ".js", ".css", ".sql", ".asa", ".config"):
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
                path.write_text("".join(l for l in lines if not ANSWER_KEY.search(l)), encoding="utf-8")
    elif name == "big":
        big_project.write(target)
    return target


def changed_files(pristine: Path, patched: Path) -> list:
    out = []
    for path in patched.rglob("*"):
        if path.is_file() and "backup" not in path.relative_to(patched).parts and not path.name.endswith(".tmp"):
            rel = path.relative_to(patched)
            original = pristine / rel
            if not original.exists() or original.read_bytes() != path.read_bytes():
                out.append(rel.as_posix())
    return sorted(out)


def ticket_for(case: dict) -> dict:
    if case["repo"] == "react":
        return run_eval.fetch_ticket(case["id"])
    return {"Ticket Id": case["id"], "Project": "DEMO", "Summary": case["summary"],
            "Description": case["description"], "Status": "To Do", "Type": "Bug",
            "Priority": "Medium", "Due Date": "", "Attachment": [], "Comments": []}


def run_case(case: dict) -> dict:
    from app.agents.code_analysis_agent.code_analysis import run_code_analysis
    from app.agents.code_development.agent import CodingAgent
    from app.main import apply_approved_code_patch

    pristine = source_repo(case["repo"])
    repo = WORK / "cases" / case["id"] / "repo"
    shutil.rmtree(repo.parent, ignore_errors=True)
    shutil.copytree(pristine, repo)
    os.environ.update(BASE_ROOT_DIRECTORY=str(repo), PROJECT_NAME=case["id"].lower(),
                      CODE_ANALYSIS_ARTIFACTS_FOLDER=str(WORK / "cases" / case["id"] / "artifacts"))
    ticket = ticket_for(case)
    started = time.time()
    record = {"repo": case["repo"], "kind": case["kind"]}

    analysis = run_eval.jira_analysis(case["id"], ticket, "jira")
    state = {"ticket_id": case["id"], "jira_raw_data": ticket, "analysis_report": analysis}
    for attempt in range(3):  # quota errors are not wrong answers: wait and try again
        with contextlib.redirect_stdout(io.StringIO()):
            out = run_code_analysis(state, None)
        report = out.get("code_analysis_report") or {}
        if report.get("investigation_status") != "analysis_failed":
            break
        record.setdefault("retries", []).append((report.get("decision_reason") or "")[:120])
        time.sleep(75)
    problem = report.get("single_problem_file") or {}
    record.update({
        "analysis_status": report.get("investigation_status"), "confidence": report.get("confidence"),
        "review": (report.get("review") or {}).get("verdict"),
        "change_required": report.get("code_change_required"),
        "problem_file": problem.get("file"), "problem_lines": problem.get("line_range"),
        "fix_files": sorted({f["file"] for f in report.get("fixes") or []}),
        "tokens": (report.get("llm_usage") or {}).get("total_tokens"),
        "model_calls": (report.get("llm_usage") or {}).get("call_count"),
        "notes": [n for n in report.get("notes", []) if n.startswith(("ERROR", "Fix rejected", "Reviewer"))][:4],
    })

    if report.get("investigation_status") == "analysis_failed":
        record.update(stage="analysis", fixed=False, problems=["analysis failed: " + (report.get("decision_reason") or "")[:200]])
    elif not out.get("needs_code_change"):
        record.update(stage="analysis", fixed=False, problems=["analysis said no code change is needed"])
    else:
        dev_state = {"ticket_id": case["id"], "code_analysis_report": report}
        with contextlib.redirect_stdout(io.StringIO()):
            dev = CodingAgent().execute(dev_state)
        patch = dev.get("code_patch")
        if not patch:
            record.update(stage="development", fixed=False, problems=["no patch: " + str(dev.get("error"))[:200]])
        else:
            record.update(patch_source=(patch.get("validation") or {}).get("source"),
                          patch_files=[Path(p["file_path"]).name for p in patch["patched_files"]],
                          unpatched=[f.get("problem") for f in patch.get("remaining_fixes") or []])
            try:
                apply_approved_code_patch({"code_patch": patch, "code_analysis_report": report}, case["id"])
                record["applied"] = True
            except Exception as exc:  # HTTPException carries the reason in .detail
                record.update(stage="apply", applied=False, fixed=False,
                              problems=["apply failed: " + str(getattr(exc, "detail", exc))[:200]])
    if "problems" not in record:
        changed = changed_files(pristine, repo)
        problems = list(case["check"](repo))
        if len(changed) < case["min_files"]:
            problems.append(f"changed {len(changed)} file(s), the defect needs {case['min_files']}")
        record.update(stage="checked", changed=changed, problems=problems, fixed=not problems)
    record["seconds"] = round(time.time() - started, 1)
    return record


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", nargs="+", default=list(CASES))
    parser.add_argument("--pause", type=float, default=8)
    args = parser.parse_args()
    LOCAL.mkdir(exist_ok=True)
    results = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
    for case_id in args.cases:
        if case_id in results:
            continue
        results[case_id] = run_case(CASES[case_id])
        RESULTS.write_text(json.dumps(results, indent=2), encoding="utf-8")
        r = results[case_id]
        print(f"{case_id:13} fixed={r['fixed']!s:5} stage={r['stage']:11} status={r['analysis_status']} "
              f"review={r['review']} conf={r['confidence']} calls={r['model_calls']} {r['seconds']}s "
              f"files={r.get('changed')} {r['problems'][:1]}", flush=True)
        time.sleep(args.pause)


if __name__ == "__main__":
    main()
