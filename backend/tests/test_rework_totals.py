"""A retried or reworked step must add to the run's totals and summary, not replace them."""
import unittest

from app.agents.code_development.agent import CodingAgent
from app.agents.jira_closure.agent import run_jira_closure
from app.workflow.pipeline import wrap_agent_node
from app.llm.usage import merge_llm_usage

from tests.test_jira_closure import FakeLLM, fixed_state


def usage(tokens):
    return {"input_tokens": tokens, "output_tokens": 1, "total_tokens": tokens + 1, "call_count": 1}


def patched(summary, path):
    return {"patch_applied": True, "patches": [{"file_path": path, "patch": {"summary": summary}}],
            "files_modified": [path]}


class AttemptTotalsTests(unittest.TestCase):
    def test_usage_of_a_second_attempt_is_added(self):
        run = merge_llm_usage(merge_llm_usage(None, "code_review", usage(100)), "code_review", usage(10))

        self.assertEqual(run["by_agent"]["code_review"]["total_tokens"], 112)
        self.assertEqual(run["total_tokens"], 112)
        self.assertEqual(run["call_count"], 2)

    def test_duration_of_a_second_attempt_is_added(self):
        node = wrap_agent_node("code_review", lambda state: {})

        result = node({"ticket_id": "T-1", "agent_durations": {"code_review": 15000}})

        self.assertGreaterEqual(result["agent_durations"]["code_review"], 15000)


class ReworkClosureTests(unittest.TestCase):
    def test_a_rework_patch_keeps_the_applied_patch_before_it(self):
        first = patched("Keep the due date", "src/App.jsx")

        second = CodingAgent._with_earlier_patches({"patch_applied": False}, first)
        third = CodingAgent._with_earlier_patches({"patch_applied": False}, {**second, "patch_applied": True})
        rerun = CodingAgent._with_earlier_patches({"patch_applied": False}, second)

        self.assertEqual(second["earlier_patches"], [first])
        self.assertEqual(len(third["earlier_patches"]), 2)
        self.assertEqual(rerun["earlier_patches"], [first])  # an unapplied patch is not part of the fix

    def test_closure_describes_every_applied_patch(self):
        code_patch = {**patched("Render the title as text", "src/Form.jsx"),
                      "earlier_patches": [patched("Keep the due date " + "x" * 200, "src/App.jsx")]}

        class EchoFails(FakeLLM):
            def invoke(self, prompt):
                self.prompt = prompt
                raise RuntimeError("no model")

        llm = EchoFails()
        status = run_jira_closure(fixed_state(code_patch=code_patch), llm=llm)["jira_closure_status"]

        self.assertIn("Keep the due date", status["fix"])
        self.assertIn("Render the title as text", status["fix"])
        self.assertNotIn(".jsx", status["comment"])
        self.assertIn("Render the title as text", llm.prompt)  # the model sees the whole fix, not a cut-off one


if __name__ == "__main__":
    unittest.main()
