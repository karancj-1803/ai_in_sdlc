"""Phase 2: Python/SQL indexing and the live repository tools."""
import pytest

from app.agents.code_analysis_agent.indexer import RepositoryIndexer
from app.agents.code_analysis_agent.repo_index import RepoIndex
from app.agents.code_analysis_agent.repo_tools import (
    MAX_GREP_HITS, MAX_READ_LINES, RepoTools)


def write(root, files):
    for rel, body in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(body, bytes):
            path.write_bytes(body)
        else:
            path.write_text(body, encoding="utf-8")


def build(tmp_path, files):
    root = tmp_path / "repo"
    root.mkdir()
    write(root, files)
    RepositoryIndexer(root).save(tmp_path / "idx")
    return RepoIndex.load(tmp_path / "idx", root)


# ---- Python and SQL ---------------------------------------------------------
def test_python_functions_are_indexed_with_real_bounds(tmp_path):
    index = build(tmp_path, {"svc.py": (
        "import os\n\n"
        "@decorator\n"
        "def total(items):\n"
        "    return sum(items)\n\n"
        "class Cart:\n"
        "    async def add(self, item):\n"
        "        return item\n\n"
        "LIMIT = 5\n")})
    assert index.file_index["svc.py"]["language"] == "python"
    total = index.function_index["svc.py::total"]
    assert (total["start_line"], total["end_line"]) == (3, 5)
    assert index.function_index["svc.py::add"]["end_line"] == 9


def test_unparsable_python_is_still_listed(tmp_path):
    index = build(tmp_path, {"old.py": "def f():\n    print 'x'\n"})
    assert "old.py" in index.file_index


def test_sql_objects_are_indexed(tmp_path):
    index = build(tmp_path, {"db/schema.sql": (
        "CREATE TABLE t (id int);\n"
        "CREATE OR REPLACE PROCEDURE dbo.GetOrders\n"
        "AS BEGIN\n  SELECT * FROM t;\nEND;\n"
        "create function [dbo].[Total]() returns int\n"
        "as begin return 1 end\n")})
    assert index.file_index["db/schema.sql"]["language"] == "sql"
    proc = index.function_index["db/schema.sql::GetOrders"]
    assert (proc["start_line"], proc["end_line"]) == (2, 5)
    assert "db/schema.sql::Total" in index.function_index


def test_utf16_sql_script_is_readable(tmp_path):
    write(tmp_path, {"a.sql": "SELECT 1\nFROM orders\n".encode("utf-16")})
    assert "FROM orders" in RepoTools(tmp_path).read_file("a.sql")


# ---- JSP, .NET, PL/SQL ------------------------------------------------------
def test_jsp_methods_are_indexed_and_scriptlets_are_not(tmp_path):
    index = build(tmp_path, {"web/orders.jsp": (
        "<%@ page language=\"java\" %>\n"
        "<%!\n"
        "  private int total(int a, int b) {\n"
        "    return a + b;\n"
        "  }\n"
        "%>\n"
        "<% if (x > 1) { %>\n"
        "  hi\n"
        "<% } %>\n")})
    assert index.file_index["web/orders.jsp"]["language"] == "jsp"
    assert list(index.function_index) == ["web/orders.jsp::total"]


def test_aspnet_page_and_vbnet_code_are_indexed(tmp_path):
    index = build(tmp_path, {
        "Orders.aspx": ("<%@ Page Language=\"C#\" %>\n<script runat=\"server\">\n"
                        "  protected void Save_Click(object s, EventArgs e) {\n    Total();\n  }\n"
                        "</script>\n"),
        "Orders.vb": ("Public Class Orders\n"
                      "  Protected Shared Async Function Total(id As Integer) As Integer\n"
                      "    Return id\n"
                      "  End Function\n"
                      "  Private Sub Save()\n"
                      "  End Sub\n"
                      "End Class\n"),
        "Site.master": "<%@ Master %>\n<html></html>\n",
    })
    assert index.file_index["Orders.aspx"]["language"] == "aspnet"
    assert "Orders.aspx::Save_Click" in index.function_index
    total = index.function_index["Orders.vb::Total"]
    assert (total["start_line"], total["end_line"]) == (2, 4)
    assert "Orders.vb::Save" in index.function_index
    assert "Site.master" in index.file_index


def test_plsql_package_procedures_are_indexed(tmp_path):
    index = build(tmp_path, {
        "pkg/orders.pkb": (
            "CREATE OR REPLACE PACKAGE BODY orders_pkg AS\n"
            "  PROCEDURE add_order(p_id NUMBER) IS\n"
            "  BEGIN\n    NULL;\n  END add_order;\n"
            "  FUNCTION total(p_id NUMBER) RETURN NUMBER IS\n"
            "  BEGIN\n    RETURN 1;\n  END total;\n"
            "END orders_pkg;\n"),
        "trg/audit.trg": "CREATE OR REPLACE TRIGGER audit_trg\nBEFORE INSERT ON t\nBEGIN\n  NULL;\nEND;\n",
    })
    assert index.file_index["pkg/orders.pkb"]["language"] == "plsql"
    assert index.function_index["pkg/orders.pkb::add_order"]["start_line"] == 2
    assert "pkg/orders.pkb::total" in index.function_index
    assert "trg/audit.trg::audit_trg" in index.function_index


def test_control_keywords_are_not_java_methods(tmp_path):
    index = build(tmp_path, {"A.java": (
        "class A {\n  void run(int x) {\n    if (x > 1) {\n      x++;\n    }\n"
        "    for (int i = 0; i < 2; i++) {\n    }\n    synchronized (this) {\n    }\n  }\n}\n")})
    assert list(index.function_index) == ["A.java::run"]


