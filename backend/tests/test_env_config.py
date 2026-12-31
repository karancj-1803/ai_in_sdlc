import os
import unittest
from pathlib import Path
from unittest.mock import patch

from app.core import env_config as cfg
from app.agents.stp_execution_agent.agent.config import Settings


class EnvConfigTests(unittest.TestCase):
    @patch.dict(os.environ, {"X": "42"}, clear=True)
    def test_int_reads_value(self):
        self.assertEqual(cfg.env_int("X", 1), 42)

    @patch.dict(os.environ, {"X": "abc"}, clear=True)
    def test_invalid_int_falls_back(self):
        self.assertEqual(cfg.env_int("X", 7), 7)

    @patch.dict(os.environ, {"X": "-5"}, clear=True)
    def test_value_below_minimum_falls_back(self):
        self.assertEqual(cfg.env_int("X", 7, minimum=1), 7)

    @patch.dict(os.environ, {"X": "  "}, clear=True)
    def test_blank_uses_default(self):
        self.assertEqual(cfg.env_int("X", 3), 3)
        self.assertEqual(cfg.env_str("X", "d"), "d")

    @patch.dict(os.environ, {"X": "0.5"}, clear=True)
    def test_float(self):
        self.assertEqual(cfg.env_float("X", 1.0), 0.5)

    def test_bool_values(self):
        for raw, expected in (("true", True), ("0", False), ("Off", False), ("yes", True), ("maybe", True)):
            with patch.dict(os.environ, {"X": raw}, clear=True):
                self.assertEqual(cfg.env_bool("X", True), expected)

    @patch.dict(os.environ, {}, clear=True)
    def test_path_default_and_override(self):
        default = Path("/tmp/default")
        self.assertEqual(cfg.env_path("P", default), default)
        with patch.dict(os.environ, {"P": "."}, clear=True):
            self.assertEqual(cfg.env_path("P", default), cfg.PROJECT_ROOT)

    @patch.dict(os.environ, {"P": "backend\\app\\help_portal\\qdrant_db"}, clear=True)
    def test_relative_paths_resolve_from_project_root_across_separators(self):
        self.assertEqual(
            cfg.env_path("P", Path("unused")),
            (cfg.PROJECT_ROOT / "backend" / "app" / "help_portal" / "qdrant_db").resolve(),
        )

    @patch.dict(os.environ, {"MODEL": "backend/app/help_portal/model/all-MiniLM-L6-v2"}, clear=True)
    def test_relative_model_directory_resolves_from_project_root(self):
        self.assertEqual(
            cfg.env_model_reference("MODEL", "fallback"),
            str(cfg.PROJECT_ROOT / "backend" / "app" / "help_portal" / "model" / "all-MiniLM-L6-v2"),
        )

    @patch.dict(os.environ, {"MODEL": "sentence-transformers/all-MiniLM-L6-v2"}, clear=True)
    def test_model_identifier_is_preserved(self):
        self.assertEqual(
            cfg.env_model_reference("MODEL", "fallback"),
            "sentence-transformers/all-MiniLM-L6-v2",
        )

    @patch.dict(os.environ, {"MODEL": "backend/not-installed/model"}, clear=True)
    def test_missing_repository_relative_model_stays_a_path(self):
        self.assertEqual(
            cfg.env_model_reference("MODEL", "fallback"),
            str(cfg.PROJECT_ROOT / "backend" / "not-installed" / "model"),
        )


class PlannerFallbackSwitchTests(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    def test_enabled_by_default(self):
        self.assertTrue(Settings().planner_fallback)

    @patch.dict(os.environ, {"STP_ENABLE_PLANNER_FALLBACK": "false"}, clear=True)
    def test_can_be_disabled(self):
        self.assertFalse(Settings().planner_fallback)


if __name__ == "__main__":
    unittest.main()
