"""Side effects that run when a step is approved: applying the code patch and publishing the closure."""

import os
from datetime import datetime
from pathlib import Path
from typing import Dict

from fastapi import HTTPException

from app.agents.code_development.agent import CodingAgent, PatchProposal
from app.agents.jira_closure.agent import reviewed_comment
from app.services.jira_publish import JiraPublishError, publish_closure


def _approval_repo_root(current_values: Dict[str, object]) -> Path:
    report = current_values.get("code_analysis_report")
    report = report if isinstance(report, dict) else {}
    root = report.get("repo_root") or report.get("repository_root") or os.getenv("BASE_ROOT_DIRECTORY")
    if not isinstance(root, str) or not root.strip():
        raise HTTPException(status_code=409, detail="Application root is not configured.")
    return Path(root).expanduser().resolve()


def apply_approved_code_patch(current_values: Dict[str, object], ticket_id: str) -> Dict[str, object]:
    code_patch = current_values.get("code_patch")
    code_analysis_report = current_values.get("code_analysis_report")

    if not isinstance(code_patch, dict):
        raise HTTPException(status_code=409, detail="Code Development patch is missing from workflow state.")
    if code_patch.get("patch_applied") is True:
        return code_patch

    patch_data = code_patch.get("patch")
    patched_files = code_patch.get("patched_files")
    if not isinstance(patch_data, dict):
        raise HTTPException(status_code=409, detail="Approved patch proposal is missing.")
    if not isinstance(patched_files, list) or not patched_files:
        raise HTTPException(status_code=409, detail="Approved patch target file is missing.")

    # Newer proposals list one patch per file; older ones only have the single "patch".
    entries = code_patch.get("patches")
    if not isinstance(entries, list) or not entries:
        entries = [{"file_path": patched_files[0].get("file_path") if isinstance(patched_files[0], dict) else None,
                    "patch": patch_data}]

    report = code_analysis_report if isinstance(code_analysis_report, dict) else {}
    repo_root_value = report.get("repo_root") or report.get("repository_root")
    if not isinstance(repo_root_value, str) or not repo_root_value.strip():
        repo_root_value = os.getenv("BASE_ROOT_DIRECTORY")
    if not isinstance(repo_root_value, str) or not repo_root_value.strip():
        raise HTTPException(status_code=409, detail="Application root is not configured.")

    repo_root = Path(repo_root_value).expanduser().resolve()
    targets = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("file_path"), str):
            raise HTTPException(status_code=409, detail="Approved patch target file is invalid.")
        target_path = Path(entry["file_path"]).expanduser()
        if not target_path.is_absolute():
            target_path = repo_root / target_path
        target_path = target_path.resolve()

        try:
            target_path.relative_to(repo_root)
        except ValueError:
            raise HTTPException(status_code=400, detail="Approved patch target is outside the application root.")

        if not target_path.is_file():
            raise HTTPException(status_code=404, detail="Approved patch target file was not found.")
        try:
            targets.append((target_path, PatchProposal.model_validate(entry.get("patch"))))
        except Exception as exc:
            raise HTTPException(status_code=409, detail=f"Approved patch proposal is invalid: {exc}")

    try:
        # All files or none: a failure part way restores the files already written.
        application_result = CodingAgent().apply_patch_set(
            targets,
            backup_root=repo_root / "backup",
            ticket_id=ticket_id,
            repo_root=repo_root,
        )
    except Exception as exc:
        raise HTTPException(status_code=409, detail=f"Patch application failed: {exc}")

    updated_patch = dict(code_patch)
    updated_patch.update(application_result)
    updated_patch["status"] = "APPLIED"
    updated_patch["patched_file"] = str(targets[0][0])
    return updated_patch


def publish_approved_closure(
    current_values: Dict[str, object], ticket_id: str, thread_id: str, edited_comment: str | None = None
) -> Dict[str, object]:
    """Post the approved summary to Jira. Raises before the run resumes, so a failure can be retried."""
    status = current_values.get("jira_closure_status")
    if not isinstance(status, dict) or not status.get("comment"):
        raise HTTPException(status_code=409, detail="The closure summary is missing from this run.")
    try:
        published = publish_closure(
            ticket_id,
            reviewed_comment(str(status["comment"]), edited_comment),
            thread_id[:8],
            status.get("target_status"),
        )
    except JiraPublishError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return {
        **status,
        "posted": True,
        "comment_posted": published["comment"],
        "new_status": published["status"],
        "posted_at": datetime.now().isoformat(),
    }
