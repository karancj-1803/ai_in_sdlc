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

    def _analysis_state(self, repo, fixes):
        return {"code_analysis_report": {
            "ticket_id": "T-1", "code_change_required": True,
            "likely_files": [{"file": fixes[0]["file"], "line_range": "2"}],
            "single_problem_file": {"file": fixes[0]["file"], "line_range": "2", "snippet": "x", "code_fix_suggestion": "y"},
            "root_cause": {"reason": "total is wrong"},
            "fixes": fixes}}

    def test_checked_fixes_become_the_patch_without_a_model(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            (repo / "calc.js").write_text("a = 1\ntotal = 1\nb = 1\ntotal = 1\n", encoding="utf-8")
            (repo / "other.js").write_text("z = 1\n", encoding="utf-8")
            fixes = [
                {"file": "calc.js", "start_line": 2, "end_line": 2, "old_code": "total = 1",
                 "new_code": "total = 2", "why": "wrong total", "syntax": "ok", "warnings": []},
                {"file": "other.js", "start_line": 1, "end_line": 1, "old_code": "z = 1",
                 "new_code": "z = 2", "why": "also wrong", "syntax": "ok", "warnings": []},
            ]
            env = {"BASE_ROOT_DIRECTORY": str(repo)}  # no model configured at all
            with patch.dict("os.environ", env, clear=True):
                out = self.agent.execute(self._analysis_state(repo, fixes))
            self.assertIsNone(out["error"], out["error"])
            patched = out["code_patch"]
            change = patched["patch"]["changes"][0]
            self.assertEqual(len(patched["patch"]["changes"]), 1)
            # the same text occurs twice, so context was added to make the match unique
            self.assertEqual((repo / "calc.js").read_text(encoding="utf-8").count(change["old_code"]), 1)
            self.assertIn("+total = 2", patched["patched_files"][0]["diff"])
            self.assertEqual(patched["validation"]["source"], "analysis_fixes")
            # the edit in the other file is a second patch of the same proposal, nothing is dropped
            self.assertEqual([Path(p["file_path"]).name for p in patched["patches"]], ["calc.js", "other.js"])
            self.assertEqual([Path(p["file_path"]).name for p in patched["patched_files"]], ["calc.js", "other.js"])
            self.assertIn("+z = 2", patched["patched_files"][1]["diff"])
            self.assertEqual(patched["remaining_fixes"], [])
            self.assertFalse(patched["patch_applied"])
            self.assertEqual((repo / "calc.js").read_text(encoding="utf-8").count("total = 2"), 0)
            self.assertEqual((repo / "other.js").read_text(encoding="utf-8"), "z = 1\n")

    def test_patch_from_checked_fixes_reports_zero_usage_not_unavailable(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            (repo / "calc.js").write_text("a = 1\ntotal = 1\n", encoding="utf-8")
            fixes = [{"file": "calc.js", "start_line": 2, "end_line": 2, "old_code": "total = 1",
                      "new_code": "total = 2", "why": "w", "syntax": "ok", "warnings": []}]
            env = {"BASE_ROOT_DIRECTORY": str(repo), "LLM_PROVIDER": "google"}
            agent = CodingAgent()
            agent.last_llm_usage = {"total_tokens": 999, "call_count": 5}  # left over from an earlier run
            with patch.dict("os.environ", env, clear=True):
                out = agent.execute(self._analysis_state(repo, fixes))
            usage = out["code_patch"]["llm_usage"]
            self.assertEqual((usage["total_tokens"], usage["call_count"]), (0, 0))
            self.assertTrue(usage["usage_available"])  # known to be zero: no model was called
            self.assertEqual(usage["provider"], "google")

    def test_vbscript_structure_check_is_not_run_on_other_languages(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            (repo / "app.js").write_text("function a() {\n  return 1\n}\ntotal = 1\n", encoding="utf-8")
            (repo / "page.asp").write_text("Function A()\n  A = 1\nEnd Function\ntotal = 1\n", encoding="utf-8")
            for name, old_code, new_code in (("app.js", "total = 1", "total = 2"),
                                             ("page.asp", "End Function", "'")):
                fixes = [{"file": name, "start_line": 4 if name == "app.js" else 3, "end_line": 4 if name == "app.js" else 3,
                          "old_code": old_code, "new_code": new_code, "why": "w", "syntax": "not checked", "warnings": []}]
                with patch.dict("os.environ", {"BASE_ROOT_DIRECTORY": str(repo)}, clear=True):
                    out = self.agent.execute(self._analysis_state(repo, fixes))
                warnings = out["code_patch"]["validation"]["structural_warnings"]
                if name == "app.js":
                    self.assertEqual(warnings, [])        # "function" in JavaScript is not a VBScript Function
                else:
                    self.assertTrue(warnings)             # a real unbalanced VBScript Function is still caught

    def test_a_fix_that_cannot_be_patched_is_listed_not_dropped(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            (repo / "calc.js").write_text("a = 1\ntotal = 1\n", encoding="utf-8")
            (repo / "other.js").write_text("z = 5\n", encoding="utf-8")  # no longer what the analysis saw
            fixes = [
                {"file": "calc.js", "start_line": 2, "end_line": 2, "old_code": "total = 1",
                 "new_code": "total = 2", "why": "w", "syntax": "ok", "warnings": []},
                {"file": "other.js", "start_line": 1, "end_line": 1, "old_code": "z = 1",
                 "new_code": "z = 2", "why": "w", "syntax": "ok", "warnings": []},
            ]
            with patch.dict("os.environ", {"BASE_ROOT_DIRECTORY": str(repo)}, clear=True):
                out = self.agent.execute(self._analysis_state(repo, fixes))
            patched = out["code_patch"]
            self.assertEqual(len(patched["patches"]), 1)
            self.assertEqual([f["file"] for f in patched["remaining_fixes"]], ["other.js"])
            self.assertIn("other.js", patched["remaining_fixes"][0]["problem"])

    def _two_file_repo(self, repo):
        (repo / "calc.js").write_text("a = 1\ntotal = 1\n", encoding="utf-8")
        (repo / "other.js").write_text("z = 1\n", encoding="utf-8")
        edits = [(repo / "calc.js", "total = 1", "total = 2"), (repo / "other.js", "z = 1", "z = 2")]
        return [(path, PatchProposal(summary="s", risk="low",
                                     changes=[PatchChange(operation="replace", old_code=old, new_code=new)]))
                for path, old, new in edits]

    def test_apply_patch_set_changes_every_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            targets = self._two_file_repo(repo)
            result = self.agent.apply_patch_set(targets, backup_root=repo / "backup", ticket_id="T-1", repo_root=repo)
            self.assertTrue(result["patch_applied"])
            self.assertEqual((repo / "calc.js").read_text(encoding="utf-8"), "a = 1\ntotal = 2\n")
            self.assertEqual((repo / "other.js").read_text(encoding="utf-8"), "z = 2\n")
            self.assertEqual(len(result["backup_files"]), 2)
            self.assertEqual(result["changes_count"], 2)

    def test_apply_patch_set_changes_nothing_when_one_patch_cannot_apply(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            targets = self._two_file_repo(repo)
            (repo / "other.js").write_text("z = 9\n", encoding="utf-8")  # edited since the patch was made
            with self.assertRaises(ValueError):
                self.agent.apply_patch_set(targets, backup_root=repo / "backup", ticket_id="T-1", repo_root=repo)
            self.assertEqual((repo / "calc.js").read_text(encoding="utf-8"), "a = 1\ntotal = 1\n")
            self.assertEqual((repo / "other.js").read_text(encoding="utf-8"), "z = 9\n")

    def test_apply_patch_set_rolls_back_files_already_written(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            targets = self._two_file_repo(repo)
            real = self.agent.apply_patch
            calls = []

            def flaky(path, proposal, **kwargs):
                calls.append(path)
                if len(calls) == 2:
                    raise OSError("disk full")
                return real(path, proposal, **kwargs)

            with patch.object(self.agent, "apply_patch", side_effect=flaky):
                with self.assertRaises(OSError):
                    self.agent.apply_patch_set(targets, backup_root=repo / "backup", ticket_id="T-1", repo_root=repo)
            self.assertEqual((repo / "calc.js").read_text(encoding="utf-8"), "a = 1\ntotal = 1\n")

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
