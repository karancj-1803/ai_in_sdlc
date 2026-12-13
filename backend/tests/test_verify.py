"""Phase 3, Task 5: fixes are checked against the real files before anyone relies on them."""
import shutil

import pytest

from app.agents.code_analysis_agent.repo_tools import RepoTools
from app.agents.code_analysis_agent.verify import check_fixes, verify_fix

PY = "def total(items):\n    return sum(items)\n\n\ndef other():\n    return 1\n"


@pytest.fixture
def root(tmp_path):
    (tmp_path / "a.py").write_text(PY, encoding="utf-8")
    (tmp_path / "b.py").write_text("x = 1\ny = 1\nx = 1\n", encoding="utf-8")
    (tmp_path / "c.js").write_text("function f(a) {\n  return a + 1;\n}\n", encoding="utf-8")
    (tmp_path / "d.json").write_text('{"a": 1}\n', encoding="utf-8")
    (tmp_path / "e.txt").write_text("hello\n", encoding="utf-8")
    return tmp_path


def fix(file="a.py", start=1, end=2, old="    return sum(items)", new="    return sum(items) or 0", why="w"):
    return {"file": file, "start_line": start, "end_line": end, "old_code": old, "new_code": new, "why": why}


def test_a_good_fix_is_valid(root):
    assert verify_fix(root, fix()) == []


def test_unmatched_old_code_rejected(root):
    problems = verify_fix(root, fix(old="    return max(items)"))
    assert problems and "not found" in problems[0]


def test_old_code_outside_the_cited_range_rejected(root):
    assert verify_fix(root, fix(start=5, end=6, old="    return sum(items)"))


def test_a_range_that_ends_too_early_still_finds_the_block(root):
    """Models often cite a block one or two lines short; the text itself settles where it ends."""
    block = "def total(items):\n    return sum(items)"
    valid, problems = check_fixes(RepoTools(root), [fix(start=1, end=1, old=block, new=block + " or 0")],
                                  require_read=False)
    assert not problems and (valid[0]["start_line"], valid[0]["end_line"]) == (1, 2)


def test_a_block_starting_after_the_cited_range_is_still_rejected(root):
    block = "def other():\n    return 1"
    assert verify_fix(root, fix(start=1, end=2, old=block, new="def other():\n    return 2"))


def test_old_code_matching_twice_is_rejected(root):
    problems = verify_fix(root, fix("b.py", 1, 3, "x = 1", "x = 2"))
    assert problems and "more than once" in problems[0]


def test_line_numbers_are_recomputed_from_the_match(root):
    valid, problems = check_fixes(RepoTools(root), [fix("b.py", 1, 3, "y = 1", "y = 2")], require_read=False)
    assert not problems and (valid[0]["start_line"], valid[0]["end_line"]) == (2, 2)


def test_change_that_changes_nothing_is_rejected(root):
    for new in ("    return sum(items)", "    return sum(items)   "):
        problems = verify_fix(root, fix(new=new))
        assert problems and "changes nothing" in problems[0]


def test_syntax_error_rejected(root):
    problems = verify_fix(root, fix(new="    return sum(items"))
    assert problems and "syntax" in problems[0]


def test_json_syntax_is_checked(root):
    assert verify_fix(root, fix("d.json", 1, 1, '{"a": 1}', '{"a": 2}')) == []
    assert verify_fix(root, fix("d.json", 1, 1, '{"a": 1}', '{"a": }'))


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_javascript_syntax_is_checked_with_node(root):
    assert verify_fix(root, fix("c.js", 2, 2, "  return a + 1;", "  return a + 2;")) == []
    assert verify_fix(root, fix("c.js", 2, 2, "  return a + 1;", "  return a + ;"))


def test_unknown_language_is_reported_as_not_checked(root):
    valid, problems = check_fixes(RepoTools(root), [fix("e.txt", 1, 1, "hello", "bye")], require_read=False)
    assert not problems and valid[0]["syntax"] == "not checked"


def test_missing_and_secret_files_rejected(root):
    (root / ".env").write_text("A=1\n", encoding="utf-8")
    assert verify_fix(root, fix("nope.py"))
    assert verify_fix(root, fix(".env", 1, 1, "A=1", "A=2"))
    assert verify_fix(root, fix("../x.py"))


def test_fix_must_cover_lines_the_agent_read(root):
    tools = RepoTools(root)
    valid, problems = check_fixes(tools, [fix()])
    assert not valid and "not read" in problems[0]
    tools.read_file("a.py", 1, 2)
    valid, problems = check_fixes(tools, [fix()])
    assert valid and not problems


def test_call_to_a_function_that_exists_nowhere_is_a_warning(root):
    valid, problems = check_fixes(
        RepoTools(root), [fix(new="    return HashPassword(sum(items))")], require_read=False)
    assert not problems
    assert any("HashPassword" in w for w in valid[0]["warnings"])
    valid, _ = check_fixes(RepoTools(root), [fix(new="    return other()")], require_read=False)
    assert valid[0]["warnings"] == []


def test_two_file_fix_reports_both(root):
    valid, problems = check_fixes(
        RepoTools(root),
        [fix(), fix("b.py", 2, 2, "y = 1", "y = 2")], require_read=False)
    assert not problems and [f["file"] for f in valid] == ["a.py", "b.py"]


def test_one_bad_fix_does_not_hide_a_good_one(root):
    valid, problems = check_fixes(RepoTools(root), [fix(), fix(old="nothing")], require_read=False)
    assert len(valid) == 1 and len(problems) == 1
