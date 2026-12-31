from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import interrupt, Command
from langgraph.errors import GraphInterrupt
from time import perf_counter
from datetime import datetime, timezone
from pathlib import Path
import os
import shutil

from app.workflow.state import AgentState
from app.runs.events import publish_current_run_event, run_event_context
from app.runs.store import RunStore
from app.core.terminal_logging import agent_terminal_context, log_agent_file, log_agent_terminal
from app.llm.usage import merge_llm_usage, normalize_llm_usage
from app.github_integration import (
    GitHubIntegrationError,
    create_ticket_branch,
    prepare_git_repository,
)

MAX_REWORK_ATTEMPTS = 3


def _snapshot_agent_input(agent_name: str, state: AgentState):
    ticket_id = state.get("ticket_id")
    if agent_name == "jira_ingestion":
        return {"ticket_id": ticket_id}
    if agent_name == "jira_analysis":
        return {
            "ticket_id": ticket_id,
            "jira_raw_data": state.get("jira_raw_data"),
        }
    if agent_name == "code_analysis":
        return {
            "ticket_id": ticket_id,
            "jira_raw_data": state.get("jira_raw_data"),
            "analysis_report": state.get("analysis_report"),
        }
    if agent_name == "code_development":
        return {
            "ticket_id": ticket_id,
            "code_analysis_report": state.get("code_analysis_report"),
            "needs_code_change": state.get("needs_code_change"),
            "code_patch": state.get("code_patch"),
            "review_feedback": state.get("review_feedback"),
            "rework_count": state.get("rework_count", 0),
        }
    if agent_name == "code_review":
        return {
            "ticket_id": ticket_id,
            "code_patch": state.get("code_patch"),
        }
    if agent_name == "stp_preparation":
        return {
            "ticket_id": ticket_id,
            "jira_raw_data": state.get("jira_raw_data"),
            "analysis_report": state.get("analysis_report"),
            "issue_scope": state.get("issue_scope"),
            "review_feedback": state.get("review_feedback"),
            "decision_reason": state.get("decision_reason"),
        }
    if agent_name == "stp_execution":
        return {
            "ticket_id": ticket_id,
            "stp_plan": state.get("stp_plan"),
        }
    if agent_name == "jira_closure":
        return {
            "ticket_id": ticket_id,
            "stp_execution_report": state.get("stp_execution_report"),
            "code_patch": state.get("code_patch"),
            "review_feedback": state.get("review_feedback"),
        }
    if agent_name == "human_approval":
        return {
            "ticket_id": ticket_id,
            "pending_approval": state.get("pending_approval"),
        }
    if state.get("rerun_agent") == agent_name:
        return {
            "ticket_id": ticket_id,
            "rerun_feedback": state.get("rerun_feedback") or "",
        }
    return {"ticket_id": ticket_id}


from app.agents.jira_ingestion.agent import run_jira_ingestion
from app.agents.jira_analysis.agent import run_jira_analysis
from app.agents.code_analysis_agent.code_analysis import run_code_analysis
from app.agents.code_development.agent import run_code_development
from app.agents.code_review.agent import run_code_review
from app.agents.stp_preparation.agent import run_stp_preparation
from app.agents.stp_execution_agent.stp_execution import run_stp_execution
from app.agents.jira_closure.agent import run_jira_closure


