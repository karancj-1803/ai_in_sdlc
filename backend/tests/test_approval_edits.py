import tempfile
import unittest
from pathlib import Path

from app.services.approval_edits import (
    ApprovalEditError,
    apply_code_analysis_guidance,
    apply_code_development_edits,
    apply_stp_test_cases,
    build_user_test_case,
)


class GuidanceTests(unittest.TestCase):
    def test_notes_are_stored_and_cleared(self):
        report = {"ticket_id": "T-1"}
        with_notes = apply_code_analysis_guidance(report, "  also check auth  ")
        self.assertEqual(with_notes["user_guidance"], "also check auth")
        self.assertNotIn("user_guidance", report)  # the original is not changed
        self.assertNotIn("user_guidance", apply_code_analysis_guidance(with_notes, "  "))

    def test_missing_report_is_refused(self):
        with self.assertRaises(ApprovalEditError):
            apply_code_analysis_guidance(None, "x")


class TestCaseTests(unittest.TestCase):
    RAW = {"description": "Login blocks bad password", "steps": ["Open login", "Enter wrong password"],
           "expected_result": "An error shows"}

    def test_number_follows_existing_cases(self):
        case = build_user_test_case(self.RAW, [{"tc_no": "TC001"}, {"tc_no": "TC007"}])
        self.assertEqual(case["tc_no"], "TC008")
        self.assertEqual(case["source"], "user")
        self.assertEqual(case["execution_steps"][-1]["expected"], "An error shows")
        self.assertIsNone(case["execution_steps"][0]["actions"])

    def test_required_fields(self):
        for key in ("description", "expected_result", "steps"):
            raw = {**self.RAW, key: [] if key == "steps" else " "}
            with self.assertRaises(ApprovalEditError):
                build_user_test_case(raw, [])

    def test_workbook_is_rebuilt_with_the_new_case(self):
        from app.agents.stp_preparation import agent as stp
        calls = {}

        def fake_generate(requirement, output_path=None, data=None, **_):
            calls["cases"] = [c["tc_no"] for c in data["test_cases"]]
            return Path("plan.xlsx")

        original = stp.generate_workbook
        stp.generate_workbook = fake_generate
        try:
            plan = {"test_cases": [{"tc_no": "TC001"}], "output_path": "old.xlsx"}
            updated = apply_stp_test_cases(plan, [self.RAW])
        finally:
            stp.generate_workbook = original
        self.assertEqual(calls["cases"], ["TC001", "TC002"])
        self.assertEqual(updated["output_path"], "plan.xlsx")
        self.assertEqual(len(plan["test_cases"]), 1)  # the original plan is not changed


class CodeDevelopmentEditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.file = self.root / "page.js"
        self.file.write_text("function f() {\n  return 1;\n}\n", encoding="utf-8")
        self.patch = {
            "ticket_id": "T-1",
            "patches": [{"file_path": str(self.file), "source": "model", "patch": {
                "summary": "s", "risk": "low",
                "changes": [{"operation": "replace", "old_code": "return 1;", "new_code": "return 2;"}]}}],
            "patched_files": [], "patch_applied": False, "validation": {"match_count": 1},
        }

    def tearDown(self):
        self.tmp.cleanup()

    def edit(self, new_code):
        return apply_code_development_edits(
            self.patch, [{"file_path": "page.js", "changes": [{"index": 0, "new_code": new_code}]}], self.root)

    def test_edit_updates_patch_and_diff_but_not_old_code(self):
        updated = self.edit("return 3;")
        change = updated["patches"][0]["patch"]["changes"][0]
        self.assertEqual((change["old_code"], change["new_code"]), ("return 1;", "return 3;"))
        self.assertIn("+  return 3;", updated["patched_files"][0]["diff"])
        self.assertEqual(updated["validation"]["source"], "edited")
        self.assertEqual(self.patch["patches"][0]["patch"]["changes"][0]["new_code"], "return 2;")

    def test_empty_or_no_op_edit_is_refused(self):
        for bad in ("", "return 1;"):
            with self.assertRaises(ApprovalEditError):
                self.edit(bad)

    def test_unknown_file_or_change_is_refused(self):
        with self.assertRaises(ApprovalEditError):
            apply_code_development_edits(self.patch, [{"file_path": "other.js", "changes": []}], self.root)
        with self.assertRaises(ApprovalEditError):
            apply_code_development_edits(
                self.patch, [{"file_path": "page.js", "changes": [{"index": 5, "new_code": "x"}]}], self.root)

    def test_applied_patch_cannot_be_edited(self):
        with self.assertRaises(ApprovalEditError):
            apply_code_development_edits({**self.patch, "patch_applied": True}, [], self.root)


if __name__ == "__main__":
    unittest.main()
