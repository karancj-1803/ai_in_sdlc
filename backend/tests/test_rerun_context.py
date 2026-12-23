import unittest

from app.agents.rerun_context import rerun_prompt_context


class RerunPromptContextTests(unittest.TestCase):
    def test_includes_feedback_and_previous_unapproved_output_only_for_target_agent(self):
        state = {
            "rerun_agent": "code_review",
            "rerun_feedback": "Check the null handling.",
            "rerun_previous_output": {"summary": "Old review"},
        }

        context = rerun_prompt_context(state, "code_review")

        self.assertIn("Check the null handling.", context)
        self.assertIn("Old review", context)
        self.assertIn("unapproved draft", context)
        self.assertEqual(rerun_prompt_context(state, "jira_analysis"), "")

    def test_empty_feedback_keeps_the_previous_output_context(self):
        context = rerun_prompt_context({
            "rerun_agent": "jira_closure",
            "rerun_previous_output": {"comment": "Old comment"},
        }, "jira_closure")

        self.assertIn("No additional reason was provided.", context)
        self.assertIn("Old comment", context)


if __name__ == "__main__":
    unittest.main()