def prepare_git_repository_node(state: AgentState) -> dict:
    if not state.get("git_integration_enabled"):
        raise ValueError("Git repository preparation was requested while GitHub integration is disabled.")

    try:
        repository_path = os.getenv("BASE_ROOT_DIRECTORY", "").strip()
        workspace = prepare_git_repository(
            repository_path=repository_path,
            repository_url=os.getenv("GITHUB_REPO_URL", ""),
            base_branch=os.getenv("GITHUB_BASE_BRANCH", "master"),
            run_id=str(state.get("workflow_run_id") or ""),
        )
        target_directory_value = os.getenv("GITHUB_TARGET_DIRECTORY", "react-bug-demo").strip()
        if not target_directory_value:
            raise ValueError("GITHUB_TARGET_DIRECTORY must identify the application subdirectory.")

        repository_root = Path(workspace["workspace_path"]).resolve()
        target_root = (repository_root / target_directory_value).resolve()
        try:
            target_root.relative_to(repository_root)
        except ValueError as exc:
            raise ValueError("GITHUB_TARGET_DIRECTORY must stay inside the configured repository.") from exc
        if target_root == repository_root:
            raise ValueError("GITHUB_TARGET_DIRECTORY must identify a subdirectory, not the repository root.")
        if not target_root.is_dir():
            raise ValueError(f"GitHub target directory does not exist: {target_root}")
    except (GitHubIntegrationError, OSError, ValueError) as exc:
        message = f"Git repository setup failed: {exc}"
        return {
            "git_repository_ready": False,
            "git_setup_error": str(exc),
            "error": message,
            "current_step": "code_analysis",
            "logs": [f"[GitHub] {message}"],
        }

    return {
        "repo_root": str(target_root),
        "repository_root": str(target_root),
        "git_repository_path": workspace["repository_path"],
        "git_workspace_path": workspace["workspace_path"],
        "git_repository_url": workspace["repository_url"],
        "git_base_branch": workspace["base_branch"],
        "git_base_sha": workspace["base_sha"],
        "git_repository_ready": True,
        "git_setup_error": None,
        "logs": [
            f"[GitHub] Updated the local {workspace['base_branch']} branch to {workspace['base_sha'][:12]}."
        ],
        "current_step": "code_analysis",
        "error": None,
    }


def create_ticket_branch_node(state: AgentState) -> dict:
    if not state.get("git_integration_enabled"):
        raise ValueError("Ticket branch creation was requested while GitHub integration is disabled.")
    try:
        if not state.get("git_repository_ready"):
            raise ValueError("The Git repository was not prepared before ticket branch creation.")
        repository_path = str(state.get("git_workspace_path") or "")
        base_branch = str(state.get("git_base_branch") or "")
        base_sha = str(state.get("git_base_sha") or "")
        if not repository_path or not base_branch or not base_sha:
            raise ValueError("The prepared repository path, base branch, and base commit are required.")
        branch = create_ticket_branch(
            repository_path=repository_path,
            ticket_id=str(state.get("ticket_id") or "UNKNOWN"),
            run_id=str(state.get("workflow_run_id") or ""),
            branch_prefix=os.getenv("GITHUB_BRANCH_PREFIX", "ai-sdlc"),
            base_branch=base_branch,
            expected_base_sha=base_sha,
        )
    except (GitHubIntegrationError, OSError, ValueError) as exc:
        message = f"Ticket branch creation failed: {exc}"
        return {
            "git_setup_error": str(exc),
            "error": message,
            "current_step": "code_development",
            "logs": [f"[GitHub] {message}"],
        }

    return {
        "git_ticket_branch": branch,
        "git_setup_error": None,
        "logs": [f"[GitHub] Created and checked out ticket branch {branch}."],
        "current_step": "code_development",
        "error": None,
    }


def _human_approval_decision(result):
    if isinstance(result, Command):
        update = getattr(result, "update", None) or {}
        if isinstance(update, dict):
            return update.get("human_decision")
        return None
    if isinstance(result, dict):
        return result.get("human_decision")
    return None


def _keep_workbook(output: dict) -> dict:
    """The next STP preparation overwrites the workbook, so the replaced one gets its own copy."""
    source = Path(str(output.get("output_path") or ""))
    if not source.is_file():
        return output
    version = 1
    while (copy := source.with_name(f"{source.stem}_v{version}{source.suffix}")).exists():
        version += 1
    try:
        shutil.copy2(source, copy)
    except OSError as exc:
        log_agent_terminal("stp_preparation", "warning", error=f"Could not keep the earlier workbook: {exc}")
        return output
    return {**output, "output_path": str(copy), "artifact_path": str(copy)}


