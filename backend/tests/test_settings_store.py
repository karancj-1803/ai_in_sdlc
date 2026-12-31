import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import main
from api_patch import patch_api
from app.core.settings_store import SettingsStore, SettingsValidationError


class SettingsStoreTests(unittest.TestCase):
    def test_secret_values_are_redacted_from_api_and_snapshots(self):
        with tempfile.TemporaryDirectory() as temp_dir, patch.dict(
            os.environ,
            {
                "JIRA_TOKEN": "test-key-not-for-output",
                "GITHUB_TOKEN": "github-token-not-for-output",
            },
            clear=False,
        ):
            store = SettingsStore(Path(temp_dir) / ".env")

            public = store.public_settings()
            jira = next(group for group in public["groups"] if group["name"] == "Jira")
            token = next(setting for setting in jira["settings"] if setting["key"] == "JIRA_TOKEN")
            snapshot = store.safe_snapshot()

            self.assertTrue(token["configured"])
            self.assertIsNone(token["value"])
            self.assertNotIn("test-key-not-for-output", str(public))
            self.assertNotIn("test-key-not-for-output", str(snapshot))
            self.assertNotIn("github-token-not-for-output", str(public))
            self.assertNotIn("github-token-not-for-output", str(snapshot))
            self.assertEqual(snapshot["values"]["JIRA_TOKEN"], {"configured": True})
            self.assertEqual(snapshot["values"]["GITHUB_TOKEN"], {"configured": True})

    def test_valid_updates_persist_and_blank_secret_preserves_saved_value(self):
        with tempfile.TemporaryDirectory() as temp_dir, patch.dict(
            os.environ, {"JIRA_TOKEN": "keep-this-key"}, clear=False
        ):
            env_file = Path(temp_dir) / ".env"
            store = SettingsStore(env_file)

            store.update(
                {"JIRA_AUTH_MODE": "Bearer", "RAG": True, "JIRA_TOKEN": ""}
            )

            contents = env_file.read_text(encoding="utf-8")
            self.assertIn("JIRA_AUTH_MODE='bearer'", contents)
            self.assertIn("RAG='true'", contents)
            self.assertNotIn("JIRA_TOKEN", contents)
            self.assertEqual(os.environ["JIRA_TOKEN"], "keep-this-key")
            self.assertTrue(next(
                setting
                for group in store.public_settings()["groups"]
                for setting in group["settings"]
                if setting["key"] == "RAG"
            )["value"])

    def test_invalid_and_non_allowlisted_settings_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = SettingsStore(Path(temp_dir) / ".env")

            with self.assertRaises(SettingsValidationError) as raised:
                store.update(
                    {
                        "JIRA_AUTH_MODE": "unknown",
                        "LLM_MAX_RETRIES": 100,
                        "JIRA_TOKEN": "bad\nvalue",
                        "OPENAI_API_KEY": "not-configurable-here",
                        "UNLISTED_SETTING": "not allowed",
                    }
                )

            self.assertEqual(
                set(raised.exception.errors),
                {
                    "JIRA_AUTH_MODE",
                    "LLM_MAX_RETRIES",
                    "JIRA_TOKEN",
                    "OPENAI_API_KEY",
                    "UNLISTED_SETTING",
                },
            )

    def test_settings_allowlist_excludes_provider_and_api_key_controls(self):
        public = SettingsStore().public_settings()
        keys = {
            setting["key"]
            for group in public["groups"]
            for setting in group["settings"]
        }

        self.assertIn("RAG", keys)
        self.assertIn("JIRA_AUTH_MODE", keys)
        self.assertIn("GITHUB_INTEGRATION_ENABLED", keys)
        self.assertIn("GITHUB_TOKEN", keys)
        self.assertNotIn("API_PROVIDER", keys)
        self.assertNotIn("OPENAI_API_KEY", keys)

    def test_clearing_secret_is_explicit(self):
        with tempfile.TemporaryDirectory() as temp_dir, patch.dict(
            os.environ, {"JIRA_TOKEN": "remove-this-key"}, clear=False
        ):
            env_file = Path(temp_dir) / ".env"
            store = SettingsStore(env_file)
            store.update({}, clear_secrets=["JIRA_TOKEN"])

            self.assertEqual(os.environ["JIRA_TOKEN"], "")
            self.assertIn("JIRA_TOKEN=''", env_file.read_text(encoding="utf-8"))

    def test_worker_environment_uses_snapshot_values_and_current_secrets(self):
        snapshot = {
            "values": {
                "JIRA_AUTH_MODE": "bearer",
                "RAG": "true",
                "LLM_MAX_RETRIES": "2",
                "JIRA_TOKEN": {"configured": True},
                "GITHUB_TOKEN": {"configured": True},
            }
        }
        with patch.dict(
            os.environ,
            {"JIRA_TOKEN": "current-key", "GITHUB_TOKEN": "current-github-token"},
            clear=False,
        ):
            environment = SettingsStore().worker_environment(snapshot)

        self.assertEqual(environment["JIRA_AUTH_MODE"], "bearer")
        self.assertEqual(environment["RAG"], "true")
        self.assertEqual(environment["LLM_MAX_RETRIES"], "2")
        self.assertEqual(environment["JIRA_TOKEN"], "current-key")
        self.assertEqual(environment["GITHUB_TOKEN"], "current-github-token")

    def test_github_toggle_defaults_off_and_run_config_is_snapshotted(self):
        with patch.dict(
            os.environ,
            {
                "GITHUB_REPO_URL": "https://github.com/example/application.git",
                "GITHUB_BASE_BRANCH": "master",
                "GITHUB_BRANCH_PREFIX": "ai-sdlc",
                "GITHUB_TARGET_DIRECTORY": "react-bug-demo",
                "STP_PREVIEW_READY_URL": "http://localhost:5174/",
            },
            clear=False,
        ):
            store = SettingsStore()
            snapshot = store.safe_snapshot()
            environment = store.worker_environment(snapshot)

        self.assertEqual(snapshot["values"]["GITHUB_INTEGRATION_ENABLED"], "false")
        self.assertEqual(environment["GITHUB_INTEGRATION_ENABLED"], "false")
        self.assertEqual(environment["GITHUB_REPO_URL"], "https://github.com/example/application.git")
        self.assertEqual(environment["GITHUB_BASE_BRANCH"], "master")
        self.assertEqual(environment["GITHUB_TARGET_DIRECTORY"], "react-bug-demo")
        self.assertEqual(environment["STP_PREVIEW_READY_URL"], "http://localhost:5174/")

    def test_settings_api_redacts_secrets_and_rejects_invalid_values(self):
        with tempfile.TemporaryDirectory() as temp_dir, patch.dict(os.environ, {}, clear=False):
            store = SettingsStore(Path(temp_dir) / ".env")
            with patch_api("settings_store", store):
                client = TestClient(main.app)
                response = client.put(
                    "/api/v1/settings",
                    json={
                        "values": {
                            "JIRA_TOKEN": "api-secret-value",
                            "GITHUB_TOKEN": "api-github-secret",
                        }
                    },
                )
                fetched = client.get("/api/v1/settings")
                invalid = client.put(
                    "/api/v1/settings",
                    json={"values": {"LLM_MAX_RETRIES": 999}},
                )

            self.assertEqual(response.status_code, 200)
            self.assertNotIn("api-secret-value", response.text)
            self.assertNotIn("api-github-secret", response.text)
            self.assertNotIn("api-secret-value", fetched.text)
            self.assertNotIn("api-github-secret", fetched.text)
            self.assertEqual(invalid.status_code, 422)


if __name__ == "__main__":
    unittest.main()
