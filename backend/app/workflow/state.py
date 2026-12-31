from typing import TypedDict, Optional, List, Dict, Any, Annotated
import operator

def merge_step_outputs(left: Optional[Dict[str, Any]], right: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    res = dict(left or {})
    if right:
        res.update(right)
    return res


def merge_approval_queue(left: Optional[List[str]], right: Optional[List[str]]) -> List[str]:
    ordered = []
    seen = set()
    for chunk in (left or [], right or []):
        for item in chunk:
            if item and item not in seen:
                ordered.append(item)
                seen.add(item)
    return ordered


def merge_agent_durations(left: Optional[Dict[str, int]], right: Optional[Dict[str, int]]) -> Dict[str, int]:
    res = dict(left or {})
    if right:
        res.update(right)
    return res


def take_latest_step(left: Optional[str], right: Optional[str]) -> str:
    return right if right is not None else (left or "")

class AgentState(TypedDict, total=False):
    ticket_id: str
    workflow_run_id: str
    git_integration_enabled: bool
    repo_root: str
    repository_root: str
    git_repository_path: str
    git_workspace_path: str
    git_repository_url: str
    git_base_branch: str
    git_base_sha: str
    git_repository_ready: bool
    git_setup_error: Optional[str]
    git_ticket_branch: str
    git_stp_preview_verified: bool
    git_publish: Dict[str, Any]
    hitl_mode: str  # "STEP_BY_STEP"
    hitl_approved_steps: List[str]
    
    # Node outputs & artifacts
    jira_raw_data: Optional[Dict[str, Any]]
    analysis_report: Optional[Dict[str, Any]]
    issue_scope: Optional[str]
    route: Optional[str]
    decision_reason: Optional[str]
    code_analysis_report: Optional[Dict[str, Any]]
    needs_code_change: bool
    code_patch: Optional[Dict[str, Any]]
    review_feedback: Optional[Dict[str, Any]]
    rework_count: int
    stp_plan: Optional[Dict[str, Any]]
    stp_execution_report: Optional[Dict[str, Any]]
    jira_closure_status: Optional[Dict[str, Any]]
    llm_usage: Optional[Dict[str, Any]]
    run_llm_usage: Optional[Dict[str, Any]]
    agent_durations: Annotated[Dict[str, int], merge_agent_durations]
    run_started_at: str
    run_finished_at: Optional[str]
    
    # Progress & Logging with reducers for parallel branch support
    logs: Annotated[List[str], operator.add]
    completed_steps: Annotated[List[str], operator.add]
    step_outputs: Annotated[Dict[str, Any], merge_step_outputs]
    branch_status: Annotated[Dict[str, str], merge_step_outputs]
    approval_queue: Annotated[List[str], merge_approval_queue]
    current_step: Annotated[str, take_latest_step]
    next_nodes: Annotated[List[str], merge_approval_queue]

    pending_approval: Optional[str]
    pending_retry: Optional[str]
    human_decision: Annotated[Optional[str], take_latest_step]
    approval_next: Optional[str]
    rerun_agent: str
    rerun_feedback: str
    rerun_previous_output: Optional[Any]
    # Every output a rerun or rework replaced, per agent, oldest first.
    output_history: Dict[str, List[Dict[str, Any]]]
    error: Optional[str]

    # Code Review input selection fields (state is the upstream workflow default)
    code_review_input_mode: str
    code_review_repository_path: str
    code_review_codebase_folder: str
    code_review_base_branch: str
    code_review_source_branch: str
    code_review_ticket_json: Optional[Dict[str, Any] | str]
    code_review_json_report: Optional[Dict[str, Any] | str]