def _replaced_output(agent_name: str, state: AgentState):
    """The history entry for the output this run of the agent is about to replace, if there is one."""
    output = (state.get("step_outputs") or {}).get(agent_name)
    if output is None:
        return None
    if agent_name == "stp_preparation" and isinstance(output, dict):
        output = _keep_workbook(output)
    rerun = state.get("rerun_agent") == agent_name
    return {
        "output": output,
        "kind": "rerun" if rerun else "rework" if state.get("rework_count") else "retry",
        "reason": (state.get("rerun_feedback") or "") if rerun else "",
        "replaced_at": datetime.now(timezone.utc).isoformat(),
    }


def wrap_agent_node(agent_name: str, node_fn, event_store: RunStore | None = None):
    def invoke(state: AgentState):
        ticket_id = state.get("ticket_id")
        agent_input = _snapshot_agent_input(agent_name, state)

        if agent_name == "human_approval":
            log_agent_terminal(agent_name, "requested", ticket_id)
            log_agent_file(agent_name, "requested", ticket_id)
        else:
            log_agent_terminal(agent_name, "start", ticket_id)
            log_agent_file(agent_name, "start", ticket_id, input_data=agent_input)
            publish_current_run_event(
                "agent_started",
                {
                    "agent": agent_name,
                    "ticket_id": ticket_id,
                    "started_at": datetime.now(timezone.utc).isoformat(),
                    "message": f"[{agent_name.replace('_', ' ').title()}] started",
                },
            )
        # Taken before the agent runs, while the files it points to are still the old ones.
        replaced = None if agent_name == "human_approval" else _replaced_output(agent_name, state)
        try:
            started_at = perf_counter()
            result = node_fn(state)
            duration_ms = max(0, round((perf_counter() - started_at) * 1000))
            # Reruns and reworks add up, so the screen needs both this attempt and the total.
            total_ms = int((state.get("agent_durations") or {}).get(agent_name) or 0) + duration_ms
            if agent_name != "human_approval":
                publish_current_run_event(
                    "agent_finished",
                    {"agent": agent_name, "duration_ms": duration_ms, "total_ms": total_ms},
                )
            if isinstance(result, dict):
                if agent_name == "jira_closure":
                    run_usage = state.get("run_llm_usage") or result.get("run_llm_usage") or {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "call_count": 0, "by_agent": {}}
                    own_usage = result.get("llm_usage")
                    if own_usage and own_usage.get("total_tokens"):
                        run_usage = merge_llm_usage(run_usage, agent_name, normalize_llm_usage(own_usage))
                    result["run_llm_usage"] = run_usage
                    result["llm_usage"] = {"overall": run_usage, "by_agent": run_usage.get("by_agent") or {}}
                    closure_status = result.get("jira_closure_status")
                    if isinstance(closure_status, dict):
                        closure_status["llm_usage"] = result["llm_usage"]
                        closure_status["run_llm_usage"] = run_usage
                else:
                    agent_usage = result.get("llm_usage")
                    if agent_usage is None:
                        step_outputs = result.get("step_outputs") or {}
                        agent_artifact = step_outputs.get(agent_name)
                        if isinstance(agent_artifact, dict):
                            agent_usage = agent_artifact.get("llm_usage") or agent_artifact.get("llmUsage")
                    if agent_usage is not None:
                        agent_usage = normalize_llm_usage(agent_usage)
                        result["llm_usage"] = agent_usage
                        run_usage = merge_llm_usage(state.get("run_llm_usage"), agent_name, agent_usage)
                        result["run_llm_usage"] = run_usage
                result["agent_durations"] = {
                    **(state.get("agent_durations") or {}),
                    agent_name: total_ms,
                }
                if replaced and agent_name in (result.get("step_outputs") or {}):
                    history = state.get("output_history") or {}
                    result["output_history"] = {**history, agent_name: [*history.get(agent_name, []), replaced]}
            elif agent_name == "human_approval" and isinstance(result, Command):
                update = dict(getattr(result, "update", None) or {})
                update["agent_durations"] = {
                    **(state.get("agent_durations") or {}),
                    agent_name: duration_ms,
                }
                if update.get("current_step") == "completed" or update.get("human_decision") == "rejected":
                    update["run_finished_at"] = datetime.now(timezone.utc).isoformat()
                result = Command(goto=result.goto, update=update)
            if agent_name == "human_approval":
                decision = _human_approval_decision(result)
                # The node runs again on resume, so it reports the decision, never the wait.
                subject = str(state.get("pending_retry") or state.get("pending_approval") or "the step")
                subject = subject.replace("_", " ").title().replace("Stp", "STP")
                reply = {"approved": "Approved", "rejected": "Rejected", "rerun": "Rerun requested for",
                         "rework": "Rework requested after"}.get(decision)
                if reply:
                    publish_current_run_event("log", {"message": f"[Human Approval] {reply} {subject}"})
                if decision in {"approved", "rejected"}:
                    log_agent_terminal(agent_name, decision, ticket_id)
                    log_agent_file(agent_name, decision, ticket_id)
                else:
                    log_agent_terminal(agent_name, "complete", ticket_id)
                    log_agent_file(agent_name, "end", ticket_id)
                return result

            if isinstance(result, dict) and result.get("error"):
                error = str(result["error"])
                log_agent_terminal(agent_name, "error", ticket_id, error=error)
                log_agent_file(agent_name, "error", ticket_id, error=error)
                publish_current_run_event(
                    "log",
                    {"message": f"[{agent_name.replace('_', ' ').title()}] failed"},
                )
            elif isinstance(result, dict) and result.get("pending_approval") == agent_name:
                log_agent_terminal(agent_name, "drafted", ticket_id)
                log_agent_file(agent_name, "drafted", ticket_id)
                publish_current_run_event(
                    "log",
                    {
                        "message": (
                            f"[{agent_name.replace('_', ' ').title()}] "
                            "generated a draft awaiting approval"
                        )
                    },
                )
            else:
                log_agent_terminal(agent_name, "complete", ticket_id)
                log_agent_file(agent_name, "end", ticket_id)
                publish_current_run_event(
                    "log",
                    {"message": f"[{agent_name.replace('_', ' ').title()}] completed"},
                )
            if isinstance(result, dict) and state.get("rerun_agent") == agent_name:
                result["rerun_agent"] = ""
                result["rerun_feedback"] = ""
                result["rerun_previous_output"] = None
            return result
        except GraphInterrupt as exc:
            if agent_name != "human_approval":
                log_agent_terminal(agent_name, "complete", ticket_id)
                log_agent_file(agent_name, "end", ticket_id)
            raise
        except Exception as exc:
            log_agent_terminal(agent_name, "error", ticket_id, error=str(exc))
            log_agent_file(agent_name, "error", ticket_id, error=str(exc))
            publish_current_run_event(
                "log",
                {"message": f"[{agent_name.replace('_', ' ').title()}] failed"},
            )
            raise

    def wrapped(state: AgentState, config=None):
        run_id = (config or {}).get("configurable", {}).get("thread_id")
        with agent_terminal_context(run_id, agent_name, state.get("ticket_id")):
            if event_store is not None and run_id:
                with run_event_context(event_store, run_id):
                    return invoke(state)
            return invoke(state)

    return wrapped

