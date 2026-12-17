import os
import tempfile
import unittest
from pathlib import Path

from app.agents.code_analysis_agent.code_analysis import (
    CodeAnalysisOutput,
    _artifact_folder,
    run_code_analysis,
)
from fake_llm import Scripted, call


def NoEvidenceLLM():
    """Answers at once without citing any code, so no real model is called."""
    return Scripted(call("submit_findings", status="inconclusive", root_cause="", confidence=0))


class CodeAnalysisContractTests(unittest.TestCase):
    def setUp(self):
        self.previous_root = os.environ.get("BASE_ROOT_DIRECTORY")
        self.previous_artifacts = os.environ.get("CODE_ANALYSIS_ARTIFACTS_FOLDER")
        self.previous_project = os.environ.get("PROJECT_NAME")

    def tearDown(self):
        if self.previous_root is None:
            os.environ.pop("BASE_ROOT_DIRECTORY", None)
        else:
            os.environ["BASE_ROOT_DIRECTORY"] = self.previous_root
        if self.previous_artifacts is None:
            os.environ.pop("CODE_ANALYSIS_ARTIFACTS_FOLDER", None)
        else:
            os.environ["CODE_ANALYSIS_ARTIFACTS_FOLDER"] = self.previous_artifacts
        if self.previous_project is None:
            os.environ.pop("PROJECT_NAME", None)
        else:
            os.environ["PROJECT_NAME"] = self.previous_project

    def test_missing_artifacts_produce_inconclusive_no_change_report(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            os.environ["BASE_ROOT_DIRECTORY"] = temp_dir
            os.environ["CODE_ANALYSIS_ARTIFACTS_FOLDER"] = str(Path(temp_dir) / "missing-artifacts")

            result = run_code_analysis({
                "ticket_id": "T-1",
                "jira_raw_data": {"Summary": "SLAC overflow", "Ticket Id": "T-1"},
                "analysis_report": {},
            }, NoEvidenceLLM())

            report = result["code_analysis_report"]
            self.assertEqual(report["investigation_status"], "inconclusive")
            self.assertFalse(report["code_change_required"])
            self.assertFalse(report["needs_code_change"])
            self.assertEqual(result["route"], "stp_preparation")

    def test_output_model_validates_contract_fields(self):
        report = CodeAnalysisOutput(
            ticket_id="T-2",
            investigation_status="probable",
            code_change_required=True,
            needs_code_change=True,
            confidence=0.75,
            recommended_route="code_development",
        )
        dumped = report.model_dump()
        self.assertEqual(dumped["ticket_id"], "T-2")
        self.assertEqual(dumped["confidence"], 0.75)

    def test_live_repository_build_populates_repository_root(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            os.environ["BASE_ROOT_DIRECTORY"] = temp_dir
            os.environ["CODE_ANALYSIS_ARTIFACTS_FOLDER"] = str(Path(temp_dir) / "analysis-artifacts")

            result = run_code_analysis({
                "ticket_id": "T-LIVE",
                "jira_raw_data": {"Summary": "No matching source", "Ticket Id": "T-LIVE"},
                "analysis_report": {},
            }, NoEvidenceLLM())

            report = result["code_analysis_report"]
            self.assertIsNotNone(report)

    def test_project_specific_artifact_folder_is_used(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = Path(temp_dir) / "Demo Project"
            project_root.mkdir()
            os.environ["BASE_ROOT_DIRECTORY"] = str(project_root)
            os.environ.pop("CODE_ANALYSIS_ARTIFACTS_FOLDER", None)
            os.environ.pop("PROJECT_NAME", None)

            folder = _artifact_folder()
            self.assertTrue(folder.name.endswith("_artifacts"))
            self.assertEqual(folder.parent.name, "artifacts")

    def test_legacy_container_resolves_to_populated_project_folder(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = Path(temp_dir) / "DemoProject"
            project_root.mkdir()
            container = Path(temp_dir) / "artifacts"
            legacy = container / "DemoProject_artifacts"
            legacy.mkdir(parents=True)
            for name in ("function_index", "file_index", "symbol_index", "dependency_index"):
                (legacy / f"{name}.json").write_text("{}", encoding="utf-8")

            os.environ["BASE_ROOT_DIRECTORY"] = str(project_root)
            os.environ["CODE_ANALYSIS_ARTIFACTS_FOLDER"] = str(container)
            os.environ.pop("PROJECT_NAME", None)

            self.assertEqual(_artifact_folder(), legacy.resolve())

    def test_explicit_artifact_folder_holds_a_project_subfolder(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project_root = Path(temp_dir) / "ProjectA"
            project_root.mkdir()
            explicit = Path(temp_dir) / "shared-index"
            os.environ["BASE_ROOT_DIRECTORY"] = str(project_root)
            os.environ["CODE_ANALYSIS_ARTIFACTS_FOLDER"] = str(explicit)

            os.environ.pop("PROJECT_NAME", None)

            self.assertEqual(_artifact_folder(), (explicit / "ProjectA_artifacts").resolve())

    def test_relative_artifact_folder_resolves_from_repository_root(self):
        os.environ["BASE_ROOT_DIRECTORY"] = str(Path("ProjectA"))
        os.environ["CODE_ANALYSIS_ARTIFACTS_FOLDER"] = (
            "backend/app/agents/code_analysis_agent/artifacts"
        )
        os.environ["PROJECT_NAME"] = "ProjectA"

        self.assertEqual(
            _artifact_folder(),
            (
                Path(__file__).resolve().parents[2]
                / "backend"
                / "app"
                / "agents"
                / "code_analysis_agent"
                / "artifacts"
                / "ProjectA_artifacts"
            ).resolve(),
        )


if __name__ == "__main__":
    unittest.main()
