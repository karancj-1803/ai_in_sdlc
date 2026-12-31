import io
import logging
import unittest
from unittest.mock import patch

from app.core import terminal_logging as utils


class TerminalLoggingTests(unittest.TestCase):
    def test_agent_logs_include_run_ticket_and_agent_context(self):
        root_logger = logging.getLogger()
        previous_handlers = root_logger.handlers[:]
        previous_level = root_logger.level
        terminal = io.StringIO()

        try:
            with patch("app.core.terminal_logging.sys.stdout", terminal):
                utils.configure_terminal_logging()
                with utils.agent_terminal_context("run-123", "jira_ingestion", "ABC-42"):
                    utils.log_agent_terminal("jira_ingestion", "start", "ABC-42")
                    utils.log_agent_message("Fetching Jira issue")

            lines = terminal.getvalue().splitlines()
            self.assertEqual(len(lines), 2)
            for line in lines:
                self.assertIn("run=run-123", line)
                self.assertIn("ticket=ABC-42", line)
                self.assertIn("agent=JIRA_INGESTION", line)
            self.assertIn("started", lines[0])
            self.assertIn("Fetching Jira issue", lines[1])
        finally:
            for handler in root_logger.handlers[:]:
                root_logger.removeHandler(handler)
                handler.close()
            for handler in previous_handlers:
                root_logger.addHandler(handler)
            root_logger.setLevel(previous_level)


if __name__ == "__main__":
    unittest.main()