def route_after_jira_analysis(state: AgentState):
    issue_scope = state.get("issue_scope")
    if issue_scope is None:
        target = state.get("approval_next")
        return (
            "prepare_git_repository"
            if state.get("git_integration_enabled") and target == "code_analysis"
            else None
        )
    if str(issue_scope).lower() == "external":
        return "jira_closure"
    return "prepare_git_repository" if state.get("git_integration_enabled") else "code_analysis"


def route_after_code_analysis(state: AgentState):
    report = state.get("code_analysis_report") or {}
    if report.get("investigation_status") == "analysis_failed":
        return END
    needs_code_change = state.get("needs_code_change")
    if needs_code_change is None:
        needs_code_change = str(state.get("issue_scope") or "application").lower() == "application"
    if not bool(needs_code_change):
        return "stp_preparation"
    return "create_ticket_branch" if state.get("git_integration_enabled") else "code_development"


def route_after_git_repository(state: AgentState):
    return END if state.get("git_setup_error") else "code_analysis"


def route_after_ticket_branch(state: AgentState):
    return END if state.get("git_setup_error") else "code_development"


def route_after_code_development(state: AgentState):
    return "human_approval" if state.get("code_patch") else END


def normalize_human_decision(value):
    if value is None:
        return None

    normalized = str(value).strip().lower()
    aliases = {
        "approve": "approved",
        "approved": "approved",
        "accept": "approved",
        "finished": "approved",
        "complete": "approved",
        "completed": "approved",
        "ok": "approved",
        "okay": "approved",
        "done": "approved",
        "reject": "rejected",
        "rejected": "rejected",
        "deny": "rejected",
        "decline": "rejected",
        "rework": "rework",
    }
    return aliases.get(normalized, normalized if normalized in {"approved", "rejected", "rerun", "rework"} else None)


