from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from app import main
from app.github_integration import GitHubIntegrationError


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

    with patch.object(main, "graph", graph), \
            patch.object(main.run_store, "get_run", return_value={"ticket_id": "T-1"}), \
            patch.object(main, "run_github_action", return_value=result) as action, \
            patch.object(main, "_persist_run_state") as persist, \
            patch.object(main, "_workflow_response", return_value={"thread_id": "run-1"}):
        response = main.run_workflow_github_action(
            "run-1",
            main.GitHubActionRequest(action="commit"),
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

    with patch.object(main, "graph", graph), \
            patch.object(main.run_store, "get_run", return_value={"ticket_id": "T-1"}), \
            patch.object(main, "run_github_action", return_value=result), \
            patch.object(main, "_persist_run_state"), \
            patch.object(main, "_workflow_response", return_value={"thread_id": "run-1"}):
        main.run_workflow_github_action(
            "run-1",
            main.GitHubActionRequest(action="merge"),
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


def test_github_actions_are_only_available_at_jira_closure():
    graph = paused_closure_graph()
    graph.get_state.return_value = SimpleNamespace(
        next=("human_approval",),
        values={"pending_approval": "code_review"},
    )

    with patch.object(main, "graph", graph), \
            patch.object(main.run_store, "get_run", return_value={"ticket_id": "T-1"}), \
            patch.object(main, "run_github_action") as action:
        try:
            main.run_workflow_github_action(
                "run-1",
                main.GitHubActionRequest(action="push"),
            )
        except HTTPException as exc:
            assert exc.status_code == 409
        else:
            raise AssertionError("Publishing must be blocked outside Jira Closure approval.")

    action.assert_not_called()
    graph.update_state.assert_not_called()


def test_github_action_errors_are_returned_without_advancing_the_workflow():
    graph = paused_closure_graph()
    with patch.object(main, "graph", graph), \
            patch.object(main.run_store, "get_run", return_value={"ticket_id": "T-1"}), \
            patch.object(
                main,
                "run_github_action",
                side_effect=GitHubIntegrationError("Push rejected by remote."),
            ), \
            patch.object(main, "_persist_run_state") as persist:
        try:
            main.run_workflow_github_action(
                "run-1",
                main.GitHubActionRequest(action="push"),
            )
        except HTTPException as exc:
            assert exc.status_code == 409
            assert "Push rejected by remote." in exc.detail
        else:
            raise AssertionError("A failed GitHub action must be reported.")

    graph.update_state.assert_not_called()
    persist.assert_not_called()
