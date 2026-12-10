"""Parser helpers for the ASP/INC/JS/XML-only code-analysis index.

This module deliberately extracts repository facts; it does not infer or guess
root causes.  Every emitted symbol, reference, route, or database edge carries
source location and kind information that the investigation agent can verify.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Tuple

from .language_registry import TEXT_EXTENSIONS, detect_language


def line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def split_assignment_names(declaration: str) -> Iterable[str]:
    for item in declaration.split(","):
        match = VB_SIMPLE_DECL_RE.search(item.strip())
        if match:
            yield match.group(1)


def extract_analysis_symbols(file: str, content: str, ext: str,
                             functions: Dict[str, Any]) -> Dict[str, Any]:
    """Extract symbols/references only for the four supported repository types."""
    if ext not in TEXT_EXTENSIONS:
        return {"symbols": {}, "references": {}, "entry_points": [], "database_edges": [],
                "api_edges": [], "control_flow": {}, "data_flow": {}, "semantic_chunks": []}

    symbols: Dict[str, Dict[str, Any]] = {}
    references: Dict[str, List[Dict[str, Any]]] = {}
    database_edges: List[Dict[str, Any]] = []
    api_edges: List[Dict[str, Any]] = []
    control_flow: Dict[str, Any] = {}
    data_flow: Dict[str, Any] = {}
    entry_points: List[Dict[str, Any]] = []

    def add_symbol(name: str, kind: str, start: int, end: int, lang: str,
                   scope: str = "file") -> str:
        sid = f"{file}::{scope}::{kind.lower()}::{name.lower()}"
        symbols.setdefault(sid, {
            "id": sid, "name": name, "kind": kind, "file": file,
            "lang": lang, "scope": scope, "start_line": start, "end_line": end,
        })
        return sid

    def add_reference(sid: str, name: str, line: int, kind: str,
                      snippet: str = "") -> None:
        references.setdefault(sid, []).append({
            "symbol": sid, "name": name, "file": file, "line": line,
            "kind": kind, "snippet": snippet.strip()[:300],
        })

    lang = detect_language(ext).name

    # VB declarations and assignments.
    if ext in (".asp", ".inc"):
        vb_view = content
        if ext == ".asp":
            vb_view = re.sub(r"<script\b[^>]*>(.*?)</script\s*>", lambda m: "" if "runat" not in m.group(0).lower() else m.group(0), content, flags=re.I | re.S)

        declaration_lines = set()
        for match in VB_DECL_RE.finditer(vb_view):
            names = split_assignment_names(match.group(1))
            declaration_lines.update([line_of(vb_view, match.start())])
            for name in names:
                ln = line_of(vb_view, match.start())
                sid = add_symbol(name, "variable", ln, ln, "vb")
                add_reference(sid, name, ln, "declaration", match.group(0))
        for match in VB_SET_RE.finditer(vb_view):
            name = match.group(1)
            ln = line_of(vb_view, match.start())
            sid = add_symbol(name, "object_variable", ln, ln, "vb")
            add_reference(sid, name, ln, "assignment", match.group(0))

        for match in re.finditer(r"(?im)^\s*([A-Za-z_$][A-Za-z0-9_$]*)\b\s*=", vb_view):
            name = match.group(1)
            ln = line_of(vb_view, match.start())
            sid = add_symbol(name, "variable", ln, ln, "vb")
            add_reference(sid, name, ln, "assignment", match.group(0))

        for match in CONFIG_RE.finditer(vb_view):
            name = match.group(1)
            ln = line_of(vb_view, match.start())
            sid = add_symbol(name, "configuration", ln, ln, "vb")
            add_reference(sid, name, ln, "configuration", match.group(0))

        # Option Explicit: declarations prove whether a later identifier is declared.
        if re.search(r"\bOption\s+Explicit\b", vb_view, re.I):
            declared = {s["name"].lower() for s in symbols.values() if s["kind"] in {"variable", "object_variable"}}
            for match in IDENT_RE.finditer(vb_view):
                name = match.group(0)
                if name.lower() not in declared:
                    ln = line_of(vb_view, match.start())
                    sid = add_symbol(name, "possible_undeclared", ln, ln, "vb")
                    add_reference(sid, name, ln, "possible_undeclared", vb_view.splitlines()[ln - 1] if ln <= len(vb_view.splitlines()) else "")

    # JavaScript declarations and handler/API references.
    if ext in (".asp", ".inc", ".js"):
        js_view = content
        if ext in (".asp", ".inc"):
            js_view = re.sub(r"<script\b[^>]*>(.*?)</script\s*>", r"\1", content, flags=re.I | re.S)
        for match in JS_DECL_RE.finditer(js_view):
            name = match.group(1)
            ln = line_of(js_view, match.start())
            sid = add_symbol(name, "variable", ln, ln, "js")
            add_reference(sid, name, ln, "declaration", match.group(0))
        for match in re.finditer(r"(?:addEventListener|on[a-zA-Z]+)\s*\(\s*[\"']([^\"']+)[\"']", js_view, re.I):
            name = match.group(1)
            ln = line_of(js_view, match.start())
            sid = add_symbol(name, "handler", ln, ln, "js")
            entry_points.append({"file": file, "line": ln, "kind": "javascript_handler", "name": name})
            add_reference(sid, name, ln, "handler", match.group(0))
        for match in re.finditer(r"\b(fetch\s*\(|axios\.[a-z]+\s*\(|XMLHttpRequest)", js_view, re.I):
            ln = line_of(js_view, match.start())
            api_edges.append({"file": file, "line": ln, "kind": "javascript_api", "expression": match.group(0).strip()[:200]})

    # XML references/routes/configuration.
    if ext == ".xml":
        for match in XML_ATTR_RE.finditer(content):
            name = match.group(1)
            ln = line_of(content, match.start())
            sid = add_symbol(name, "xml_reference", ln, ln, "xml")
            api_edges.append({"file": file, "line": ln, "kind": "xml_reference", "name": name})
            add_reference(sid, name, ln, "xml_reference", match.group(0))

    # Database and SQL procedure references are source facts, not inferred fixes.
    for match in re.finditer(r"(?is)(.{0,120}(?:select|insert|update|delete|from|join|exec(?:ute)?|call|adodb\.).{0,180})", content):
        ln = line_of(content, match.start())
        if SQL_RE.search(match.group(1)):
            database_edges.append({"file": file, "line": ln, "kind": "sql_or_com_database", "expression": match.group(1).strip()[:300]})

    # ASP page top-level code and VB/JS function entry points.
    if ext in (".asp", ".inc"):
        for fid, meta in functions.items():
            if meta["file"] == file:
                entry_points.append({"file": file, "line": meta["start_line"], "kind": meta["lang"],
                                     "name": meta["name"], "function": fid})
        if re.search(r"<%.*?%>", content, re.I | re.S) and ext == ".asp":
            entry_points.append({"file": file, "line": 1, "kind": "asp_page", "name": file.rsplit("/", 1)[-1]})

    # Basic CFG/data-flow facts for each known function.
    for fid, meta in functions.items():
        if meta["file"] != file:
            continue
        body = meta.get("body", "")
        nodes: List[Dict[str, Any]] = []
        writes: List[Dict[str, Any]] = []
        reads: List[Dict[str, Any]] = []
        for ln, line in enumerate(body.splitlines(), start=meta["start_line"]):
            stripped = line.strip()
            if re.search(r"^\s*(?:If\b|ElseIf\b|Select\s+Case\b|For\b|Do\b|While\b)", line, re.I):
                nodes.append({"line": ln, "kind": "branch_or_loop", "text": stripped[:300]})
            for match in ASSIGN_RE.finditer(line):
                writes.append({"line": ln, "name": match.group(1), "text": stripped[:300]})
            for match in IDENT_RE.finditer(stripped):
                reads.append({"line": ln, "name": match.group(0), "text": stripped[:300]})
        control_flow[fid] = nodes
        data_flow[fid] = {"writes": writes, "reads": reads}

    semantic_chunks: List[Dict[str, Any]] = []
    for fid, meta in functions.items():
        if meta["file"] == file:
            semantic_chunks.append({
                "id": fid, "kind": "function", "file": file,
                "name": meta["name"], "start_line": meta["start_line"],
                "end_line": meta["end_line"], "text": meta.get("body", "")[:4000],
            })
    semantic_chunks.append({
        "id": file, "kind": "file", "file": file, "name": file,
        "start_line": 1, "end_line": len(content.splitlines()), "text": content[:8000],
    })

    # Generic language-neutral facts for registered languages beyond the legacy adapters.
    if lang not in {"vb", "javascript", "xml"}:
        class_patterns = (
            r"(?m)^\s*(?:public\s+|private\s+|protected\s+|internal\s+|abstract\s+|final\s+|sealed\s+)*"
            r"(?:class|struct|interface|enum|trait|record)\s+([A-Za-z_]\w*)",
            r"(?m)^\s*class\s+([A-Za-z_]\w*)",
        )
        for pattern in class_patterns:
            for match in re.finditer(pattern, content):
                name = match.group(1)
                ln = line_of(content, match.start())
                sid = add_symbol(name, "class", ln, ln, lang)
                add_reference(sid, name, ln, "declaration", match.group(0))

        generic_import_patterns = (
            r"(?m)^\s*(?:import|from)\s+([^;\n]+)",
            r"(?m)^\s*using\s+([^;\n]+);",
            r"(?m)^\s*#include\s*[<\"]([^>\"]+)[>\"]",
            r"(?m)^\s*(?:require|require_relative)\s*[\(]?[\"']([^\"']+)",
        )
        for pattern in generic_import_patterns:
            for match in re.finditer(pattern, content):
                name = match.group(1).strip()
                ln = line_of(content, match.start())
                sid = add_symbol(name, "import", ln, ln, lang)
                add_reference(sid, name, ln, "import", match.group(0))

        assignment_pattern = re.compile(r"(?m)^\s*(?:const\s+|let\s+|var\s+|val\s+|(?:public|private|protected|internal|static|final|var|def|const|let)\s+)*([A-Za-z_]\w*)\s*(?:=|:=)")
        for match in assignment_pattern.finditer(content):
            name = match.group(1)
            ln = line_of(content, match.start())
            sid = add_symbol(name, "variable", ln, ln, lang)
            add_reference(sid, name, ln, "assignment", match.group(0))

    return {"symbols": symbols, "references": references, "entry_points": entry_points,
            "database_edges": database_edges, "api_edges": api_edges,
            "control_flow": control_flow, "data_flow": data_flow,
            "semantic_chunks": semantic_chunks}

VB_DECL_RE = re.compile(r"^[ \t]*(?:Option\s+Explicit|(?:Public|Private)\s+)?(?:Dim|Redim|Const|Public|Private)\s+(.+?)\s*$", re.I | re.M)
VB_SIMPLE_DECL_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_$]*)\s*(?:\([^;]*?\))?")
JS_DECL_RE = re.compile(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)", re.I)
JS_ROUTE_RE = re.compile(r"(?:fetch\s*\(|XMLHttpRequest|axios\.[a-z]+|addEventListener\s*\(['\"]([^'\"]+))")
XML_ATTR_RE = re.compile(r"\b(?:src|href|file|path|action|url|endpoint)\s*=\s*[\"']([^\"']+)[\"']", re.I)
IDENT_RE = re.compile(r"\b[A-Za-z_$][A-Za-z0-9_$]*\b")
ASSIGN_RE = re.compile(r"\b([A-Za-z_$][A-Za-z0-9_$]*)\b\s*(?:=|:=)")
VB_SET_RE = re.compile(r"^\s*Set\s+([A-Za-z_$][A-Za-z0-9_$]*)", re.I | re.M)
SQL_RE = re.compile(r"(?is)(?:\b(?:select|insert|update|delete|from|join|execute|exec|call)\b|adodb\.(?:recordset|command|connection))")
CONFIG_RE = re.compile(r"(?:Application|Session|Request)\s*\(\s*[\"']([^\"']+)[\"']\s*\)", re.I)