# ---- D7, D9 -----------------------------------------------------------------
def test_control_keywords_are_not_functions(tmp_path):
    index = build(tmp_path, {"a.js": (
        "function run(x) {\n  if (x) {\n    return 1\n  }\n"
        "  for (;;) {\n    break\n  }\n  while (x) {\n    x = 0\n  }\n"
        "  switch (x) {\n  }\n  try {\n  } catch (e) {\n  }\n}\n")})
    assert list(index.function_index) == ["a.js::run"]


def test_search_returns_only_files_and_functions(tmp_path):
    index = build(tmp_path, {"a.js": "const orderTotal = 1\nfunction orderSum() { return orderTotal }\n"})
    assert {hit["kind"] for hit in index.search("order total")} <= {"function", "file"}


# ---- live tools -------------------------------------------------------------
@pytest.fixture
def root(tmp_path):
    base = tmp_path / "repo"
    base.mkdir()
    write(base, {
        "src/app.go": "package main\n\nfunc main() {\n\tprintln(\"NEEDLE\")\n}\n",
        "src/long.txt": "".join(f"NEEDLE {n}\n" for n in range(500)),
        ".env": "NEEDLE_PASSWORD=1\n",
        "config/.env.local": "NEEDLE=1\n",
        "certs/server.pem": "NEEDLE\n",
        "app_secrets.json": "NEEDLE\n",
        ".gitignore": "ignored.log\n/rootonly.txt\ngenerated/\n*.tmp\n!keep.tmp\n",
        "ignored.log": "NEEDLE\n",
        "rootonly.txt": "NEEDLE\n",
        "src/rootonly.txt": "visible\n",
        "generated/out.js": "NEEDLE\n",
        "x.tmp": "NEEDLE\n",
        "keep.tmp": "kept\n",
        "pkg/.gitignore": "local.txt\n",
        "pkg/local.txt": "NEEDLE\n",
        "node_modules/lib/index.js": "NEEDLE\n",
        "web/app.min.js": "var NEEDLE=1\n",
        "web/bundle.js": "var NEEDLE=1;" * 2000,
        "img/logo.png": b"\x89PNG\x00NEEDLE",
    })
    return base


def test_path_outside_root_is_refused(root):
    (root.parent / "outside.txt").write_text("OUTSIDE", encoding="utf-8")
    tools = RepoTools(root)
    for path in ("../outside.txt", str(root.parent / "outside.txt")):
        out = tools.read_file(path)
        assert out.startswith("ERROR") and "OUTSIDE" not in out
    assert tools.list_dir("..").startswith("ERROR")
    assert "outside" not in tools.glob("../*")
    assert not tools.read_ranges


def test_env_file_is_refused(root):
    tools = RepoTools(root)
    for path in (".env", "config/.env.local", "certs/server.pem", "app_secrets.json", ".ENV"):
        assert tools.read_file(path).startswith("ERROR"), path
    listed = tools.glob("**/*") + tools.list_dir(".") + tools.grep("NEEDLE")
    for name in (".env", "server.pem", "secrets"):
        assert name not in listed


def test_gitignored_files_are_hidden(root):
    tools = RepoTools(root)
    files = tools.glob("**/*").splitlines()
    for hidden in ("ignored.log", "rootonly.txt", "generated/out.js", "x.tmp",
                   "pkg/local.txt", "node_modules/lib/index.js"):
        assert hidden not in files
        assert tools.read_file(hidden).startswith("ERROR"), hidden
    assert "src/rootonly.txt" in files and "keep.tmp" in files


def test_minified_file_is_skipped(root):
    tools = RepoTools(root)
    out = tools.grep("NEEDLE")
    assert "app.min.js" not in out and "bundle.js" not in out and "logo.png" not in out
    assert tools.read_file("web/bundle.js").startswith("ERROR")
    assert tools.read_file("img/logo.png").startswith("ERROR")


def test_any_language_is_searchable_with_context(root):
    out = RepoTools(root).grep("needle", glob="*.go", context=1)
    assert "src/app.go:4:" in out and "src/app.go-3-" in out


def test_grep_caps_output_and_says_so(root):
    out = RepoTools(root).grep("NEEDLE", glob="src/long.txt", context=0)
    assert len([l for l in out.splitlines() if l.startswith("src/long.txt:")]) == MAX_GREP_HITS
    assert "more matches" in out


def test_read_ranges_record_only_what_was_shown(root):
    tools = RepoTools(root)
    tools.read_file("src/long.txt", 1, 9999)
    assert tools.read_ranges == {"src/long.txt": [(1, MAX_READ_LINES)]}
    assert tools.covers_direct_read("src/long.txt", 1, MAX_READ_LINES)
    assert not tools.covers_direct_read("src/long.txt", 1, MAX_READ_LINES + 1)


def test_grep_does_not_count_as_reading(root):
    tools = RepoTools(root)
    tools.grep("NEEDLE")
    assert not tools.read_ranges


def test_file_name_resolves_when_unique(root):
    tools = RepoTools(root)
    assert tools.resolve("APP.GO") == "src/app.go"
    assert tools.resolve("nothing.go") is None


def test_dispatch_reports_bad_calls(root):
    tools = RepoTools(root)
    assert tools.run("delete_all", {}).startswith("ERROR")
    assert tools.run("read_file", {"nope": 1}).startswith("ERROR")
    assert tools.run("grep", {"pattern": "("}).startswith("src/app.go")
