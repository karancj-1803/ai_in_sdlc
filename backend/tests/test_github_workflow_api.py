from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
import pytest

from app.api.routes import runs
from app.api.schemas import GitHubActionRequest
from app.github_integration import GitHubIntegrationError, GitHubMergeConflictError
from app.main import app


def paused_closure_graph():
    graph = MagicMock()
    graph.get_state.return_value = SimpleNamespace(
        next=("human_approval",),
        values={
            "ticket_id": "T-1",
            "pending_approval": "jira_closure",
            "git_integration_enabled": True,
            "git_ticket_branch": "ai-sdlc/T-1-run",
            "git_publish": {},
        },
    )
    return graph


def test_commit_action_persists_sha_and_result_for_the_paused_run():
    graph = paused_closure_graph()
    result = {
        "status": "completed",
        "message": "Committed ticket changes.",
        "sha": "a" * 40,
    }
    config = {"configurable": {"thread_id": "run-1"}}

    with patch.object(runs, "graph", graph), \
            patch.object(runs.run_store, "get_run", return_value={"ticket_id": "T-1", "status": "awaiting_approval"}), \
            patch.object(runs, "run_github_action", return_value=result) as action, \
            patch.object(runs, "_persist_run_state") as persist, \
            patch.object(runs, "_workflow_response", return_value={"thread_id": "run-1"}):
        response = runs.run_workflow_github_action(
            "run-1",
            GitHubActionRequest(action="commit"),
        )

    assert response == {"thread_id": "run-1"}
    action.assert_called_once_with("commit", graph.get_state.return_value.values)
    graph.update_state.assert_called_once_with(
        config,
        {
            "git_publish": {
                "actions": {"commit": result},
                "commit_sha": result["sha"],
            }
        },
    )
    persist.assert_called_once_with(config, "run-1", "T-1")


def test_merge_action_persists_merge_gate_for_jira_closure():
    graph = paused_closure_graph()
    result = {
        "status": "completed",
        "message": "Merged pull request.",
        "url": "https://github.com/example/app/pull/12",
    }
    config = {"configurable": {"thread_id": "run-1"}}

    with patch.object(runs, "graph", graph), \
            patch.object(runs.run_store, "get_run", return_value={"ticket_id": "T-1", "status": "awaiting_approval"}), \
            patch.object(runs, "run_github_action", return_value=result), \
            patch.object(runs, "_persist_run_state"), \
            patch.object(runs, "_workflow_response", return_value={"thread_id": "run-1"}):
        runs.run_workflow_github_action(
            "run-1",
            GitHubActionRequest(action="merge"),
        )

    graph.update_state.assert_called_once_with(
        config,
        {
            "git_publish": {
                "actions": {"merge": result},
                "merged": True,
            }
        },
    )


@pytest.mark.parametrize(
    ("action_name", "result", "expected_publish"),
    [
        (
            "push",
            {"status": "completed", "message": "Pushed ticket branch."},
            {"pushed": True},
        ),
        (
            "create_pr",
            {
                "status": "completed",
                "message": "Created pull request.",
                "url": "https://github.com/example/app/pull/12",
                "number": "12",
            },
            {
                "pull_request_url": "https://github.com/example/app/pull/12",
                "pull_request_number": "12",
            },
        ),
    ],
)
def test_push_and_pr_actions_persist_publish_gates(action_name, result, expected_publish):
    graph = paused_closure_graph()
    config = {"configurable": {"thread_id": "run-1"}}

    with patch.object(runs, "graph", graph), \
            patch.object(runs.run_store, "get_run", return_value={"ticket_id": "T-1", "status": "awaiting_approval"}), \
            patch.object(runs, "run_github_action", return_value=result), \
            patch.object(runs, "_persist_run_state"), \
            patch.object(runs, "_workflow_response", return_value={"thread_id": "run-1"}):
        runs.run_workflow_github_action(
            "run-1",
            GitHubActionRequest(action=action_name),
        )

    assert graph.update_state.call_args.args[1]["git_publish"] == {
        "actions": {action_name: result},
        **expected_publish,
    }


def test_github_actions_are_only_available_at_jira_closure():
    graph = paused_closure_graph()
    graph.get_state.return_value = SimpleNamespace(
        next=("human_approval",),
        values={"pending_approval": "code_review"},
    )

    with patch.object(runs, "graph", graph), \
            patch.object(runs.run_store, "get_run", return_value={"ticket_id": "T-1", "status": "awaiting_approval"}), \
            patch.object(runs, "run_github_action") as action:
        try:
            runs.run_workflow_github_action(
                "run-1",
                GitHubActionRequest(action="push"),
            )
        except HTTPException as exc:
            assert exc.status_code == 409
        else:
            raise AssertionError("Publishing must be blocked outside Jira Closure approval.")

    action.assert_not_called()
    graph.update_state.assert_not_called()


def test_github_action_errors_are_returned_without_advancing_the_workflow():
    graph = paused_closure_graph()
    with patch.object(runs, "graph", graph), \
            patch.object(runs.run_store, "get_run", return_value={"ticket_id": "T-1", "status": "awaiting_approval"}), \
            patch.object(
                runs,
                "run_github_action",
                side_effect=GitHubIntegrationError("Push rejected by remote."),
            ), \
            patch.object(runs, "_persist_run_state") as persist:
        try:
            runs.run_workflow_github_action(
                "run-1",
                GitHubActionRequest(action="push"),
            )
        except HTTPException as exc:
            assert exc.status_code == 409
            assert "Push rejected by remote." in exc.detail
        else:
            raise AssertionError("A failed GitHub action must be reported.")

    graph.update_state.assert_not_called()
    persist.assert_not_called()


def test_merge_conflict_details_are_persisted_and_returned():
    graph = paused_closure_graph()
    conflicts = [{"path": "src/App.jsx", "ticket": {}, "base": {}, "ancestor": {}}]
    error = GitHubMergeConflictError("Pull request has conflicts.", conflicts)
    config = {"configurable": {"thread_id": "run-1"}}

    with patch.object(runs, "graph", graph), \
            patch.object(runs.run_store, "get_run", return_value={"ticket_id": "T-1", "status": "awaiting_approval"}), \
            patch.object(runs, "run_github_action", side_effect=error), \
            patch.object(runs, "_persist_run_state") as persist:
        try:
            runs.run_workflow_github_action(
                "run-1",
                GitHubActionRequest(action="merge"),
            )
        except HTTPException as exc:
            assert exc.status_code == 409
            assert exc.detail == {"message": str(error), "conflicts": conflicts}
        else:
            raise AssertionError("Merge conflict details must be returned to the UI.")

    graph.update_state.assert_called_once_with(
        config,
        {
            "git_publish": {
                "merge_conflicts": conflicts,
                "merge_error": str(error),
            }
        },
    )
    persist.assert_called_once_with(config, "run-1", "T-1")


def test_github_action_route_is_registered():
    assert "/api/v1/runs/{thread_id}/github-action" in app.openapi()["paths"]
