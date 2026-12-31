"""Repository indexer for Classic ASP / VBScript / JavaScript / XML repositories.

Fixes versus the original repo_builder.py
-----------------------------------------
* Functions are keyed by "<file>::<name>", so two files defining the same
  function name no longer overwrite each other.
* Client-side <script> blocks inside .asp/.inc files are indexed as JavaScript
  (balanced braces); they are no longer mistaken for VBScript functions whose
  body ran to end-of-file.
* The call graph detects every reference to a known function (Call X(..),
  X(..), and paren-less Sub calls such as ``ValidateOrder id``) after stripping
  comments and strings, and resolves duplicates by same file / include reach.
* Source is decoded the same way here and in RepoIndex so line numbers match.

Build artifacts:  python -m code_analysis_agent.indexer <repo_root> <out_folder>
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import posixpath
import re
import shutil
import sys
import tempfile
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from dotenv import load_dotenv

from .analysis_model import extract_analysis_symbols
from .language_registry import SKIP_DIRS, TEXT_EXTENSIONS, detect_language
from .treesitter_functions import find_functions
from app.core.env_config import env_int
from app.core.terminal_logging import log_agent_message

load_dotenv()

SUPPORTED_PATTERNS = ("*.asp", "*.inc", "*.js", "*.xml")
MAX_BODY_CHARS = env_int("CODE_ANALYSIS_INDEX_MAX_BODY_CHARS", 40000, 100)

INCLUDE_RE = re.compile(r'<!--\s*#include\s+(file|virtual)\s*=\s*(["\'])([^"\']+)\2', re.I)
VB_DEF_RE = re.compile(
    r"^[ \t]*(?:(?:Public|Private|Protected|Friend|Shared|Static|Async|Overrides|Overridable|Overloads"
    r"|MustOverride|NotOverridable|Default)[ \t]+)*(Function|Sub)[ \t]+(\w+)", re.I | re.M)
SCRIPT_BLOCK_RE = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.I | re.S)
JS_FUNC_RE = re.compile(r"\b(?:(?:export|declare|default)\s+)*(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(")
JS_ARROW_RE = re.compile(
    r"(?:async\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*"
    r"(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>"
)
SERVER_EXECUTE_RE = re.compile(r'Server\.Execute\s*\(\s*"([^"]+)"', re.I)
SERVER_TRANSFER_RE = re.compile(r'Server\.Transfer\s*\(\s*"([^"]+)"', re.I)
SCRIPT_SRC_RE = re.compile(r'<script[^>]*src\s*=\s*["\']([^"\']+)["\']', re.I)
XML_REF_RE = re.compile(r'(?:src|href|file|path)\s*=\s*["\']([^"\']+)["\']', re.I)
IDENT_RE = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")

_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*")
_IDENT_FULL_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_VB_STRING_RE = re.compile(r'"(?:[^"\r\n]|"")*"')
_VB_COMMENT_RE = re.compile(r"'[^\r\n]*")
_JS_STRING_RE = re.compile(r"\"(?:[^\"\\\r\n]|\\.)*\"|'(?:[^'\\\r\n]|\\.)*'")
_JS_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_JS_LINE_COMMENT_RE = re.compile(r"//[^\r\n]*")

SQL_OBJECT_RE = re.compile(
    r"(?im)^[ \t]*(?:CREATE(?:[ \t]+OR[ \t]+(?:REPLACE|ALTER))?|ALTER)[ \t]+"
    r"(?:PROC(?:EDURE)?|FUNCTION|TRIGGER|VIEW|PACKAGE(?:[ \t]+BODY)?)[ \t]+"
    r"(?:[\[\]\"`\w$]+\.)*[\[\"`]?([A-Za-z_][\w$]*)"
)
SQL_ANY_CREATE_RE = re.compile(r"(?im)^[ \t]*(?:CREATE|ALTER|DROP)\b")
_PY_NOISE_RE = re.compile(r"\"(?:[^\"\\\r\n]|\\.)*\"|'(?:[^'\\\r\n]|\\.)*'|#[^\r\n]*")
# `if (x) {` looks like a method to the pattern below
JS_KEYWORDS = {"if", "for", "while", "switch", "catch", "with", "function", "return", "else", "do"}
# statements that look like `name(...) {` in Java, C# and PHP too
CODE_KEYWORDS = JS_KEYWORDS | {"foreach", "using", "lock", "synchronized", "try", "finally", "new", "elseif", "unset"}
PLSQL_SUB_RE = re.compile(r"(?im)^[ \t]*(?:PROCEDURE|FUNCTION)[ \t]+([A-Za-z_][\w$]*)")
JAVA_CSHARP_STYLE_FUNC_RE = re.compile(
    r"(?m)^\s*(?:(?:public|private|protected|internal|static|final|abstract|async|synchronized|native|open|override|virtual|sealed|partial)\s+)*"
    r"(?:(?:[\w<>?,.\[\]]+)\s+)?([A-Za-z_]\w*)\s*\([^;]*\)\s*(?:throws\s+[\w,. ]+)?\s*(?:\{|$)"
)
PHP_FUNC_RE = re.compile(r"(?i)(?m)^\s*(?:<\?php\s*)?(?:final\s+|abstract\s+|public\s+|private\s+|protected\s+|static\s+)*function\s*&?([A-Za-z_]\w*)\s*\(")
# GO_FUNC_RE = re.compile(r"(?m)^\s*func\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)\s*\(")
# RUST_FUNC_RE = re.compile(r"(?m)^\s*(?:pub(?:\([^)]*\))?\s*)?(?:unsafe\s+)?(?:async\s+)?fn\s+([A-Za-z_]\w*)\s*[<(]")
# RUBY_FUNC_RE = re.compile(r"(?m)^\s*def\s+(?:self\.)?([A-Za-z_]\w*[!?]?)\b")
# KOTLIN_SWIFT_FUNC_RE = re.compile(r"(?m)^\s*(?:(?:public|private|protected|internal|open|override|static|suspend|func|fun)\s+)*(?:func|fun)?\s*([A-Za-z_]\w*)\s*(?:<[^>]*>)?\s*\(")
# R_SCALA_FUNC_RE = re.compile(r"(?m)^\s*(?:def|function)\s+([A-Za-z_.]\w*)\s*(?:\(|<|=)")
# DART_FUNC_RE = re.compile(r"(?m)^\s*(?:(?:static|final|void|[\w<>?,]+)\s+)+([A-Za-z_]\w*)\s*\([^)]*\)\s*(?:async)?\s*(?:\{|=>)")


# --------------------------------------------------------------------------
# helpers shared with repo_index.py
# --------------------------------------------------------------------------
def read_text_file(path: Path) -> str:
    """Decode bytes strictly (utf-8-sig, cp1252) before falling back to latin-1."""
    raw = Path(path).read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):  # e.g. SQL Server scripts
        return raw.decode("utf-16", errors="replace")
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def tokenize(text: str) -> List[str]:
    """Lower-case search tokens.

    'CalcTotal' -> calctotal, calc, total;  'order_total2' -> order_total2, order, total2.
    Whole identifiers are kept so an exact name outranks its sibling parts.
    """
    out: List[str] = []
    for ident in _IDENT_FULL_RE.findall(text or ""):
        if "_" in ident.strip("_"):
            out.append(ident.strip("_").lower())
        for word in _WORD_RE.findall(ident):
            parts = [p for p in _CAMEL_RE.split(word) if p]
            if len(parts) > 1:
                out.append(word.lower())
                out.extend(p.lower() for p in parts if len(p) > 1)
            elif len(word) > 1:
                out.append(word.lower())
    return out


def strip_code(text: str, lang: str) -> str:
    """Blank out strings and comments so identifiers inside them are ignored."""
    if lang == "py":
        return _PY_NOISE_RE.sub(" ", text)
    if lang == "js":
        text = _JS_STRING_RE.sub('""', text)
        text = _JS_BLOCK_COMMENT_RE.sub(" ", text)
        return _JS_LINE_COMMENT_RE.sub(" ", text)
    text = _VB_STRING_RE.sub('""', text)
    return _VB_COMMENT_RE.sub(" ", text)


def _blank(text: str) -> str:
    return re.sub(r"[^\n]", " ", text)


def split_regions(content: str) -> Tuple[str, str]:
    """Return (vb_view, js_view): same length/line numbers, other language blanked."""
    spans = []
    for match in SCRIPT_BLOCK_RE.finditer(content):
        attrs = match.group(1).lower()
        server_side = "runat" in attrs and "server" in attrs
        if not server_side and "vbscript" not in attrs:
            spans.append((match.start(2), match.end(2)))
    vb_parts: List[str] = []
    js_parts: List[str] = []
    pos = 0
    for start, end in spans:
        vb_parts += [content[pos:start], _blank(content[start:end])]
        js_parts += [_blank(content[pos:start]), content[start:end]]
        pos = end
    vb_parts.append(content[pos:])
    js_parts.append(_blank(content[pos:]))
    return "".join(vb_parts), "".join(js_parts)


def _line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _find_balanced_brace(content: str, opening: int) -> int:
    depth, quote, i, n = 0, None, opening, len(content)
    line_comment = block_comment = False
    while i < n:
        ch = content[i]
        nxt = content[i + 1] if i + 1 < n else ""
        if line_comment:
            line_comment = ch != "\n"
        elif block_comment:
            if ch == "*" and nxt == "/":
                block_comment = False
                i += 1
        elif quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = None
        elif ch in "\"'`":
            quote = ch
        elif ch == "/" and nxt == "/":
            line_comment = True
            i += 1
        elif ch == "/" and nxt == "*":
            block_comment = True
            i += 1
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


# --------------------------------------------------------------------------
# indexer
# --------------------------------------------------------------------------
class RepositoryIndexer:
    def __init__(self, repo_root):
        self.repo_root = Path(repo_root).resolve()
        self._reset()

    def _reset(self) -> None:
        self.function_index: Dict[str, Dict[str, Any]] = {}
        self.file_index: Dict[str, Dict[str, Any]] = {}
        self.symbol_index: Dict[str, List[str]] = {}
        self.dependency_index: Dict[str, set] = {}
        self.reverse_dependency_index: Dict[str, set] = {}
        self.search_tokens: Dict[str, List[str]] = {}
        self.manifest: Dict[str, Dict[str, str]] = {}
        self.diagnostics: List[Dict[str, Any]] = []
        self.function_call_graph: Dict[str, List[str]] = {}
        self.function_callers: Dict[str, List[str]] = {}
        self.analysis_symbols: Dict[str, Dict[str, Any]] = {}
        self.reference_index: Dict[str, List[Dict[str, Any]]] = {}
        self.entry_point_index: Dict[str, List[Dict[str, Any]]] = {}
        self.database_index: Dict[str, List[Dict[str, Any]]] = {}
        self.api_index: Dict[str, List[Dict[str, Any]]] = {}
        self.control_flow_index: Dict[str, Any] = {}
        self.data_flow_index: Dict[str, Any] = {}
        self.semantic_chunks: List[Dict[str, Any]] = []
        self.qualified_symbols: Dict[str, Dict[str, Any]] = {}
        self.import_index: Dict[str, List[str]] = {}
        self.framework_index: Dict[str, Dict[str, Any]] = {}
        self.unresolved_calls: Dict[str, List[Dict[str, Any]]] = {}
        self._all_files: set = set()
        self._by_lower: Dict[str, str] = {}
        self._by_basename: Dict[str, List[str]] = defaultdict(list)

    # ---- path resolution ------------------------------------------------
    def _resolve(self, source_file: str, reference: str, kind: Optional[str] = None) -> str:
        ref = str(reference).replace("\\", "/").strip()
        if (kind or "").lower() == "virtual" or ref.startswith("/"):
            candidate = posixpath.normpath(ref.lstrip("/"))
        else:
            candidate = posixpath.normpath(posixpath.join(posixpath.dirname(source_file), ref))
        lower = candidate.lower()
        if lower in self._by_lower:
            return self._by_lower[lower]
        matches = self._by_basename.get(posixpath.basename(lower), [])
        return matches[0] if len(matches) == 1 else candidate

    def _edge(self, source: str, target: str) -> None:
        if target in self._all_files and target != source:
            self.dependency_index.setdefault(source, set()).add(target)
            self.reverse_dependency_index.setdefault(target, set()).add(source)

    # ---- function registration -----------------------------------------
    def _register(self, file: str, name: str, kind: str, lang: str, start: int, end: int,
                  body: str, file_data: Dict[str, Any]) -> None:
        fid = f"{file}::{name}"
        n = 2
        while fid in self.function_index:
            fid = f"{file}::{name}#{n}"
            n += 1
        namespace = posixpath.dirname(file).replace("/", ".") if posixpath.dirname(file) != "." else ""
        qualified_name = "::".join(part for part in (namespace, name) if part)
        self.function_index[fid] = {
            "id": fid, "name": name, "file": file, "type": kind, "lang": lang,
            "namespace": namespace, "qualified_name": qualified_name,
            "start_line": start, "end_line": end, "body": body[:MAX_BODY_CHARS],
        }
        self.qualified_symbols[qualified_name.lower()] = {
            "id": fid, "name": name, "file": file, "qualified_name": qualified_name,
            "namespace": namespace, "kind": kind,
        }
        file_data["functions"].append(fid)
        self.symbol_index.setdefault(name.lower(), []).append(fid)

    def _vb_functions(self, file: str, view: str, fd: Dict[str, Any]) -> None:
        defs = list(VB_DEF_RE.finditer(view))
        for i, match in enumerate(defs):
            kind = match.group(1).upper()
            next_def = defs[i + 1].start() if i + 1 < len(defs) else len(view)
            end_re = re.compile(r"^[ \t]*End[ \t]+" + kind + r"\b[^\r\n]*", re.I | re.M)
            end_match = end_re.search(view, match.end())
            if end_match and end_match.start() < next_def:
                end_pos = end_match.end()
            else:
                end_pos = len(view[:next_def].rstrip())
                self.diagnostics.append({"type": "MISSING_END", "file": file, "function": match.group(2)})
            start_line = _line_of(view, match.start())
            end_line = _line_of(view, max(match.start(), end_pos - 1))
            self._register(file, match.group(2), kind, "vb", start_line, end_line,
                           view[match.start():end_pos], fd)

    def _js_functions(self, file: str, view: str, fd: Dict[str, Any]) -> None:
        if not view.strip():
            return

        for match in JS_FUNC_RE.finditer(view):
            opening = view.find("{", match.end())
            if opening >= 0:
                closing = _find_balanced_brace(view, opening)
                end_pos = closing + 1 if closing >= 0 else len(view)
            else:
                end_pos = len(view)
            self._register(file, match.group(1), "JS_FUNCTION", "js",
                           _line_of(view, match.start()),
                           _line_of(view, max(match.start(), end_pos - 1)),
                           view[match.start():end_pos], fd)

        ts_method_re = re.compile(r"(?:^|[^A-Za-z_$])(?:(?:public|private|protected|static|readonly|async)\s+)*(?:get\s+|set\s+)?([A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*\([^;{}]*\)\s*(?::[^,{]+)?\s*\{")
        for match in ts_method_re.finditer(view):
            opening = view.find("{", match.start())
            if opening >= 0:
                closing = _find_balanced_brace(view, opening)
                end_pos = closing + 1 if closing >= 0 else len(view)
            else:
                end_pos = len(view)
            name = match.group(1)
            if name not in JS_KEYWORDS and name not in {self.function_index[f]["name"] for f in fd["functions"]}:
                self._register(file, name, "TS_METHOD", "typescript",
                               _line_of(view, match.start()),
                               _line_of(view, max(match.start(), end_pos - 1)),
                               view[match.start():end_pos], fd)

        known = {self.function_index[f]["name"] for f in fd["functions"]}
        for match in JS_ARROW_RE.finditer(view):
            if match.group(1) in known:
                continue
            pos = match.end()
            while pos < len(view) and view[pos].isspace():
                pos += 1
            if pos < len(view) and view[pos] == "{":
                closing = _find_balanced_brace(view, pos)
                end_pos = closing + 1 if closing >= 0 else len(view)
            else:
                end_pos = pos
                while end_pos < len(view) and view[end_pos] not in "\r\n;":
                    end_pos += 1
            self._register(file, match.group(1), "JS_FUNCTION", "js",
                           _line_of(view, match.start()),
                           _line_of(view, max(match.start(), end_pos - 1)),
                           view[match.start():end_pos], fd)

    def _generic_functions(self, file: str, content: str, ext: str, fd: Dict[str, Any]) -> None:
        spec = detect_language(ext)
        if spec.parser == "python":
            self._python_functions(file, content, fd)
            return
        if spec.parser == "sql":
            self._sql_objects(file, content, fd, nested=spec.name == "plsql")
            return
        if spec.parser == "vbnet":
            self._vb_functions(file, content, fd)
            return
        parsed = find_functions(ext, content)  # exact boundaries from tree-sitter, when it is installed
        if parsed is not None:
            kind = f"{spec.name.upper().replace('-', '_')}_FUNCTION"
            for name, start_line, end_line, body in parsed:
                self._register(file, name, kind, spec.name, start_line, end_line, body.strip(), fd)
            return
        # tree-sitter (or its grammar) is missing, or the extension is markup that holds code
        # (.jsp, .aspx, .cshtml): fall back to the regular expressions.
        pattern = {
            "java": JAVA_CSHARP_STYLE_FUNC_RE,
            "csharp": JAVA_CSHARP_STYLE_FUNC_RE,
            "php": PHP_FUNC_RE,
        }.get(spec.parser)
        if pattern is None:
            return

        matches = [m for m in pattern.finditer(content) if m.group(1).lower() not in CODE_KEYWORDS]
        for index, match in enumerate(matches):
            start_pos = match.start()
            end_pos = matches[index + 1].start() if index + 1 < len(matches) else len(content)

            if spec.parser in {"java", "csharp", "php"}:
                opening = content.find("{", match.start(), end_pos)
                if opening >= 0:
                    closing = _find_balanced_brace(content, opening)
                    if closing >= 0:
                        end_pos = closing + 1

            body = content[start_pos:end_pos].strip()
            if not body:
                continue
            start_line = _line_of(content, start_pos)
            end_line = _line_of(content, max(start_pos, end_pos - 1))
            lang = spec.name
            kind = f"{spec.name.upper().replace('-', '_')}_FUNCTION"
            self._register(file, match.group(1), kind, lang, start_line, end_line, body, fd)

    def _python_functions(self, file: str, content: str, fd: Dict[str, Any]) -> None:
        try:
            tree = ast.parse(content)
        except (SyntaxError, ValueError):  # e.g. Python 2: still listed and searchable
            self.diagnostics.append({"type": "UNPARSABLE_PYTHON", "file": file})
            return
        lines = content.splitlines()
        nodes = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        for node in sorted(nodes, key=lambda n: n.lineno):
            start = min([node.lineno] + [d.lineno for d in node.decorator_list])
            self._register(file, node.name, "PYTHON_FUNCTION", "python", start, node.end_lineno,
                           "\n".join(lines[start - 1:node.end_lineno]), fd)

    def _sql_objects(self, file: str, content: str, fd: Dict[str, Any], nested: bool = False) -> None:
        """CREATE PROCEDURE/FUNCTION/...; for PL/SQL also the procedures inside a package body."""
        found = [(m.start(), m.end(), m.group(1)) for m in SQL_OBJECT_RE.finditer(content)]
        if nested or re.search(r"(?i)package\s+body", content):
            found += [(m.start(), m.end(), m.group(1)) for m in PLSQL_SUB_RE.finditer(content)]
        starts = sorted(s for s, _, _ in found)
        for begin, after, name in sorted(found):
            following = SQL_ANY_CREATE_RE.search(content, after)
            stops = [following.start()] if following else []
            stops += [s for s in starts if s > begin][:1]
            body = content[begin:min(stops) if stops else len(content)].rstrip()
            start = _line_of(content, begin)
            self._register(file, name, "SQL_OBJECT", "sql", start, start + body.count("\n"), body, fd)

    # ---- per-file processing -------------------------------------------
    def _index(self, path: Path) -> None:
        rel = path.relative_to(self.repo_root).as_posix()
        content = read_text_file(path)
        ext = path.suffix.lower()
        spec = detect_language(ext)
        fd: Dict[str, Any] = {
            "path": rel,
            "file_type": ext,
            "language": spec.name,
            "parser": spec.parser,
            "includes": [],
            "functions": [],
        }

        if ext in (".asp", ".inc"):
            for match in INCLUDE_RE.finditer(content):
                target = self._resolve(rel, match.group(3), match.group(1))
                fd["includes"].append(target)
                if target in self._all_files:
                    self._edge(rel, target)
                else:
                    self.diagnostics.append({
                        "type": "UNRESOLVED_INCLUDE",
                        "file": rel,
                        "reference": match.group(3),
                    })
            vb_view, js_view = split_regions(content)
            self._vb_functions(rel, vb_view, fd)
            self._js_functions(rel, js_view, fd)
        elif ext in (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx"):
            self._js_functions(rel, content, fd)
        elif ext in (".xml", ".xsd", ".xsl", ".xslt", ".config"):
            for reference in XML_REF_RE.findall(content):
                self._edge(rel, self._resolve(rel, reference))
        else:
            self._generic_functions(rel, content, ext, fd)

        self.file_index[rel] = fd
        self._all_files.add(rel)
        self._by_lower[rel.lower()] = rel
        self._by_basename[Path(rel).name].append(rel)

    def _process(self, path: Path) -> None:
        """Compatibility alias for incremental callers."""
        self._index(path)

    def build(self) -> Dict[str, Any]:
        self._reset()
        files: List[Path] = []
        for path in self.repo_root.rglob("*"):
            if not path.is_file():
                continue
            if set(path.relative_to(self.repo_root).parts) & SKIP_DIRS:
                continue
            if path.suffix.lower() in TEXT_EXTENSIONS:
                files.append(path)

        files = sorted(files)
        self._all_files = {path.relative_to(self.repo_root).as_posix() for path in files}
        for path in files:
            rel = path.relative_to(self.repo_root).as_posix()
            self._by_lower[rel.lower()] = rel
            self._by_basename[Path(rel).name.lower()].append(rel)

        for path in files:
            rel = path.relative_to(self.repo_root).as_posix()
            content = read_text_file(path)
            ext = path.suffix.lower()
            spec = detect_language(ext)
            fd: Dict[str, Any] = {"path": rel, "file_type": ext,
                                  "language": spec.name, "parser": spec.parser,
                                  "includes": [], "functions": []}

            if ext in (".asp", ".inc"):
                for match in INCLUDE_RE.finditer(content):
                    target = self._resolve(rel, match.group(3), match.group(1))
                    fd["includes"].append(target)
                    if target in self._all_files:
                        self._edge(rel, target)
                vb_view, js_view = split_regions(content)
                self._vb_functions(rel, vb_view, fd)
                self._js_functions(rel, js_view, fd)
            elif ext in (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx"):
                self._js_functions(rel, content, fd)
            elif ext in (".xml", ".xsd", ".xsl", ".xslt", ".config"):
                for reference in XML_REF_RE.findall(content):
                    self._edge(rel, self._resolve(rel, reference))
            else:
                self._generic_functions(rel, content, ext, fd)

            imports: List[str] = []
            for pattern in (
                r"(?m)^\s*import\s+(?:static\s+)?([^;\n]+)",
                r"(?m)^\s*using\s+(?:static\s+)?([^;\n]+)",
                r"(?m)^\s*(?:use|require(?:_once)?|include(?:_once)?)[\s\(]+([^;\n]+)",
                r"(?m)^\s*(?:import|require)\s*[\(]?['\"]([^'\"]+)['\"]",
            ):
                for match in re.finditer(pattern, content):
                    value = match.group(1).strip().strip(";'() ")
                    if value and value not in imports:
                        imports.append(value)
            if imports:
                self.import_index[rel] = imports

            framework: Dict[str, Any] = {"kind": spec.name, "entries": []}
            for pattern, kind in (
                (r"@(?:Component|Directive|Pipe|Injectable)", "angular"),
                (r"\b(?:React|useState|useEffect|createElement)\b", "react"),
                (r"<(?:form|button|input|select|textarea)\b", "html"),
                (r"(?:^|[,\n])\s*[.#][A-Za-z_-][\w-]*", "css"),
            ):
                if re.search(pattern, content, re.I | re.M):
                    framework["entries"].append(kind)
            if framework["entries"]:
                self.framework_index[rel] = framework

            self.search_tokens[rel] = sorted(set(tokenize(content)))
            self.manifest[rel] = {
                "hash": hashlib.sha256(path.read_bytes()).hexdigest(),
                "modified_time": datetime.fromtimestamp(path.stat().st_mtime).isoformat(),
            }
            self.file_index[rel] = fd

            model = extract_analysis_symbols(rel, content, ext, self.function_index)
            self.analysis_symbols.update(model["symbols"])
            for symbol_id, refs in model["references"].items():
                self.reference_index.setdefault(symbol_id, []).extend(refs)
            if model["entry_points"]:
                self.entry_point_index[rel] = model["entry_points"]
            if model["database_edges"]:
                self.database_index[rel] = model["database_edges"]
            if model["api_edges"]:
                self.api_index[rel] = model["api_edges"]
            self.control_flow_index.update(model["control_flow"])
            self.data_flow_index.update(model["data_flow"])
            self.semantic_chunks.extend(model["semantic_chunks"])

        self._build_call_graph()
        return {
            "function_index": self.function_index,
            "file_index": self.file_index,
            "symbol_index": self.symbol_index,
            "dependency_index": {k: sorted(v) for k, v in self.dependency_index.items()},
            "reverse_dependency_index": {k: sorted(v) for k, v in self.reverse_dependency_index.items()},
            "function_call_graph": self.function_call_graph,
            "function_callers": self.function_callers,
            "search_tokens": self.search_tokens,
            "repository_manifest": self.manifest,
            "analysis_symbols": self.analysis_symbols,
            "reference_index": self.reference_index,
            "entry_point_index": self.entry_point_index,
            "database_index": self.database_index,
            "api_index": self.api_index,
            "control_flow_index": self.control_flow_index,
            "data_flow_index": self.data_flow_index,
            "semantic_chunks": self.semantic_chunks,
            "qualified_symbols": self.qualified_symbols,
            "import_index": self.import_index,
            "framework_index": self.framework_index,
            "unresolved_calls": self.unresolved_calls,
            "diagnostics": self.diagnostics,
            "build_metadata": {
                "built_at": datetime.now().isoformat(),
                "repository_root": str(self.repo_root),
                "file_count": len(self.file_index),
                "function_count": len(self.function_index),
                "call_edges": sum(len(v) for v in self.function_call_graph.values()),
                "diagnostic_count": len(self.diagnostics),
                "project_name": _project_name(self.repo_root),
            },
        }

    def index(self, paths: List[Path]) -> None:
        """Index a set of files."""
        for path in paths:
            try:
                if path.suffix.lower() in (".asp", ".inc", ".js", ".xml"):
                    self._process(path)
                else:
                    self._index(path)
            except Exception:
                self.diagnostics.append({"type": "ERROR", "file": path.as_posix(), "message": str(sys.exc_info()[1])})

    def save(self, out_folder, project_name=None) -> Dict[str, Any]:
        """Build, validate, and atomically publish artifacts directly in ``out_folder``.

        ``project_name`` is retained only for backward-compatible callers. Artifact
        folder selection belongs to the caller to prevent accidental nested folders.
        """
        out = Path(out_folder).expanduser().resolve()
        out.parent.mkdir(parents=True, exist_ok=True)

        log_agent_message("Building repository index artifacts")
        artifacts = self.build()

        required = {
            "function_index", "file_index", "symbol_index", "dependency_index",
            "reverse_dependency_index", "function_call_graph", "function_callers",
            "search_tokens", "repository_manifest", "build_metadata",
        }
        missing = sorted(required - set(artifacts))
        if missing:
            raise RuntimeError(f"Artifact build is missing required outputs: {', '.join(missing)}")

        temp_parent = tempfile.mkdtemp(prefix="code-analysis-", dir=str(out.parent))
        temp_out = Path(temp_parent)
        backup = out.parent / f".{out.name}.backup"

        try:
            artifact_items = list(artifacts.items())
            for index, (name, data) in enumerate(artifact_items, start=1):
                log_agent_message(
                    f"Saving repository index artifact {index}/{len(artifact_items)}: {name}"
                )
                (temp_out / f"{name}.json").write_text(
                    json.dumps(data, indent=1), encoding="utf-8"
                )

            for name in required:
                path = temp_out / f"{name}.json"
                if not path.exists():
                    raise RuntimeError(f"Artifact validation failed: missing {name}.json")
                json.loads(path.read_text(encoding="utf-8"))

            if out.exists():
                if backup.exists():
                    shutil.rmtree(backup)
                out.rename(backup)

            temp_out.rename(out)
            if backup.exists():
                shutil.rmtree(backup)
        except Exception:
            if backup.exists() and not out.exists():
                backup.rename(out)
            raise
        finally:
            if temp_out.exists():
                shutil.rmtree(temp_out)

        log_agent_message(
            "Repository index complete: "
            f"{len(self.file_index)} files, {len(self.function_index)} functions"
        )
        return artifacts

    def load(self, in_folder: Path) -> None:
        """Load an index from disk."""
        with (in_folder / "functions.json").open("r", encoding="utf-8") as f:
            self.function_index = {f["id"]: f for f in json.load(f)}
        with (in_folder / "files.json").open("r", encoding="utf-8") as f:
            self.file_index = {f["path"]: f for f in json.load(f)}
        with (in_folder / "symbols.json").open("r", encoding="utf-8") as f:
            self.symbol_index = json.load(f)
        with (in_folder / "dependencies.json").open("r", encoding="utf-8") as f:
            self.dependency_index = json.load(f)
        with (in_folder / "reverse_dependencies.json").open("r", encoding="utf-8") as f:
            self.reverse_dependency_index = json.load(f)
        with (in_folder / "diagnostics.json").open("r", encoding="utf-8") as f:
            self.diagnostics = json.load(f)

        self._all_files = set(self.file_index.keys())
        self._by_lower = {k.lower(): k for k in self.file_index.keys()}
        for k, v in self.file_index.items():
            self._by_basename[v["file_name"]].append(k)

    def analyze(self, source_file: str, entry_points: Optional[List[str]] = None) -> None:
        """Perform semantic analysis on the repository."""
        if entry_points is None:
            entry_points = []
        self.entry_point_index.clear()
        self.database_index.clear()
        self.api_index.clear()
        self.control_flow_index.clear()
        self.data_flow_index.clear()
        self.semantic_chunks.clear()

        analyzed_files = set()
        queue = deque()
        for ep in entry_points:
            target = self._resolve(source_file, ep)
            if target in self.file_index:
                queue.append(target)
            else:
                self.diagnostics.append({"type": "UNRESOLVED_ENTRY_POINT", "file": source_file, "entry_point": ep})

        while queue:
            file = queue.popleft()
            if file in analyzed_files:
                continue
            analyzed_files.add(file)
            fd = self.file_index[file]
            content = read_text_file(Path(file))
            rel_path = fd["path"]

            for m in INCLUDE_RE.finditer(content):
                target = self._resolve(rel_path, m.group(3), m.group(1))
                if target in self.file_index:
                    self._edge(rel_path, target)
                else:
                    self.diagnostics.append({"type": "UNRESOLVED_INCLUDE", "file": rel_path,
                                             "reference": m.group(3)})

            vb_view, js_view = split_regions(content)
            self._vb_functions(rel_path, vb_view, fd)
            self._js_functions(rel_path, js_view, fd)

            for pattern in (SERVER_EXECUTE_RE, SERVER_TRANSFER_RE, SCRIPT_SRC_RE):
                for ref in pattern.findall(content):
                    self._edge(rel_path, self._resolve(rel_path, ref))

            self.database_index[rel_path] = {
                "functions": fd["functions"],
                "includes": fd["includes"],
                "path": rel_path,
            }
            for func in fd["functions"]:
                self.api_index.setdefault(func, []).append(rel_path)

        for file in analyzed_files:
            fd = self.file_index[file]
            for func in fd["functions"]:
                callers = self.function_callers.setdefault(func, [])
                for caller in callers:
                    if caller not in analyzed_files:
                        continue
                    cf = self.function_call_graph.setdefault(caller, [])
                    if func not in cf:
                        cf.append(func)

        for file in analyzed_files:
            fd = self.file_index[file]
            for func in fd["functions"]:
                if func in self.function_call_graph:
                    continue
                self.function_call_graph[func] = []

        for file in analyzed_files:
            fd = self.file_index[file]
            for func in fd["functions"]:
                if func in self.function_call_graph:
                    continue
                self.function_call_graph[func] = []

        self.semantic_chunks = [{"file": f, "functions": fd["functions"]} for f, fd in self.file_index.items()]

    def _build_call_graph(self) -> None:
        by_name: Dict[str, List[str]] = defaultdict(list)
        for fid, meta in self.function_index.items():
            by_name[meta["name"].lower()].append(fid)

        graph: Dict[str, set] = {}
        callers: Dict[str, set] = defaultdict(set)
        unresolved: Dict[str, List[Dict[str, Any]]] = {}
        for fid, meta in self.function_index.items():
            code = strip_code(meta["body"], "py" if meta["lang"] == "python" else
                              "js" if meta["lang"] in {"javascript", "typescript", "js", "tsx"} else "vb")
            for match in IDENT_RE.finditer(code):
                name = match.group(0)
                key = name.lower()
                targets = by_name.get(key, [])
                if not targets:
                    continue

                same_file = [target for target in targets
                             if self.function_index[target]["file"] == meta["file"]]
                same_namespace = [target for target in targets
                                  if self.function_index[target].get("namespace") == meta.get("namespace")]
                included_files = self.dependency_index.get(meta["file"], set())
                included_targets = [target for target in targets
                                    if self.function_index[target]["file"] in included_files]
                resolved = same_file or same_namespace or included_targets
                if len(resolved) == 1:
                    target = resolved[0]
                    if target != fid:
                        graph.setdefault(fid, set()).add(target)
                        callers[target].add(fid)
                elif len(resolved) > 1:
                    unresolved.setdefault(fid, []).append({
                        "name": name,
                        "line": meta["start_line"],
                        "reason": "ambiguous_same_scope",
                        "candidate_ids": resolved,
                    })

        self.function_call_graph = {key: sorted(value) for key, value in graph.items()}
        self.function_callers = {key: sorted(value) for key, value in callers.items()}
        self.unresolved_calls = unresolved


def _project_name(repo_root: Path) -> str:
    configured = os.getenv("PROJECT_NAME")
    name = configured.strip() if configured and configured.strip() else repo_root.name
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return name or "unknown_project"
