import hashlib
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from app.agents.code_development.agent import CodingAgent, PatchChange, PatchProposal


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

    def test_rework_prompt_includes_full_review_and_latest_patch_context(self):
        feedback = {
            "overallResult": "FAIL",
            "reviewFindings": [{
                "title": "Unsafe command construction",
                "description": "Untrusted input reaches the command invocation.",
                "file": "src/handler.py",
                "line": 12,
                "recommendation": "Avoid shell command construction.",
            }],
        }
        report = {
            "ticket_summary": "Handle uploads safely",
            "review_feedback_for_rework": feedback,
            "previous_patch_for_rework": {"summary": "Initial upload fix"},
        }

        context = self.agent._problem_context(report, "src/handler.py")
        locations = self.agent._review_locations(feedback)

        self.assertIn("latest developed patch", context)
        self.assertIn("Unsafe command construction", context)
        self.assertIn("Initial upload fix", context)
        self.assertEqual(locations, [{"file": "src/handler.py", "start": 12, "end": 12}])

    def test_rework_targets_a_rule_finding_when_the_model_review_listed_none(self):
        feedback = {
            "overallResult": "FAIL",
            "reviewFindings": [],
            "standardsAnalysis": {"findings": [
                {"severity": "HIGH", "title": "Unsafe HTML sink", "file": "src/Form.jsx", "line": 20,
                 "recommendation": "Render the value as text."},
                {"severity": "MEDIUM", "title": "Minor", "file": "src/App.jsx", "line": 3},
            ]},
        }

        self.assertEqual(self.agent._review_locations(feedback), [{"file": "src/Form.jsx", "start": 20, "end": 20}])

    def test_rework_prompt_shows_current_code_of_the_previous_patch_and_no_stale_hint(self):
        feedback = {"overallResult": "FAIL", "standardsAnalysis": {"findings": [
            {"severity": "HIGH", "title": "Unsafe HTML sink", "file": "src/Form.jsx", "line": 20,
             "recommendation": "Render the value as text."}]}}
        report = {
            "review_feedback_for_rework": feedback,
            "previous_patch_for_rework": {
                "summary": "Keep the due date",
                "patched_files": [{"file_path": "src/Form.jsx", "diff": "-OLD_LINE\n+NEW_LINE"}],
                "patches": [{"file_path": "src/Form.jsx",
                             "patch": {"changes": [{"old_code": "OLD_LINE", "new_code": "NEW_LINE"}]}}],
            },
            "single_problem_file": {"code_fix_suggestion": "STALE_HINT"},
            "recommended_fix_strategy": "STALE_STRATEGY",
        }

        context = self.agent._problem_context(report, "src/Form.jsx")
        hint = self.agent._recommendation(report, [], [], "src/Form.jsx")

        self.assertIn("NEW_LINE", context)
        self.assertNotIn("OLD_LINE", context)
        self.assertIn("Render the value as text.", hint)
        self.assertNotIn("STALE", hint)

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

    def test_validation_accepts_several_changes_in_one_file(self):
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
            self.assertTrue(result.valid, result.errors)
            self.assertEqual(result.match_count, 2)
            self.assertEqual(self.agent.apply_changes_for_preview(target, patch).replace("\r\n", "\n"),
                             "Dim changed_first\nDim changed_second\n")

    def test_validation_checks_each_change_against_the_text_the_earlier_ones_leave(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "a.js"
            target.write_text("a = 1\nb = 2\n", encoding="utf-8")
            # the first change makes `b = 2` appear twice, so the second is now ambiguous
            patch = PatchProposal(summary="s", risk="r", changes=[
                PatchChange(operation="replace", old_code="a = 1", new_code="b = 2"),
                PatchChange(operation="replace", old_code="b = 2", new_code="b = 3"),
            ])
            result = self.agent.validate_patch(patch, target)
            self.assertFalse(result.valid)
            self.assertIn("ambiguous", result.errors[0])

    def test_validation_rejects_too_many_changes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "a.js"
            target.write_text("x\n", encoding="utf-8")
            changes = [PatchChange(operation="replace", old_code="x", new_code="y")] * 13
            result = self.agent.validate_patch(PatchProposal(summary="s", risk="r", changes=changes), target)
            self.assertFalse(result.valid)
            self.assertIn("at most", result.errors[0])

    def test_fixes_in_one_file_become_one_patch_with_one_change_each(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            body = "".join(f"line {n}\n" for n in range(1, 41))
            (repo / "big.js").write_text(body, encoding="utf-8")
            fixes = [
                {"file": "big.js", "start_line": 3, "end_line": 3, "old_code": "line 3", "new_code": "LINE 3", "why": "one", "syntax": "ok"},
                {"file": "big.js", "start_line": 30, "end_line": 30, "old_code": "line 30", "new_code": "LINE 30", "why": "two", "syntax": "ok"},
            ]
            with patch.dict("os.environ", {"BASE_ROOT_DIRECTORY": str(repo)}, clear=True):
                out = self.agent.execute(self._analysis_state(repo, fixes))
            cp = out["code_patch"]
            self.assertEqual(len(cp["patches"]), 1)
            self.assertEqual(len(cp["patches"][0]["patch"]["changes"]), 2)
            self.assertEqual(len(cp["patched_files"]), 1)
            # Shown paths are relative to the repo root: no folder from the server's disk leaks out.
            self.assertEqual(cp["patched_files"][0]["file_path"], "big.js")
            self.assertNotIn(str(repo), cp["patched_files"][0]["diff"])
            self.assertEqual(cp["remaining_fixes"], [])
            self.assertIn("one; two", cp["summary"])

    def test_fixes_close_together_are_merged_into_one_change(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            (repo / "near.js").write_text("".join(f"line {n}\n" for n in range(1, 21)), encoding="utf-8")
            fixes = [
                {"file": "near.js", "start_line": 9, "end_line": 9, "old_code": "line 9", "new_code": "A", "why": "x", "syntax": "ok"},
                {"file": "near.js", "start_line": 10, "end_line": 10, "old_code": "line 10", "new_code": "B", "why": "y", "syntax": "ok"},
            ]
            with patch.dict("os.environ", {"BASE_ROOT_DIRECTORY": str(repo)}, clear=True):
                out = self.agent.execute(self._analysis_state(repo, fixes))
            changes = out["code_patch"]["patches"][0]["patch"]["changes"]
            self.assertEqual(len(changes), 1)
            self.assertIn("A\nB", changes[0]["new_code"])

    def test_one_bad_fix_does_not_sink_the_others_in_the_same_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            (repo / "f.js").write_text("a = 1\nb = 2\nc = 3\n", encoding="utf-8")
            fixes = [
                {"file": "f.js", "start_line": 1, "end_line": 1, "old_code": "a = 1", "new_code": "a = 9", "why": "ok", "syntax": "ok"},
                {"file": "f.js", "start_line": 2, "end_line": 2, "old_code": "b = 99", "new_code": "b = 9", "why": "stale", "syntax": "ok"},
            ]
            with patch.dict("os.environ", {"BASE_ROOT_DIRECTORY": str(repo)}, clear=True):
                out = self.agent.execute(self._analysis_state(repo, fixes))
            cp = out["code_patch"]
            self.assertEqual(len(cp["patches"][0]["patch"]["changes"]), 1)
            self.assertEqual(len(cp["remaining_fixes"]), 1)

    def test_diff_headers_are_on_their_own_lines(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "a.js"
            target.write_text("a = 1\nb = 2\n", encoding="utf-8")
            patch = PatchProposal(summary="s", risk="r", changes=[
                PatchChange(operation="replace", old_code="b = 2", new_code="b = 3")])
            lines = self.agent.generate_diff(target, patch).splitlines()
            self.assertTrue(lines[0].startswith("--- "))
            self.assertTrue(lines[1].startswith("+++ "))
            self.assertTrue(lines[2].startswith("@@"))

    def test_function_ranges_come_from_the_code_analysis_indexer(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            source = "import os\n\ndef a():\n    return 1\n\ndef b():\n    x = 2\n    return x\n"
            (repo / "m.py").write_text(source, encoding="utf-8")
            ranges = self.agent.function_ranges(str(repo), repo / "m.py")
            self.assertEqual(sorted(ranges), [(3, 4), (6, 8)])
            block = self.agent.expand_to_function(source.splitlines(), 7, 7, ranges=ranges)
            self.assertEqual(block[0], "def b():")

    def test_jsx_tag_and_syntax_problems_are_flagged(self):
        agent = self.agent
        old = "export default function A() {\n  return (\n    <div>\n      <p>Don't stop</p>\n    </div>\n  )\n}\n"
        self.assertEqual(agent.validate_structure(Path("A.jsx"), old, old.replace("Don't stop", "Go on"))["warnings"], [])
        dropped = agent.validate_structure(Path("A.jsx"), old, old.replace("    </div>\n", ""))["warnings"]
        self.assertTrue(any("<div>" in w for w in dropped))
        selfclosed = old.replace("<p>Don't stop</p>", "<input value={a > b} />")
        self.assertEqual(agent.validate_structure(Path("A.jsx"), old, selfclosed)["warnings"], [])

    def test_strings_comments_and_regexes_do_not_confuse_the_bracket_check(self):
        agent = self.agent
        old = "const a = '(';\n// }\nconst r = /[(]/;\nconst t = `${f({x: 1})}`;\n"
        new = old.replace("const a = '(';", "const a = ')))';")
        self.assertEqual(agent.validate_structure(Path("a.js"), old, new)["warnings"], [])
        broken = old + "if (a) {\n"
        self.assertTrue(agent.validate_structure(Path("a.js"), old, broken)["warnings"])

    def test_typescript_html_sql_and_xml_checks(self):
        agent = self.agent
        ts = "const x: number = 1;\n"
        self.assertEqual(agent.validate_structure(Path("a.ts"), ts, ts.replace("1", "2"))["warnings"], [])
        self.assertTrue(agent.validate_structure(Path("a.ts"), ts, "const x: number = ;\n")["warnings"])
        html = "<div><p>hi</p></div>\n"
        self.assertTrue(agent.validate_structure(Path("a.html"), html, "<div><p>hi</div>\n")["warnings"])
        sql = "BEGIN\n  IF a THEN\n    b;\n  END IF;\nEND;\n"
        self.assertTrue(agent.validate_structure(Path("a.sql"), sql, sql.replace("  END IF;\n", ""))["warnings"])
        xml = "<a><b/></a>\n"
        self.assertTrue(agent.validate_structure(Path("a.xml"), xml, "<a><b></a>\n")["warnings"])

    def _need_oxc(self):
        from app.agents.code_development import code_checks
        if not (code_checks.TOOLS_DIR / "node_modules" / "rolldown").is_dir():
            self.skipTest("backend/tools is not installed (run npm install there)")

    def test_jsx_is_parsed_for_real_when_the_tools_package_is_installed(self):
        self._need_oxc()
        old = "export default function A() {\n  return <div><p>hi</p></div>\n}\n"
        # brackets and tags stay balanced, so only a parser can see this is broken
        new = old.replace("return <div>", "return = <div>")
        warnings = self.agent.validate_structure(Path("A.jsx"), old, new)["warnings"]
        self.assertTrue(any("no longer parses" in w for w in warnings), warnings)
        self.assertEqual(self.agent.validate_structure(Path("A.jsx"), old, old.replace("hi", "bye"))["warnings"], [])

    def test_tsx_generics_enums_and_jsx_in_js_files_parse(self):
        self._need_oxc()
        from app.agents.code_development.code_checks import syntax_status
        self.assertEqual(syntax_status(Path("a.tsx"), "const a = <T,>(x: T) => <div>{x}</div>\nenum E { A }\n"), "ok")
        self.assertEqual(syntax_status(Path("a.js"), "import x from 'y'\nexport const z = <b/>\n"), "ok")
        self.assertNotIn(syntax_status(Path("a.ts"), "const x: number = ;"), ("ok", "not checked"))

    def test_css_scss_and_less_are_parsed_for_real(self):
        self._need_oxc()
        agent = self.agent
        css = ".a { color: red; }\n.b > .c { margin: 0 }\n"
        self.assertEqual(agent.validate_structure(Path("s.css"), css, css.replace("red", "blue"))["warnings"], [])
        dropped = agent.validate_structure(Path("s.css"), css, css.replace("margin: 0 }", "margin: 0"))["warnings"]
        self.assertTrue(any("no longer parses" in w for w in dropped), dropped)
        self.assertTrue(any("Bracket balance" in w for w in dropped), dropped)
        scss = "$c: red;\n// note\n.a { .b { color: $c; } }\n"
        self.assertEqual(agent.validate_structure(Path("s.scss"), scss, scss.replace("red", "blue"))["warnings"], [])
        self.assertTrue(agent.validate_structure(Path("s.scss"), scss, scss.rstrip()[:-1])["warnings"])
        less = "@c: red;\n.a { .m(); color: @c }\n"
        self.assertEqual(agent.validate_structure(Path("s.less"), less, less.replace("red", "blue"))["warnings"], [])

    def test_plain_sql_is_parsed_in_any_common_dialect(self):
        try:
            import sqlglot  # noqa: F401
        except ImportError:
            self.skipTest("sqlglot is not installed")
        agent = self.agent
        sql = "SELECT a, b FROM t WHERE x = 1;\nUPDATE t SET a = 1 WHERE id = 2;\n"
        self.assertEqual(agent.validate_structure(Path("q.sql"), sql, sql.replace("x = 1", "x = 2"))["warnings"], [])
        broken = agent.validate_structure(Path("q.sql"), sql, sql.replace("WHERE x = 1", "WHERE x = AND"))["warnings"]
        self.assertTrue(any("no longer parses" in w for w in broken), broken)
        paren = agent.validate_structure(Path("q.sql"), sql, sql.replace("WHERE x = 1", "WHERE (x = 1"))["warnings"]
        self.assertTrue(paren)
        tsql = "SELECT TOP 5 * FROM t;\n"  # T-SQL only: still fine, because one dialect reads it
        self.assertEqual(agent.validate_structure(Path("q.sql"), tsql, tsql.replace("5", "9"))["warnings"], [])
        # a file no dialect can read to begin with is not judged
        odd = "THIS IS (NOT SQL\n"
        self.assertEqual(agent.validate_structure(Path("q.sql"), odd, odd + "x\n")["warnings"].count("no longer parses"), 0)

    def test_sql_without_sqlglot_and_plsql_files_are_not_judged(self):
        from app.agents.code_development import code_checks
        with patch.dict("sys.modules", {"sqlglot": None}):
            self.assertEqual(code_checks.syntax_status(Path("q.sql"), "SELECT ("), "not checked")
        self.assertEqual(code_checks.syntax_status(Path("p.pkb"), "CREATE PACKAGE BODY p AS BEGIN NULL; END;"), "not checked")

    def test_without_the_tools_package_jsx_and_css_are_not_judged_and_nothing_crashes(self):
        from app.agents.code_development import code_checks
        with patch.object(code_checks, "TOOLS_DIR", Path("does-not-exist")):
            for name in ("a.jsx", "a.tsx", "a.css", "a.scss", "a.less"):
                self.assertEqual(code_checks.syntax_status(Path(name), "<div>"), "not checked", name)

    def test_java_syntax_error_is_flagged_but_missing_symbols_are_not(self):
        import shutil
        if not shutil.which("javac"):
            self.skipTest("javac is not installed")
        ok = "public class A {\n  int f() { return g(); }\n}\n"          # g() is unknown: not a syntax error
        self.assertEqual(self.agent.validate_structure(Path("A.java"), ok, ok.replace("g()", "h()"))["warnings"], [])
        self.assertTrue(self.agent.validate_structure(Path("A.java"), ok, ok.replace("f()", "f("))["warnings"])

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

    def test_checked_fixes_are_the_fallback_when_no_model_is_available(self):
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
            self.assertEqual(patched["validation"]["source"], "analysis_fixes_fallback")  # no model was configured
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
            env = {"BASE_ROOT_DIRECTORY": str(repo), "LLM_PROVIDER": "gemini"}
            agent = CodingAgent()
            agent.last_llm_usage = {"total_tokens": 999, "call_count": 5}  # left over from an earlier run
            with patch.dict("os.environ", env, clear=True):
                out = agent.execute(self._analysis_state(repo, fixes))
            usage = out["code_patch"]["llm_usage"]
            self.assertEqual((usage["total_tokens"], usage["call_count"]), (0, 0))
            self.assertTrue(usage["usage_available"])  # known to be zero: no model was called
            self.assertEqual(usage["provider"], "gemini")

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

    def test_prompt_names_the_language_of_the_file(self):
        def prompt(name):
            return self.agent.build_patch_prompt("T-1", name, {}, {}, "s", "f", [], [])
        self.assertIn("Classic ASP", prompt("a/page.asp"))
        self.assertIn("javascript source file", prompt("src/App.jsx"))
        self.assertIn("csharp source file", prompt("Orders.cs"))
        self.assertNotIn("VBScript", prompt("Orders.cs"))
        self.assertIn("a source file", prompt("notes.xyz"))

    def test_expand_to_function_finds_the_enclosing_block_in_other_languages(self):
        js = ["const x = 1;", "function total(a) {", "  if (a) {", "    return 1;", "  }", "  return 2;", "}", "after();"]
        out = self.agent.expand_to_function(js, 4, 4, language=self.agent.language_of("a.js"))
        self.assertEqual(out, js[1:7])
        py = ["import os", "", "def total(a):", "    if a:", "        return 1", "    return 2", "", "x = 1"]
        out = self.agent.expand_to_function(py, 5, 5, language=self.agent.language_of("a.py"))
        self.assertEqual(out[0], "def total(a):")
        self.assertEqual(out[-1], "    return 2")
        java = ["class A {", "  public int total(int a) {", "    return a;", "  }", "}"]
        out = self.agent.expand_to_function(java, 3, 3, language=self.agent.language_of("A.java"))
        self.assertEqual(out, java[1:4])

    def test_expand_to_function_falls_back_to_a_window_without_a_block(self):
        lines = ["a", "b", "c"]
        out = self.agent.expand_to_function(lines, 2, 2, language=self.agent.language_of("x.css"))
        self.assertEqual(out, lines)

    def test_structure_check_flags_a_patch_that_breaks_brackets_or_syntax(self):
        agent = self.agent
        js_old = "function a() {\n  return f(1);\n}\n"
        self.assertEqual(agent.validate_structure(Path("a.js"), js_old, js_old.replace("f(1)", "f(2)"))["warnings"], [])
        broken = agent.validate_structure(Path("a.js"), js_old, js_old.replace("f(1);", "f(1;"))["warnings"]
        self.assertTrue(any("Bracket balance" in w for w in broken))
        py_old = "def a():\n    return 1\n"
        py_bad = agent.validate_structure(Path("a.py"), py_old, "def a(:\n    return 1\n")["warnings"]
        self.assertTrue(any("no longer parses" in w for w in py_bad))
        # an existing oddity is not blamed on the patch
        self.assertEqual(agent.validate_structure(Path("a.py"), "x = (\n", "x = (\n")["warnings"], [])

    def test_a_patch_that_breaks_another_language_is_warned_about_end_to_end(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            (repo / "calc.py").write_text("def a():\n    return 1\n", encoding="utf-8")
            fixes = [{"file": "calc.py", "start_line": 2, "end_line": 2, "old_code": "    return 1",
                      "new_code": "    return (1", "why": "w", "syntax": "not checked", "warnings": []}]
            with patch.dict("os.environ", {"BASE_ROOT_DIRECTORY": str(repo)}, clear=True):
                out = self.agent.execute(self._analysis_state(repo, fixes))
            self.assertTrue(out["code_patch"]["validation"]["structural_warnings"])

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
            self.assertEqual(
                result["applied_file_hashes"],
                {
                    str(repo / "calc.js"): hashlib.sha256((repo / "calc.js").read_bytes()).hexdigest(),
                    str(repo / "other.js"): hashlib.sha256((repo / "other.js").read_bytes()).hexdigest(),
                },
            )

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

    def _mark(self, name, proposal):
        """The marker depends on where the fix lands, so it needs the file the patch is for."""
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / name
            target.write_text(proposal.changes[0].old_code + "\n", encoding="utf-8")
            return self.agent._annotate_ticket_marker(target, proposal, "DUM-9")

    def test_ticket_marker_is_added_after_a_single_line_fix(self):
        proposal = PatchProposal(summary="s", risk="low", changes=[
            PatchChange(operation="replace", old_code="onAdd(title, null)", new_code="onAdd(title, dueDate)"),
        ])
        marked = self._mark("TaskForm.jsx", proposal)
        self.assertEqual(marked.changes[0].new_code, "onAdd(title, dueDate) // DUM-9 fix")

    def test_ticket_marker_wraps_a_multiple_line_fix(self):
        proposal = PatchProposal(summary="s", risk="low", changes=[
            PatchChange(operation="replace", old_code="old", new_code="function f() {\n  return 1\n}"),
        ])
        marked = self._mark("App.js", proposal)
        self.assertTrue(marked.changes[0].new_code.startswith("// DUM-9 starts\n"))
        self.assertTrue(marked.changes[0].new_code.endswith("// DUM-9 ends"))

    def test_ticket_marker_uses_python_comment_syntax(self):
        proposal = PatchProposal(summary="s", risk="low", changes=[
            PatchChange(operation="replace", old_code="return 1", new_code="return 2"),
        ])
        marked = self._mark("app.py", proposal)
        self.assertEqual(marked.changes[0].new_code, "return 2  # DUM-9 fix")


class ModelWritesTheFixTests(unittest.TestCase):
    """Code analysis locates the problem and recommends a fix; Code Development writes the fix."""

    def setUp(self):
        self.agent = CodingAgent()
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        (self.repo / "calc.js").write_text("a = 1\ntotal = 1\nb = 1\n", encoding="utf-8")
        self.prompts = []

    def tearDown(self):
        self.tmp.cleanup()

    def _fix(self, new_code="total = 2"):
        return {"file": "calc.js", "start_line": 2, "end_line": 2, "old_code": "total = 1",
                "new_code": new_code, "why": "wrong total", "syntax": "ok", "warnings": []}

    def _state(self, fixes=None, with_range=True):
        report = {"ticket_id": "T-1", "repo_root": str(self.repo), "code_change_required": True,
                  "recommended_fix_strategy": "Fix the total", "root_cause": {"reason": "total is wrong"}}
        if with_range:
            report["single_problem_file"] = {"file": "calc.js", "line_range": "2-2", "snippet": "total = 1",
                                             "code_fix_suggestion": "make total 2"}
            report["likely_files"] = [{"file": "calc.js", "line_range": "2-2"}]
        if fixes is not None:
            report["fixes"] = fixes
        return {"code_analysis_report": report}

    def _model(self, *proposals, usage=None):
        """A stand-in model: records each request and answers with the proposals in turn."""
        answers = list(proposals)

        def generate(**kwargs):
            self.prompts.append(kwargs["patch_prompt"])
            if usage:
                self.agent.last_llm_usage = dict(usage)
            answer = answers.pop(0) if len(answers) > 1 else answers[0]
            if isinstance(answer, Exception):
                raise answer
            return answer
        return patch.object(self.agent, "generate_patch", side_effect=generate)

    @staticmethod
    def _proposal(old="total = 1", new="total = 3"):
        return PatchProposal(summary="the model's fix", risk="low",
                             changes=[PatchChange(operation="replace", old_code=old, new_code=new)])

    def test_the_model_writes_the_patch_and_the_recommended_fix_is_only_a_hint(self):
        with self._model(self._proposal(new="total = 3")), patch.dict("os.environ", {}, clear=True):
            out = self.agent.execute(self._state(fixes=[self._fix("total = 2")]))
        self.assertIsNone(out["error"], out["error"])
        patched = out["code_patch"]
        self.assertEqual(patched["validation"]["source"], "model")
        self.assertIn("+total = 3", patched["patched_files"][0]["diff"])      # the model's answer, not analysis's "total = 2"
        self.assertNotIn("+total = 2", patched["patched_files"][0]["diff"])
        prompt = self.prompts[0]
        self.assertIn("recommendation, not the answer", prompt)
        self.assertIn("total = 2", prompt)                                    # the recommendation is shown to the model
        self.assertIn("Fix the total", prompt)

    def test_no_fixes_at_all_still_gets_a_patch_from_the_located_problem(self):
        with self._model(self._proposal()), patch.dict("os.environ", {}, clear=True):
            out = self.agent.execute(self._state(fixes=[]))
        self.assertIsNone(out["error"], out["error"])
        self.assertEqual(out["code_patch"]["validation"]["source"], "model")
        self.assertIn("lines 2-2", self.prompts[0])
        self.assertIn("make total 2", self.prompts[0])   # the report's free-text suggestion still reaches the model

    def test_a_report_without_fixes_or_a_range_is_an_error(self):
        with patch.dict("os.environ", {}, clear=True):
            out = self.agent.execute(self._state(fixes=[], with_range=False))
        self.assertIsNone(out["code_patch"])
        self.assertIn("names no file and line range", out["error"])
        # A failure leaves nothing to approve: the workflow ends the run rather than waiting on it.
        self.assertFalse(out["pending_approval"])
        self.assertFalse(out["approval_next"])

    def test_a_rejected_patch_is_sent_back_once_with_the_reasons(self):
        bad = self._proposal(old="total = 99")   # not in the file
        with self._model(bad, self._proposal()), patch.dict("os.environ", {}, clear=True):
            out = self.agent.execute(self._state(fixes=[self._fix()]))
        self.assertEqual(len(self.prompts), 2)
        self.assertIn("previous patch was rejected", self.prompts[1])
        self.assertIn("not found", self.prompts[1])
        self.assertEqual(out["code_patch"]["validation"]["source"], "model")

    def test_a_patch_that_breaks_syntax_is_sent_back(self):
        (self.repo / "calc.py").write_text("def a():\n    return 1\n", encoding="utf-8")
        state = self._state(fixes=[], with_range=False)
        state["code_analysis_report"]["single_problem_file"] = {"file": "calc.py", "line_range": "2-2"}
        broken = self._proposal(old="    return 1", new="    return (1")
        fixed = self._proposal(old="    return 1", new="    return 2")
        with self._model(broken, fixed), patch.dict("os.environ", {}, clear=True):
            out = self.agent.execute(state)
        self.assertIn("no longer parses", self.prompts[1])
        self.assertIn("+    return 2", out["code_patch"]["patched_files"][0]["diff"])

    def test_the_checked_fix_is_the_fallback_when_the_model_fails(self):
        with self._model(ValueError("provider down")), patch.dict("os.environ", {}, clear=True):
            out = self.agent.execute(self._state(fixes=[self._fix("total = 2")]))
        patched = out["code_patch"]
        self.assertEqual(patched["validation"]["source"], "analysis_fixes_fallback")
        self.assertIn("+total = 2", patched["patched_files"][0]["diff"])
        self.assertTrue(any("provider down" in e for e in patched["validation"]["model_errors"]))
        self.assertEqual(len(self.prompts), 1)   # a provider failure is not retried with the same input

    def test_the_checked_fix_is_the_fallback_when_the_retry_fails_too(self):
        bad = self._proposal(old="total = 99")
        with self._model(bad, bad), patch.dict("os.environ", {}, clear=True):
            out = self.agent.execute(self._state(fixes=[self._fix("total = 2")]))
        self.assertEqual(len(self.prompts), 2)
        self.assertEqual(out["code_patch"]["validation"]["source"], "analysis_fixes_fallback")

    def test_model_failure_without_a_fix_is_reported_not_hidden(self):
        with self._model(ValueError("no key")), patch.dict("os.environ", {}, clear=True):
            out = self.agent.execute(self._state(fixes=[]))
        self.assertIsNone(out["code_patch"])
        self.assertIn("no key", out["error"])

    def test_each_file_gets_its_own_model_call_and_usage_is_summed(self):
        (self.repo / "other.js").write_text("z = 1\n", encoding="utf-8")
        fixes = [self._fix(), {"file": "other.js", "start_line": 1, "end_line": 1, "old_code": "z = 1",
                               "new_code": "z = 2", "why": "w", "syntax": "ok", "warnings": []}]
        usage = {"input_tokens": 100, "output_tokens": 10, "total_tokens": 110, "call_count": 1,
                 "usage_available": True, "source": "provider", "provider": "gemini", "model": "m"}
        with self._model(self._proposal(), self._proposal(old="z = 1", new="z = 9"), usage=usage), \
                patch.dict("os.environ", {}, clear=True):
            out = self.agent.execute(self._state(fixes=fixes))
        self.assertEqual(len(self.prompts), 2)
        self.assertEqual(len(out["code_patch"]["patches"]), 2)
        total = out["code_patch"]["llm_usage"]
        self.assertEqual((total["total_tokens"], total["call_count"]), (220, 2))

    def test_one_file_can_fall_back_while_another_keeps_the_model_patch(self):
        (self.repo / "other.js").write_text("z = 1\n", encoding="utf-8")
        fixes = [self._fix("total = 2"), {"file": "other.js", "start_line": 1, "end_line": 1, "old_code": "z = 1",
                                          "new_code": "z = 2", "why": "w", "syntax": "ok", "warnings": []}]
        with self._model(self._proposal(), ValueError("boom")), patch.dict("os.environ", {}, clear=True):
            out = self.agent.execute(self._state(fixes=fixes))
        sources = {Path(p["file_path"]).name: p["source"] for p in out["code_patch"]["patches"]}
        self.assertEqual(sources, {"calc.js": "model", "other.js": "analysis_fixes_fallback"})
        self.assertEqual(out["code_patch"]["validation"]["source"], "mixed")

    def test_the_prompt_shows_a_window_not_the_whole_file_twice(self):
        body = "".join(f"line {n}\n" for n in range(1, 400))
        (self.repo / "big.js").write_text(body, encoding="utf-8")
        state = self._state(fixes=[], with_range=False)
        state["code_analysis_report"]["single_problem_file"] = {"file": "big.js", "line_range": "200-200"}
        with self._model(self._proposal(old="line 200", new="LINE 200")), patch.dict("os.environ", {}, clear=True):
            self.agent.execute(state)
        prompt = self.prompts[0]
        self.assertIn("line 200", prompt)
        self.assertNotIn("line 50\n", prompt)    # far outside the window
        self.assertEqual(prompt.count("line 199\n"), 1)  # shown once, not once as context and again as a block


if __name__ == "__main__":
    unittest.main()


class RejectedAnalysisEditTests(unittest.TestCase):
    """An edit code analysis could not verify still marks a place that has to change."""

    def setUp(self):
        self.agent = CodingAgent()
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        (self.repo / "form.js").write_text("send(title, null)\n", encoding="utf-8")
        (self.repo / "app.js").write_text("const task = { deadline: due }\n", encoding="utf-8")
        self.prompts = {}

    def tearDown(self):
        self.tmp.cleanup()

    def _state(self, fixes=True):
        good = {"file": "form.js", "start_line": 1, "end_line": 1, "old_code": "send(title, null)",
                "new_code": "send(title, due)", "why": "date is dropped"}
        return {"code_analysis_report": {
            "ticket_id": "T-1", "repo_root": str(self.repo), "code_change_required": True,
            "single_problem_file": {"file": "form.js", "line_range": "1-1"},
            "fixes": [good] if fixes else [],
            "rejected_fixes": [{"file": "app.js", "start_line": 1, "end_line": 1,
                                "why": "the list reads dueDate", "new_code": "const task = { dueDate: due }",
                                "problem": "app.js: old_code not found in lines 1-1."}]}}

    def _run(self, answers, state):
        def generate(**kwargs):
            name = kwargs["target_file"].name
            self.prompts[name] = kwargs["patch_prompt"]
            if isinstance(answers[name], Exception):
                raise answers[name]
            old, new = answers[name]
            return PatchProposal(summary=name, risk="low",
                                 changes=[PatchChange(operation="replace", old_code=old, new_code=new)])
        with patch.object(self.agent, "generate_patch", side_effect=generate):
            return self.agent.execute(state)

    FORM = ("send(title, null)", "send(title, due)")
    APP = ("const task = { deadline: due }", "const task = { dueDate: due }")

    def test_both_files_are_patched_and_the_model_is_told_why(self):
        out = self._run({"form.js": self.FORM, "app.js": self.APP}, self._state())
        names = sorted(Path(f["file_path"]).name for f in out["code_patch"]["patched_files"])
        self.assertEqual(names, ["app.js", "form.js"])
        self.assertEqual(out["code_patch"]["remaining_fixes"], [])
        self.assertIn("the list reads dueDate", self.prompts["app.js"])

    def test_the_model_is_told_why_a_place_has_no_accepted_edit(self):
        self._run({"form.js": self.FORM, "app.js": self.APP}, self._state())
        self.assertIn("old_code not found in lines 1-1", self.prompts["app.js"])

    def test_a_place_the_model_cannot_patch_is_listed_for_the_reviewer(self):
        out = self._run({"form.js": self.FORM, "app.js": RuntimeError("no answer")}, self._state())
        [left] = out["code_patch"]["remaining_fixes"]
        self.assertEqual(left["file"], "app.js")
        self.assertIn("no answer", left["problem"])

    def test_without_any_checked_fix_the_main_location_is_still_patched(self):
        out = self._run({"form.js": self.FORM, "app.js": self.APP}, self._state(fixes=False))
        self.assertEqual(len(out["code_patch"]["patched_files"]), 2)

    def test_the_fallback_lists_a_rejected_edit_in_the_same_file(self):
        state = self._state()
        report = state["code_analysis_report"]
        report["rejected_fixes"] = [{"file": "form.js", "start_line": 1, "end_line": 1, "why": "also reset",
                                     "problem": "form.js: old_code not found in lines 1-1."}]
        out = self._run({"form.js": RuntimeError("no model")}, state)
        self.assertEqual(out["code_patch"]["validation"]["source"], "analysis_fixes_fallback")
        [left] = out["code_patch"]["remaining_fixes"]
        self.assertIn("also reset", left["problem"])


class MultiFileAndPromptTests(unittest.TestCase):
    """What the model is told, and which files are patched, for a bug spread over several files."""

    def setUp(self):
        self.agent = CodingAgent()
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        (self.repo / "form.js").write_text("send(title, null)\n", encoding="utf-8")
        (self.repo / "app.js").write_text("const task = { deadline: due }\n", encoding="utf-8")
        (self.repo / "list.js").write_text("late = due > today\n", encoding="utf-8")
        self.prompts = {}

    def tearDown(self):
        self.tmp.cleanup()

    def _state(self, fixed=("form.js", "app.js")):
        fixes = {
            "form.js": {"file": "form.js", "start_line": 1, "end_line": 1, "old_code": "send(title, null)",
                        "new_code": "send(title, due)", "why": "date is dropped"},
            "app.js": {"file": "app.js", "start_line": 1, "end_line": 1,
                       "old_code": "const task = { deadline: due }", "new_code": "const task = { dueDate: due }",
                       "why": "the list reads dueDate"},
        }
        return {
            "jira_raw_data": {"Summary": "Late tasks", "Description": "Overdue tasks are not red."},
            "code_analysis_report": {
                "ticket_id": "T-1", "repo_root": str(self.repo), "code_change_required": True,
                "problem_summary": "Due dates are lost",
                "root_cause": {"reason": "three separate mistakes", "file": "form.js", "line_range": "1-1"},
                "single_problem_file": {"file": "form.js", "line_range": "1-1"},
                "likely_files": [{"file": name, "line_range": "1-1", "reason": f"look at {name}"}
                                 for name in ("form.js", "app.js", "list.js")],
                "fixes": [fixes[name] for name in fixed],
            },
        }

    def _run(self, answers, state):
        def generate(**kwargs):
            name = kwargs["target_file"].name
            self.prompts[name] = kwargs["patch_prompt"]
            if answers[name] is None:
                return PatchProposal(summary="no change", risk="low", changes=[])
            old, new = answers[name]
            return PatchProposal(summary=name, risk="low",
                                 changes=[PatchChange(operation="replace", old_code=old, new_code=new)])
        with patch.object(self.agent, "generate_patch", side_effect=generate):
            return self.agent.execute(state)

    ANSWERS = {"form.js": ("send(title, null)", "send(title, due)"),
               "app.js": ("const task = { deadline: due }", "const task = { dueDate: due }"),
               "list.js": ("late = due > today", "late = due < today")}

    def _patched(self, out):
        return sorted(Path(f["file_path"]).name for f in out["code_patch"]["patched_files"])

    def test_the_model_is_told_the_ticket_and_the_root_cause(self):
        self._run(self.ANSWERS, self._state())
        prompt = self.prompts["form.js"]
        for text in ("Overdue tasks are not red.", "Due dates are lost", "three separate mistakes",
                     "look at form.js"):
            self.assertIn(text, prompt)
        self.assertNotIn(": null\n", prompt)

    def test_an_evidence_file_without_a_suggested_edit_is_still_patched(self):
        out = self._run(self.ANSWERS, self._state())
        self.assertEqual(self._patched(out), ["app.js", "form.js", "list.js"])

    def test_every_evidence_file_is_patched_when_analysis_suggested_no_edit(self):
        out = self._run(self.ANSWERS, self._state(fixed=()))
        self.assertEqual(self._patched(out), ["app.js", "form.js", "list.js"])

    def test_an_evidence_only_file_that_needs_no_change_is_reported_not_patched(self):
        out = self._run({**self.ANSWERS, "list.js": None}, self._state())
        self.assertEqual(self._patched(out), ["app.js", "form.js"])
        [left] = out["code_patch"]["remaining_fixes"]
        self.assertEqual(left["file"], "list.js")
        self.assertIn("no change needed", left["problem"])

    def test_each_file_is_told_about_the_changes_in_the_others(self):
        self._run(self.ANSWERS, self._state())
        self.assertIn("const task = { dueDate: due }", self.prompts["form.js"])  # still to come
        self.assertIn("send(title, due)", self.prompts["list.js"])               # already made


class VBScriptHandlingTests(unittest.TestCase):
    def setUp(self):
        self.agent = CodingAgent()

    def test_modifiers_and_one_line_ifs_are_not_a_mismatch(self):
        code = ("Public Function A()\n  If x Then y = 1\n  If x _\n     And z Then\n    y = 2\n"
                "  End If ' done\nEnd Function\nPrivate Sub B\nEnd Sub\n")
        self.assertEqual(self.agent.validate_vbscript_structure_text(code)["warnings"], [])

    def test_only_a_mismatch_the_patch_adds_is_reported(self):
        odd = "Sub A\n  If x Then\n  y = 1\nEnd Sub\n"
        same = self.agent.validate_structure(Path("a.asp"), odd, odd.replace("y = 1", "y = 2"))
        self.assertEqual(same["warnings"], [])
        worse = self.agent.validate_structure(Path("a.asp"), odd, odd.replace("End Sub\n", ""))
        self.assertEqual(len(worse["warnings"]), 1)
        self.assertIn("Sub", worse["warnings"][0])

    def test_the_function_containing_the_lines_is_found_not_the_first_one(self):
        lines = ["Function A()", "  A = 1", "End Function", "Public Sub B", "  x = 1", "End Sub"]
        out = self.agent.expand_to_function(lines, 5, 5, language=self.agent.language_of("a.asp"))
        self.assertEqual(out, lines[3:6])
