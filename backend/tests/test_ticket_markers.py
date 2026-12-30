"""Ticket comments are a convenience: they must never change what a patched file means.

Each case applies the marked patch to a real file. A marker is expected only where a comment
is certainly a comment; everywhere else the file is patched without one.
"""
from pathlib import Path

import pytest

from app.agents.code_development.agent import CodingAgent, PatchChange, PatchProposal

TICKET = "DUM-9"


def apply(tmp_path: Path, name: str, source: str, old: str, new: str) -> str:
    agent = CodingAgent()
    target = tmp_path / name
    target.write_bytes(source.encode("utf-8"))
    proposal = PatchProposal(summary="s", risk="r",
                             changes=[PatchChange(operation="replace", old_code=old, new_code=new)])
    marked = agent._annotate_ticket_marker(target, proposal, TICKET)
    return agent.apply_changes_for_preview(target, marked)


COMMENTED = [
    ("a.js", "const a = 1\n", "const a = 1", "const a = 2", "const a = 2 // DUM-9 fix\n"),
    ("a.py", "x = 1\n", "x = 1", "x = 2", "x = 2  # DUM-9 fix\n"),
    ("q.sql", "SELECT 1\nWHERE a = 1;\n", "WHERE a = 1;", "WHERE a = 2;", "SELECT 1\nWHERE a = 2; -- DUM-9 fix\n"),
    ("p.pkb", "BEGIN\n  x := 1;\nEND;\n", "  x := 1;", "  x := 2;", "BEGIN\n  x := 2; -- DUM-9 fix\nEND;\n"),
    ("c.yml", "server:\n  port: 80\n", "  port: 80", "  port: 8080", "server:\n  port: 8080  # DUM-9 fix\n"),
    ("r.sh", "echo a\n", "echo a", "echo b", "echo b  # DUM-9 fix\n"),
    ("s.css", "a {\n  color: red;\n}\n", "  color: red;", "  color: blue;",
     "a {\n  color: blue; /* DUM-9 fix */\n}\n"),
    ("h.html", "<div>\n  <p>old</p>\n</div>\n", "  <p>old</p>", "  <p>new</p>",
     "<div>\n  <p>new</p> <!-- DUM-9 fix -->\n</div>\n"),
    ("p.asp", "<%\nDim a\na = 1\n%>\n<p></p>\n", "a = 1", "a = 2", "<%\nDim a\na = 2 ' DUM-9 fix\n%>\n<p></p>\n"),
    ("m.vbs", "a = 1\n", "a = 1", "a = 2", "a = 2 ' DUM-9 fix\n"),
    ("i.php", "<?php\n$a = 1;\n", "$a = 1;", "$a = 2;", "<?php\n$a = 2; // DUM-9 fix\n"),
    ("V.jsx", "function f() {\n  go(1)\n  return <p>x</p>\n}\n", "  go(1)", "  go(2)",
     "function f() {\n  go(2) // DUM-9 fix\n  return <p>x</p>\n}\n"),
]


@pytest.mark.parametrize("name,source,old,new,expected", COMMENTED, ids=[c[0] for c in COMMENTED])
def test_marker_uses_the_comment_syntax_of_the_file(tmp_path, name, source, old, new, expected):
    assert apply(tmp_path, name, source, old, new) == expected


JSX_VIEW = "function V() {\n  return (\n    <ul>\n      <li>old</li>\n    </ul>\n  )\n}\n"
JSX_ATTR = "function V() {\n  return (\n    <input value={a}\n      type=\"text\"\n    />\n  )\n}\n"

UNMARKED = [
    ("package.json", '{\n  "v": 1\n}\n', '  "v": 1', '  "v": 2'),
    ("notes.unknown", "a = 1\n", "a = 1", "a = 2"),
    ("V.jsx", JSX_VIEW, "      <li>old</li>", "      <li>new</li>"),
    ("A.jsx", JSX_ATTR, '      type="text"', '      type="date"'),
    ("V.js", JSX_VIEW, "      <li>old</li>", "      <li>new</li>"),
    ("p.asp", "<table>\n  <td>old</td>\n</table>\n<% x = 1 %>\n", "  <td>old</td>", "  <td>new</td>"),
    ("v.php", "<html>\n  <td>old</td>\n</html>\n", "  <td>old</td>", "  <td>new</td>"),
    ("v.jsp", "<html>\n  <td>old</td>\n</html>\n", "  <td>old</td>", "  <td>new</td>"),
    ("v.vue", "<template>\n  <p>old</p>\n</template>\n", "  <p>old</p>", "  <p>new</p>"),
    ("t.js", "const s = `\n  old\n`\n", "  old", "  new"),
    ("t.py", 's = """\nold\n"""\n', "old", "new"),
    ("h.html", "<script>\n  var a = 1\n</script>\n", "  var a = 1", "  var a = 2"),
    ("a.html", '<input type="text"\n  value="a"\n>\n', '  value="a"', '  value="b"'),
    ("b.yml", "run: |\n  echo old\n", "  echo old", "  echo new"),
    ("m.js", "const total = price + tax\n", "price", "cost"),           # only part of a line
    ("c.py", "total = 1 + \\\n    2\n", "total = 1 + \\", "total = 3 + \\"),  # the line continues
]


@pytest.mark.parametrize("name,source,old,new", UNMARKED, ids=[f"{c[0]}-{i}" for i, c in enumerate(UNMARKED)])
def test_no_marker_where_a_comment_is_not_safe(tmp_path, name, source, old, new):
    assert apply(tmp_path, name, source, old, new) == source.replace(old, new, 1)


def test_multi_line_fix_is_wrapped_at_the_indentation_of_the_block(tmp_path):
    out = apply(tmp_path, "q.sql", "BEGIN\n  a;\n  b;\nEND;\n", "  a;\n  b;", "  c;\n  d;")
    assert out == "BEGIN\n  -- DUM-9 starts\n  c;\n  d;\n  -- DUM-9 ends\nEND;\n"


@pytest.mark.parametrize("written", ["const a = 2 // DUM-9 fix", "const a = 2 // DUM-9"])
def test_a_marker_the_model_already_wrote_is_not_repeated(tmp_path, written):
    assert apply(tmp_path, "a.js", "const a = 1\n", "const a = 1", written) == written + "\n"


def test_the_model_is_not_asked_to_write_markers():
    prompt = CodingAgent().build_patch_prompt(
        ticket_id=TICKET, file_path="a.js", analysis_report={}, likely_file={}, snippet="",
        code_fix_suggestion="", context_lines=[], function_block=[])
    assert "Do not add ticket comments" in prompt
