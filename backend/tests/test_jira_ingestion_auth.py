import os
import unittest
from unittest.mock import patch

from requests.auth import HTTPBasicAuth

from app.agents.jira_ingestion.agent import build_jira_auth, get_jira_auth_mode


class JiraIngestionAuthTests(unittest.TestCase):
    def test_default_auth_mode_is_basic(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JIRA_AUTH_MODE", None)
            self.assertEqual(get_jira_auth_mode(), "basic")

    def test_basic_auth_builds_http_basic_auth(self):
        auth, headers = build_jira_auth("user@example.com", "secret-token", "basic")
        self.assertIsInstance(auth, HTTPBasicAuth)
        self.assertEqual(headers["Accept"], "application/json")

    def test_bearer_auth_builds_authorization_header(self):
        auth, headers = build_jira_auth("user@example.com", "secret-token", "bearer")
        self.assertIsNone(auth)
        self.assertEqual(headers["Authorization"], "Bearer secret-token")
        self.assertEqual(headers["Accept"], "application/json")

    def test_unknown_auth_mode_raises_value_error(self):
        with self.assertRaises(ValueError):
            build_jira_auth("user@example.com", "secret-token", "ntlm")


if __name__ == "__main__":
    unittest.main()