def _review_result(state: AgentState) -> str:
    report = state.get("review_feedback")
    if not isinstance(report, dict):
        return ""
    return str(report.get("overallResult") or report.get("overall_result") or "").strip().upper()


def resolve_approval_target(state: AgentState):
    pending_approval = state.get("pending_approval")

    if pending_approval == "jira_ingestion":
        return state.get("approval_next") or "jira_analysis"
    if pending_approval == "jira_analysis":
        return route_after_jira_analysis(state) or state.get("approval_next") or "jira_closure"
    if pending_approval == "code_analysis":
        return route_after_code_analysis(state) or state.get("approval_next") or "stp_preparation"
    if pending_approval == "code_development":
        return state.get("approval_next") or "code_review"
    if pending_approval == "code_review":
        return state.get("approval_next") or "stp_preparation"
    if pending_approval == "stp_preparation":
        return state.get("approval_next") or "stp_execution"
    if pending_approval == "stp_execution":
        return state.get("approval_next") or "jira_closure"
    if pending_approval == "jira_closure":
        return END

    approval_next = state.get("approval_next")
    if approval_next:
        return approval_next
    return END


def human_approval(state: AgentState):
    retry_agent = state.get("pending_retry")
    agent_name = retry_agent or state.get("pending_approval")
    decision = interrupt(
        {
            "type": "retry" if retry_agent else "approval",
            "ticket_id": state.get("ticket_id"),
            "agent": agent_name,
            "output": state.get('step_outputs', {}).get(agent_name)
        }
    )
    decision = normalize_human_decision(decision)

    if retry_agent and decision not in {"rerun", "rejected"}:
        raise ValueError("A failed workflow step must be retried or rejected.")

    if decision == "rework":
        if retry_agent or agent_name != "code_review" or _review_result(state) != "FAIL":
            return Command(goto=END, update={
                "human_decision": "rejected",
                "pending_approval": None,
                "pending_retry": None,
                "approval_next": None,
                "next_nodes": [],
                "current_step": "human_approval",
                "error": "Rework is only available after a failed code review.",
            })
        rework_count = int(state.get("rework_count") or 0)
        if rework_count >= MAX_REWORK_ATTEMPTS:
            return Command(goto=END, update={
                "human_decision": "rejected",
                "pending_approval": None,
                "pending_retry": None,
                "approval_next": None,
                "next_nodes": [],
                "current_step": "human_approval",
                "error": f"Maximum rework attempts ({MAX_REWORK_ATTEMPTS}) reached.",
            })
        return Command(goto="code_development", update={
            "human_decision": "rework",
            "rework_count": rework_count + 1,
            "pending_approval": None,
            "pending_retry": None,
            "approval_next": None,
            "next_nodes": ["code_development"],
            "current_step": "code_development",
            "error": None,
        })

    if decision == "rerun":
        if agent_name not in {
            "jira_ingestion",
            "jira_analysis",
            "code_analysis",
            "code_development",
            "code_review",
            "stp_preparation",
            "stp_execution",
            "jira_closure",
        }:
            raise ValueError("Cannot rerun a workflow step that is not awaiting approval.")
        return Command(goto=agent_name, update={
            "human_decision": "rerun",
            "pending_approval": None,
            "pending_retry": None,
            "approval_next": None,
            "next_nodes": [agent_name],
            "current_step": agent_name,
        })

    if agent_name == "code_review" and _review_result(state) not in {"PASS", "PASS_WITH_COMMENTS"}:
        return Command(goto=END, update={
            "human_decision": "rejected",
            "pending_approval": None,
            "pending_retry": None,
            "approval_next": None,
            "next_nodes": [],
            "current_step": "human_approval",
            "error": "Only a passing code review can proceed to the next workflow step.",
        })

    if decision == 'rejected':
        return Command(goto=END, update={
            "human_decision": "rejected",
            "pending_approval": None,
            "pending_retry": None,
            "approval_next": None,
            "next_nodes": [],
            "current_step": "human_approval"
        })

    next_node = resolve_approval_target(state)
    approved_output = (state.get("step_outputs") or {}).get(agent_name)
    if approved_output is not None:
        log_agent_file(agent_name, "approved", state.get("ticket_id"), output_data={"step_output": approved_output})

    if next_node in (None, END):
        return Command(goto=END, update={
            "human_decision": "approved",
            "pending_approval": None,
            "pending_retry": None,
            "approval_next": None,
            "rerun_agent": "",
            "rerun_feedback": "",
            "rerun_previous_output": None,
            "next_nodes": [],
            "current_step": 'completed'
        })
    return Command(goto=next_node, update={
        "human_decision": "approved",
        "pending_approval": None,
        "pending_retry": None,
        "approval_next": None,
        "rerun_agent": "",
        "rerun_feedback": "",
        "rerun_previous_output": None,
        "next_nodes": [next_node],
        "current_step": next_node
    })

