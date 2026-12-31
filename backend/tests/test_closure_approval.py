import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from langgraph.types import Command
from app.api import schemas
from app.api.routes import approvals
from api_patch import patch_api
from app.services.jira_publish import JiraPublishError

COMMENT = "Problem: P\nResult: Fixed"


def waiting_run(paused=True):
    status = {"ticket_id": "T-1", "comment": COMMENT, "target_status": "Fixed", "posted": False}
    graph = MagicMock()
    graph.get_state.return_value = SimpleNamespace(next=("human_approval",) if paused else (), values={
        "ticket_id": "T-1",
        "pending_approval": "jira_closure",
        "jira_closure_status": status,
        "step_outputs": {"jira_closure": status},
    })
    graph.invoke.return_value = {}
    return graph


def request(**overrides):
    values = {"ticket_id": "T-1", "thread_id": "abcdef12-3456", "decision": "approved", "approval_text": "finished"}
    values.update(overrides)
    return schemas.ApproveWorkflowRequest(**values)


class ClosureApprovalTests(unittest.TestCase):
    def test_git_enabled_closure_requires_a_merged_ticket_pull_request(self):
        graph = waiting_run()
        graph.get_state.return_value.values.update({
            "git_integration_enabled": True,
            "git_ticket_branch": "ai-sdlc/T-1-run",
            "git_publish": {},
        })
        with patch.object(main, "graph", graph), patch.object(main, "publish_closure") as publish:
            with self.assertRaises(HTTPException) as ctx:
                main.approve_workflow(request())

        self.assertEqual(ctx.exception.status_code, 409)
        self.assertIn("Merge the approved ticket pull request", ctx.exception.detail)
        publish.assert_not_called()
        graph.invoke.assert_not_called()

    def test_git_enabled_closure_can_be_published_after_merge(self):
        graph = waiting_run()
        graph.get_state.return_value.values.update({
            "git_integration_enabled": True,
            "git_ticket_branch": "ai-sdlc/T-1-run",
            "git_publish": {"merged": True},
        })
        published = {"comment": COMMENT, "status": "Fixed"}
        with patch.object(main, "graph", graph), \
                patch.object(main, "_run_workflow_worker", return_value={}) as run_worker, \
                patch.object(main, "publish_closure", return_value=published) as publish:
            main.approve_workflow(request())

        publish.assert_called_once()
        self.assertTrue(run_worker.call_args.kwargs["update"]["jira_closure_status"]["posted"])

    def test_approval_publishes_and_records_it(self):
        graph = waiting_run()
        published = {"comment": COMMENT, "status": "Fixed"}
        with patch_api("graph", graph), \
                patch_api("_run_workflow_worker", return_value={}) as run_worker, \
                patch_api("publish_closure", return_value=published) as publish:
            approvals.approve_workflow(request(jira_closure_comment="  Problem: edited\r\nResult: Fixed  "))

        ticket, comment, run_ref, target = publish.call_args.args
        self.assertEqual((ticket, run_ref, target), ("T-1", "abcdef12", "Fixed"))
        self.assertEqual(comment, "Problem: edited\nResult: Fixed")
        update = run_worker.call_args.kwargs["update"]
        status = update["jira_closure_status"]
        self.assertEqual((status["posted"], status["new_status"]), (True, "Fixed"))
        self.assertEqual(status["comment_posted"], published["comment"])
        self.assertEqual(update["step_outputs"]["jira_closure"], status)

    def test_an_unedited_or_blank_comment_posts_the_draft(self):
        for edited in (None, "   "):
            with patch_api("graph", waiting_run()), \
                    patch_api("_run_workflow_worker", return_value={}), \
                    patch_api("publish_closure", return_value={"comment": COMMENT, "status": "Fixed"}) as publish:
                approvals.approve_workflow(request(jira_closure_comment=edited))
            self.assertEqual(publish.call_args.args[1], COMMENT)

    def test_jira_failure_keeps_the_run_paused(self):
        graph = waiting_run()
        with patch_api("graph", graph), \
                patch_api("publish_closure", side_effect=JiraPublishError("HTTP 403")):
            with self.assertRaises(HTTPException) as ctx:
                approvals.approve_workflow(request())
        self.assertEqual((ctx.exception.status_code, ctx.exception.detail), (502, "HTTP 403"))
        graph.invoke.assert_not_called()

    def test_without_finished_nothing_is_posted(self):
        for text in (None, "looks good"):
            graph = waiting_run()
            with patch_api("graph", graph), patch_api("publish_closure") as publish:
                with self.assertRaises(HTTPException) as ctx:
                    approvals.approve_workflow(request(approval_text=text))
            self.assertEqual(ctx.exception.status_code, 409)
            publish.assert_not_called()
            graph.invoke.assert_not_called()

    def test_finished_or_rejected_run_cannot_be_posted(self):
        graph = waiting_run(paused=False)
        with patch_api("graph", graph), patch_api("publish_closure") as publish:
            with self.assertRaises(HTTPException) as ctx:
                approvals.approve_workflow(request())
        self.assertEqual(ctx.exception.status_code, 409)
        publish.assert_not_called()

    def test_another_ticket_in_the_request_is_refused(self):
        graph = waiting_run()
        with patch_api("graph", graph), patch_api("publish_closure") as publish:
            with self.assertRaises(HTTPException) as ctx:
                approvals.approve_workflow(request(ticket_id="OTHER-9"))
        self.assertEqual(ctx.exception.status_code, 409)
        publish.assert_not_called()

    def test_rejection_posts_nothing(self):
        graph = waiting_run()
        with patch_api("graph", graph), patch_api("publish_closure") as publish:
            approvals.approve_workflow(request(decision="rejected"))
        publish.assert_not_called()


