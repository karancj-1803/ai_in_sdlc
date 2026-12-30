"""Changes a person can make at an approval gate, applied to the workflow state before the run resumes.

Each function takes the current state values and returns the updated artifact. It raises
ApprovalEditError (a 4xx for the API) when an edit is not acceptable, so a bad edit is
refused instead of silently dropped.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List

MAX_GUIDANCE_CHARS = 4000


class ApprovalEditError(Exception):
    def __init__(self, message: str, status_code: int = 422) -> None:
        super().__init__(message)
        self.status_code = status_code


# --- Code analysis: guidance notes for code development -------------------------------------

def apply_code_analysis_guidance(report: Any, guidance: str) -> Dict[str, Any]:
    """Store the reviewer's notes on the analysis report. Code development adds them to its prompt."""
    if not isinstance(report, dict):
        raise ApprovalEditError("Code analysis report is missing from the workflow state.", 409)
    text = str(guidance or "").strip()
    if len(text) > MAX_GUIDANCE_CHARS:
        raise ApprovalEditError(f"Guidance is too long; keep it under {MAX_GUIDANCE_CHARS} characters.")
    updated = dict(report)
    if text:
        updated["user_guidance"] = text
    else:
        updated.pop("user_guidance", None)  # clearing the box removes earlier notes
    return updated


# --- Code development: edit the proposed replacement code -----------------------------------

def apply_code_development_edits(code_patch: Any, edits: List[Dict[str, Any]], repo_root: Path) -> Dict[str, Any]:
    """Replace new_code in the proposed changes, check the result, and rebuild the diffs.

    edits: [{"file_path": <path shown in the UI>, "changes": [{"index": 0, "new_code": "..."}]}]
    Only new_code can change. old_code stays what the file really contains, so an edit can never
    point the patch at different text.
    """
    from app.agents.code_development.agent import CodingAgent, PatchProposal

    if not isinstance(code_patch, dict):
        raise ApprovalEditError("Code Development patch is missing from workflow state.", 409)
    if code_patch.get("patch_applied") is True:
        raise ApprovalEditError("This patch was already applied and can no longer be edited.", 409)
    patches = code_patch.get("patches")
    if not isinstance(patches, list) or not patches:
        raise ApprovalEditError("This patch has no editable changes.", 409)

    agent = CodingAgent()
    repo_root = Path(repo_root).expanduser().resolve()

    def shown_path(entry: Dict[str, Any]) -> str:
        return agent._display_path(Path(entry["file_path"]), str(repo_root))

    by_path = {shown_path(entry): index for index, entry in enumerate(patches)}
    new_patches = [dict(entry) for entry in patches]
    touched: set[int] = set()

    for edit in edits:
        index = by_path.get(str(edit.get("file_path")))
        if index is None:
            raise ApprovalEditError(f"The patch has no file '{edit.get('file_path')}'.")
        proposal = PatchProposal.model_validate(new_patches[index]["patch"])
        for change_edit in edit.get("changes") or []:
            position = change_edit.get("index")
            new_code = change_edit.get("new_code")
            if not isinstance(position, int) or not 0 <= position < len(proposal.changes):
                raise ApprovalEditError(f"'{edit.get('file_path')}' has no change number {position}.")
            if not isinstance(new_code, str):
                raise ApprovalEditError("new_code must be text.")
            proposal.changes[position].new_code = new_code
        new_patches[index] = {**new_patches[index], "patch": proposal.model_dump(), "source": "edited"}
        touched.add(index)

    patched_files: List[Dict[str, str]] = []
    warnings: List[str] = []
    match_count = 0
    for index, entry in enumerate(new_patches):
        path = Path(entry["file_path"])
        proposal = PatchProposal.model_validate(entry["patch"])
        result = agent.validate_patch(proposal, path)
        if index in touched and not result.valid:
            raise ApprovalEditError(f"{shown_path(entry)}: " + " ".join(result.errors))
        match_count += result.match_count
        checked = agent.validate_structure(
            path, agent._read_text_with_encoding(path)[0], agent.apply_changes_for_preview(path, proposal))
        warnings += [f"{path.name}: {w}" if len(new_patches) > 1 else w for w in checked["warnings"]]
        display = shown_path(entry)
        patched_files.append({"file_path": display, "diff": agent.generate_diff(path, proposal, display)})

    updated = dict(code_patch)
    updated["patches"] = new_patches
    updated["patched_files"] = patched_files
    updated["patch"] = new_patches[0]["patch"]
    updated["edited_by_user"] = True
    updated["validation"] = {
        **(code_patch.get("validation") or {}),
        "match_count": match_count,
        "structural_warnings": warnings,
        "source": "edited",
    }
    return updated


