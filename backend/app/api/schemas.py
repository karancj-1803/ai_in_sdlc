"""Request bodies accepted by the API."""

from typing import Dict, List, Literal

from pydantic import BaseModel, Field


class ApproveWorkflowRequest(BaseModel):
    ticket_id: str
    thread_id: str | None = None
    decision: Literal["approved", "approve", "rejected", "reject", "rework"]
    approval_text: str | None = None
    jira_ingestion_edits: Dict[str, object] | None = None
    jira_analysis_edits: Dict[str, object] | None = None
    # Notes for code development, written while reviewing the code analysis.
    code_analysis_guidance: str | None = None
    # [{"file_path": ..., "changes": [{"index": 0, "new_code": "..."}]}] for the proposed patch.
    code_development_edits: List[Dict[str, object]] | None = None
    # Test cases added by hand while reviewing the STP:
    # [{"description", "precondition", "steps": [...], "expected_result", "priority"}]
    stp_new_test_cases: List[Dict[str, object]] | None = None
    # The reviewer's own points, added under the closure summary on the ticket.
    jira_closure_comment: str | None = None


class RerunWorkflowRequest(BaseModel):
    ticket_id: str
    thread_id: str | None = None
    rerun_reason: str | None = Field(default=None, max_length=2000)


class GitHubActionRequest(BaseModel):
    action: Literal["commit", "push", "create_pr", "merge"]


class SettingsUpdateRequest(BaseModel):
    values: Dict[str, object] = Field(default_factory=dict)
    clear_secrets: List[str] = Field(default_factory=list)