def build_sdlc_graph(interrupt_nodes=None, checkpointer=None, event_store=None):
    builder = StateGraph(AgentState)
    
    # Add Agent Nodes
    builder.add_node("jira_ingestion", wrap_agent_node("jira_ingestion", run_jira_ingestion, event_store))
    builder.add_node("jira_analysis", wrap_agent_node("jira_analysis", run_jira_analysis, event_store))
    builder.add_node("prepare_git_repository", wrap_agent_node("prepare_git_repository", prepare_git_repository_node, event_store))
    builder.add_node("code_analysis", wrap_agent_node("code_analysis", run_code_analysis, event_store))
    builder.add_node("create_ticket_branch", wrap_agent_node("create_ticket_branch", create_ticket_branch_node, event_store))
    builder.add_node("code_development", wrap_agent_node("code_development", run_code_development, event_store))
    builder.add_node("code_review", wrap_agent_node("code_review", run_code_review, event_store))
    builder.add_node("stp_preparation", wrap_agent_node("stp_preparation", run_stp_preparation, event_store))
    builder.add_node("stp_execution", wrap_agent_node("stp_execution", run_stp_execution, event_store))
    builder.add_node("jira_closure", wrap_agent_node("jira_closure", run_jira_closure, event_store))
    builder.add_node("human_approval", wrap_agent_node("human_approval", human_approval, event_store))

    # Approval acts as the routing gate: each step sets `approval_next`, and the
    # approval node resolves the actual target using the conditional routing logic.
    builder.add_edge(START, "jira_ingestion")
    builder.add_edge("jira_ingestion", "human_approval")
    builder.add_edge("jira_analysis", "human_approval")
    builder.add_conditional_edges(
        "prepare_git_repository",
        route_after_git_repository,
        {END: END, "code_analysis": "code_analysis"},
    )
    builder.add_conditional_edges(
        "create_ticket_branch",
        route_after_ticket_branch,
        {END: END, "code_development": "code_development"},
    )
    builder.add_edge("code_analysis", "human_approval")
    # A failed development run has no patch to approve, so it ends instead of waiting on a dead approval.
    builder.add_conditional_edges("code_development", route_after_code_development,
                                  {"human_approval": "human_approval", END: END})
    builder.add_edge("code_review", "human_approval")
    builder.add_edge("stp_preparation", "human_approval")
    builder.add_edge("stp_execution", "human_approval")
    builder.add_edge("jira_closure", "human_approval")
    builder.add_edge("human_approval", END)
    
    if checkpointer is None:
        checkpointer = MemorySaver()
    
    compiled_graph = builder.compile(
        checkpointer=checkpointer,
    )
    return compiled_graph

