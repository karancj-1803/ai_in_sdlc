import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from app.agents.code_development import CodingAgent, PatchChange, PatchProposal


class CodeDevelopmentTests(unittest.TestCase):
    def setUp(self):
        self.agent = CodingAgent()

    def test_strict_report_requires_repo_root(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(ValueError, "repo_root is required"):
                self.agent._normalize_repo_root({"code_analysis_report": {"ticket_id": "T-1"}})

    def test_strict_report_requires_likely_files(self):
        with self.assertRaisesRegex(ValueError, "likely_files is required"):
            self.agent._extract_likely_files({"code_analysis_report": {"likely_files": []}})

    def test_strict_report_requires_single_problem(self):
        with self.assertRaisesRegex(ValueError, "single_problem_file is required"):
            self.agent._extract_single_problem({"code_analysis_report": {}})

    def test_load_file_rejects_path_outside_repository(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            outside = repo.parent / "outside.asp"
            with self.assertRaisesRegex(ValueError, "outside the repository"):
                self.agent.load_file(str(repo), {"file": str(outside)})

    def test_load_file_accepts_repository_relative_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            target = repo / "legacy.asp"
            target.write_text("Dim value", encoding="utf-8")
            loaded = self.agent.load_file(str(repo), {"file": "legacy.asp"})
            self.assertEqual(loaded, target.resolve())

    def test_load_file_rejects_missing_file_name(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaisesRegex(ValueError, "non-empty file path"):
                self.agent.load_file(temp_dir, {})

    def test_validation_requires_unique_exact_match(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "legacy.asp"
            target.write_text("Dim value\nDim value", encoding="utf-8")
            patch = PatchProposal(
                summary="Replace duplicate text",
                risk="low",
                changes=[PatchChange(operation="replace", old_code="Dim value", new_code="Dim changed")],
            )
            result = self.agent.validate_patch(patch, target)
            self.assertFalse(result.valid)
            self.assertTrue(any("ambiguous" in error for error in result.errors))

    def test_validation_rejects_multiple_changes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "legacy.asp"
            target.write_text("Dim first\nDim second\n", encoding="utf-8")
            patch = PatchProposal(
                summary="Multiple replacements",
                risk="low",
                changes=[
                    PatchChange(operation="replace", old_code="Dim first", new_code="Dim changed_first"),
                    PatchChange(operation="replace", old_code="Dim second", new_code="Dim changed_second"),
                ],
            )
            result = self.agent.validate_patch(patch, target)
            self.assertFalse(result.valid)
            self.assertIn("exactly one", result.errors[0])

    def test_apply_patch_creates_timestamped_backup_and_updates_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "legacy.asp"
            target.write_text("Dim value\n", encoding="utf-8")
            patch = PatchProposal(
                summary="Change value",
                risk="low",
                changes=[PatchChange(operation="replace", old_code="Dim value", new_code="Dim changed")],
            )
            result = self.agent.apply_patch(target, patch)
            self.assertTrue(result["patch_applied"])
            self.assertEqual(target.read_text(encoding="utf-8"), "Dim changed\n")
            self.assertTrue(Path(result["backup_file"]).exists())

    def test_apply_patch_creates_backup_under_application_root(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            target = repo / "pages" / "login.asp"
            target.parent.mkdir(parents=True)
            target.write_text("Dim username\n", encoding="utf-8")
            patch = PatchProposal(
                summary="Normalize login lookup",
                risk="low",
                changes=[PatchChange(operation="replace", old_code="Dim username", new_code="Dim normalizedUsername")],
            )

            result = self.agent.apply_patch(
                target,
                patch,
                backup_root=repo / "backup",
                ticket_id="DUM-3",
                repo_root=repo,
            )

            backup_file = Path(result["backup_file"])
            self.assertEqual(target.read_text(encoding="utf-8"), "Dim normalizedUsername\n")
            self.assertTrue(backup_file.is_file())
            self.assertEqual(backup_file.read_text(encoding="utf-8"), "Dim username\n")
            self.assertIn("backup", backup_file.parts)
            self.assertIn("DUM-3", backup_file.parts)

    def test_parse_line_range_has_no_default_fallback(self):
        with self.assertRaisesRegex(ValueError, "Invalid line_range format"):
            self.agent.parse_line_range("unknown")

    def test_validation_accepts_plain_multiline_snippet(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "legacy.asp"
            target.write_text(
                '\tSub Test()\r\n\t\tIf Value Then\r\n\t\t\tResponse.Write "value"\r\n\t\tEnd If\r\n',
                encoding="utf-8",
            )
            patch = PatchProposal(
                summary="Restore End Sub",
                risk="low",
                changes=[PatchChange(
                    operation="replace",
                    old_code='Sub Test() If Value Then Response.Write "value" End If',
                    new_code='Sub Test() If Value Then Response.Write "value" End If End Sub',
                )],
            )
            result = self.agent.validate_patch(patch, target)
            self.assertTrue(result.valid, result.errors)

    def test_extract_likely_files_falls_back_to_target_files(self):
        report = {
            "code_analysis_report": {
                "target_files": ["pages/login.asp", "includes/database.inc"],
            }
        }
        candidates = self.agent._extract_likely_files(report)
        self.assertEqual(candidates[0]["file"], "pages/login.asp")

    def test_extract_single_problem_falls_back_to_evidence(self):
        report = {
            "code_analysis_report": {
                "root_cause": {"file": "pages/login.asp", "line_range": "10-12", "reason": "Mismatch"},
                "evidence": [{"file": "pages/login.asp", "line_range": "10-12", "snippet": "Dim username"}],
                "recommended_fix_strategy": "Normalize the username.",
            }
        }
        single_problem = self.agent._extract_single_problem(report)
        self.assertEqual(single_problem["snippet"], "Dim username")

    def test_flexible_match_preserves_source_indentation_and_crlf(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "legacy.asp"
            original = '\tSub Test()\r\n\t\tIf Value Then\r\n\t\t\tResponse.Write "old"\r\n\t\tEnd If\r\n\tEnd Sub\r\n'
            target.write_bytes(original.encode("utf-8"))
            patch = PatchProposal(
                summary="Update response",
                risk="low",
                changes=[PatchChange(
                    operation="replace",
                    old_code='If Value Then\nResponse.Write "old"\nEnd If',
                    new_code='If Value Then\nResponse.Write "new"\nEnd If',
                )],
            )
            updated = self.agent.apply_changes_for_preview(target, patch)
            self.assertIn('\r\n', updated)
            self.assertIn('\r\n\t\tIf Value Then\r\n', updated)
            self.assertIn('\r\n\t\t\tResponse.Write "new"\r\n', updated)


if __name__ == "__main__":
    unittest.main()