# --- STP preparation: add a test case --------------------------------------------------------

def _next_tc_no(existing: List[Dict[str, Any]]) -> str:
    highest = 0
    taken = set()
    for case in existing:
        number = str(case.get("tc_no") or "").strip()
        taken.add(number)
        match = re.search(r"(\d+)\s*$", number)
        if match:
            highest = max(highest, int(match.group(1)))
    candidate = highest + 1
    while f"TC{candidate:03d}" in taken:
        candidate += 1
    return f"TC{candidate:03d}"


def build_user_test_case(raw: Dict[str, Any], existing: List[Dict[str, Any]]) -> Dict[str, Any]:
    description = str(raw.get("description") or "").strip()
    expected = str(raw.get("expected_result") or "").strip()
    steps = [str(s).strip() for s in (raw.get("steps") or []) if str(s).strip()]
    if not description:
        raise ApprovalEditError("A test case needs a description.")
    if not expected:
        raise ApprovalEditError("A test case needs an expected result.")
    if not steps:
        raise ApprovalEditError("A test case needs at least one step.")
    priority = str(raw.get("priority") or "medium").strip().lower()
    if priority not in {"critical", "high", "medium", "low"}:
        priority = "medium"
    # The last step carries the expected outcome, so the executor knows what to check. Steps carry
    # no exact actions: the execution agent plans them on the live page, as it does for any step
    # the plan left as intent only.
    execution_steps = [{"phase": "test", "step": s, "data": {}, "expected": "", "actions": None} for s in steps]
    execution_steps[-1]["expected"] = expected
    return {
        "tc_no": _next_tc_no(existing),
        "precondition": str(raw.get("precondition") or "").strip() or "None",
        "description": description,
        "expected_result": expected,
        "requires_setup": False,
        "priority": priority,
        "execution_steps": execution_steps,
        "brs": "", "use_case": "", "vps": "", "xqt": "", "passed": "", "failed": "",
        "regression": "", "regression_tested": "", "notes": "Added manually", "trs": "", "rfc": "",
        "source": "user",
    }


def apply_stp_test_cases(stp_plan: Any, new_cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Append test cases to the plan and rebuild the workbook, so the file matches the plan."""
    from app.agents.stp_preparation.agent import generate_workbook

    if not isinstance(stp_plan, dict) or not isinstance(stp_plan.get("test_cases"), list):
        raise ApprovalEditError("The STP plan is missing from the workflow state.", 409)
    cases = list(stp_plan["test_cases"])
    for raw in new_cases:
        cases.append(build_user_test_case(raw, cases))

    updated = dict(stp_plan)
    updated["test_cases"] = cases
    try:
        output_path = generate_workbook(
            requirement="", output_path=Path(str(stp_plan.get("output_path") or "")) if stp_plan.get("output_path") else None,
            data=updated,
        )
    except Exception as exc:  # the workbook may be open in Excel, or the template missing
        raise ApprovalEditError(f"The test case could not be added to the workbook: {exc}", 500)
    updated["output_path"] = str(output_path)
    updated["artifact_path"] = str(output_path)
    return updated
