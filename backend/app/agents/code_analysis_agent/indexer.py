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

import hashlib
import json
import os
import posixpath
import re
import sys
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from dotenv import load_dotenv

from .analysis_model import extract_analysis_symbols

load_dotenv()

SUPPORTED_PATTERNS = ("*.asp", "*.inc", "*.js", "*.xml")
SKIP_DIRS = {".git", "node_modules", "bin", "obj", ".svn", "__pycache__"}
MAX_BODY_CHARS = 40000

INCLUDE_RE = re.compile(r'<!--\s*#include\s+(file|virtual)\s*=\s*(["\'])([^"\']+)\2', re.I)
VB_DEF_RE = re.compile(r"^[ \t]*(?:(?:Public|Private)[ \t]+)?(Function|Sub)[ \t]+(\w+)", re.I | re.M)
SCRIPT_BLOCK_RE = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.I | re.S)
JS_FUNC_RE = re.compile(r"\b(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(")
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


# --------------------------------------------------------------------------
# helpers shared with repo_index.py
# --------------------------------------------------------------------------
def read_text_file(path: Path) -> str:
    """Decode bytes strictly (utf-8-sig, cp1252) before falling back to latin-1."""
    raw = Path(path).read_bytes()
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
        self.function_index[fid] = {
            "id": fid, "name": name, "file": file, "type": kind, "lang": lang,
            "start_line": start, "end_line": end, "body": body[:MAX_BODY_CHARS],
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

    # ---- per-file processing -------------------------------------------
    def _process(self, path: Path) -> None:
        rel = path.relative_to(self.repo_root).as_posix()
        content = read_text_file(path)
        ext = path.suffix.lower()
        fd: Dict[str, Any] = {"path": rel, "file_type": ext, "includes": [], "functions": []}

        if ext in (".asp", ".inc"):
            for m in INCLUDE_RE.finditer(content):
                target = self._resolve(rel, m.group(3), m.group(1))
                fd["includes"].append(target)
                if target in self._all_files:
                    self._edge(rel, target)
                else:
                    self.diagnostics.append({"type": "UNRESOLVED_INCLUDE", "file": rel,
                                             "reference": m.group(3)})
            vb_view, js_view = split_regions(content)
            self._vb_functions(rel, vb_view, fd)
            self._js_functions(rel, js_view, fd)
            for pattern in (SERVER_EXECUTE_RE, SERVER_TRANSFER_RE, SCRIPT_SRC_RE):
                for ref in pattern.findall(content):
                    self._edge(rel, self._resolve(rel, ref))
        elif ext == ".js":
            self._js_functions(rel, content, fd)
        elif ext == ".xml":
            for ref in XML_REF_RE.findall(content):
                self._edge(rel, self._resolve(rel, ref))

        self.search_tokens[rel] = sorted(set(tokenize(content)))
        self.manifest[rel] = {
            "hash": hashlib.sha256(path.read_bytes()).hexdigest(),
            "modified_time": datetime.fromtimestamp(path.stat().st_mtime).isoformat(),
        }
        self.file_index[rel] = fd

        model = extract_analysis_symbols(rel, content, ext, self.function_index)
        self.analysis_symbols.update(model["symbols"])
        for sid, refs in model["references"].items():
            self.reference_index.setdefault(sid, []).extend(refs)
        if model["entry_points"]:
            self.entry_point_index[rel] = model["entry_points"]
        if model["database_edges"]:
            self.database_index[rel] = model["database_edges"]
        if model["api_edges"]:
            self.api_index[rel] = model["api_edges"]
        self.control_flow_index.update(model["control_flow"])
        self.data_flow_index.update(model["data_flow"])
        self.semantic_chunks.extend(model["semantic_chunks"])

    # ---- call graph ------------------------------------------------------
    def _include_reach(self, file: str, depth: int = 3) -> set:
        seen, queue = {file}, deque([(file, 0)])
        while queue:
            current, d = queue.popleft()
            if d >= depth:
                continue
            for nxt in self.dependency_index.get(current, ()):
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append((nxt, d + 1))
        return seen

    def _pick_targets(self, caller_file: str, targets: List[str], reach: Dict[str, set]) -> List[str]:
        same = [t for t in targets if self.function_index[t]["file"] == caller_file]
        if same:
            return same
        if caller_file not in reach:
            reach[caller_file] = self._include_reach(caller_file)
        included = [t for t in targets if self.function_index[t]["file"] in reach[caller_file]]
        if included:
            return included
        if len(targets) == 1:
            return targets
        self.diagnostics.append({"type": "AMBIGUOUS_CALL", "file": caller_file,
                                 "candidates": targets[:5]})
        return []

    def _build_call_graph(self) -> None:
        by_name: Dict[str, List[str]] = defaultdict(list)
        for fid, meta in self.function_index.items():
            by_name[meta["name"].lower()].append(fid)

        graph: Dict[str, set] = {}
        callers: Dict[str, set] = defaultdict(set)
        reach: Dict[str, set] = {}
        for fid, meta in self.function_index.items():
            code = strip_code(meta["body"], meta["lang"])
            code = code.split("\n", 1)[1] if "\n" in code else ""  # skip the definition line
            refs = set()
            for m in IDENT_RE.finditer(code):
                if m.start() > 0 and code[m.start() - 1] == ".":
                    continue  # obj.Method is not a repository function
                key = m.group(0).lower()
                if key in by_name:
                    refs.add(key)
            for key in refs:
                same_lang = [t for t in by_name[key] if self.function_index[t]["lang"] == meta["lang"]]
                for target in self._pick_targets(meta["file"], same_lang, reach) if same_lang else []:
                    if target != fid:
                        graph.setdefault(fid, set()).add(target)
                        callers[target].add(fid)
        self.function_call_graph = {k: sorted(v) for k, v in graph.items()}
        self.function_callers = {k: sorted(v) for k, v in callers.items()}

    # ---- public ----------------------------------------------------------
    def build(self) -> Dict[str, Any]:
        self._reset()
        print(f"[INDEXER] Starting repository index: {self.repo_root}", flush=True)
        files: List[Path] = []
        for pattern in SUPPORTED_PATTERNS:
            files.extend(p for p in self.repo_root.rglob(pattern)
                         if not (set(p.relative_to(self.repo_root).parts) & SKIP_DIRS))
        files = sorted(dict.fromkeys(files))
        print(f"[INDEXER] Discovered {len(files)} supported files", flush=True)
        for index, p in enumerate(files, start=1):
            rel = p.relative_to(self.repo_root).as_posix()
            print(f"[INDEXER] Processing file {index}/{len(files)}: {rel}", flush=True)
            try:
                self._process(p)
            except Exception as exc:
                print(f"[INDEXER] FAILED while processing: {rel} ({type(exc).__name__}: {exc})", flush=True)
                raise
            print(f"[INDEXER] Completed file {index}/{len(files)}: {rel}", flush=True)
        print("[INDEXER] Building call graph...", flush=True)
        self._build_call_graph()
        print("[INDEXER] Call graph complete", flush=True)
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

    def save(self, out_folder, project_name=None) -> Dict[str, Any]:
        out = Path(out_folder)
        out.mkdir(parents=True, exist_ok=True)
        if not project_name:
            project_folder = out
        else:
            project_folder = out / f"{project_name}_artifacts"
        project_folder.mkdir(parents=True, exist_ok=True)
    
        print("[INDEXER] Building artifacts...", flush=True)
        artifacts = self.build()
        artifact_items = list(artifacts.items())
        for index, (name, data) in enumerate(artifact_items, start=1):
            print(f"[INDEXER] Saving artifact {index}/{len(artifact_items)}: {name}", flush=True)
            (project_folder / f"{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        print(f"[INDEXER] Index complete: {len(self.file_index)} files, {len(self.function_index)} functions", flush=True)
        return artifacts


def _project_name(repo_root: Path) -> str:
    configured = os.getenv("PROJECT_NAME")
    if configured and configured.strip():
        name = configured.strip()
    else:
        name = repo_root.name
        if name.lower() in {"root", "src", "source", "app", "main"}:
            name = repo_root.parent.name or name
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return name or "unknown_project"


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python -m code_analysis_agent.indexer <repo_root> <out_folder>")
    project_name = _project_name(sys.argv[1])
    meta = RepositoryIndexer(sys.argv[1]).save(sys.argv[2],project_name)["build_metadata"]
    print(json.dumps(meta, indent=2))