class ClosureOnTheRealGraphTests(unittest.TestCase):
    def paused_at_closure(self, thread_id):
        from app.workflow import pipeline as workflow

        step = {"pending_approval": "jira_ingestion", "approval_next": "jira_closure"}
        closure = {"pending_approval": "jira_closure", "current_step": "jira_closure",
                   "jira_closure_status": {"comment": COMMENT, "target_status": "Fixed"}}
        with patch.object(workflow, "run_jira_ingestion", lambda state: dict(step)), \
                patch.object(workflow, "run_jira_closure", lambda state: dict(closure)):
            graph = workflow.build_sdlc_graph()
        config = {"configurable": {"thread_id": thread_id}}
        graph.invoke({"ticket_id": "T-1"}, config=config)
        graph.invoke(Command(resume="approved"), config=config)
        return graph

    def test_publishes_once_and_never_after_a_rejection(self):
        published = {"comment": COMMENT, "status": "Fixed"}
        for first in ("approved", "rejected"):
            graph = self.paused_at_closure(f"real-{first}")

            def invoke_worker(thread_id, _ticket_id, _operation, **kwargs):
                config = {"configurable": {"thread_id": thread_id}}
                checkpoint_values = dict(graph.get_state(config).values or {})
                result = graph.invoke(
                    Command(
                        resume=kwargs["resume"],
                        update=kwargs.get("update") or {},
                    ),
                    config=config,
                )
                graph.get_state = MagicMock(
                    return_value=SimpleNamespace(values=checkpoint_values, next=())
                )
                return result

            with patch_api("graph", graph), \
                    patch_api("_run_workflow_worker", side_effect=invoke_worker), \
                    patch_api("publish_closure", return_value=published) as publish:
                approvals.approve_workflow(request(thread_id=f"real-{first}", decision=first))
                with self.assertRaises(HTTPException):
                    approvals.approve_workflow(request(thread_id=f"real-{first}"))
            self.assertEqual(publish.call_count, 1 if first == "approved" else 0)


if __name__ == "__main__":
    unittest.main()
