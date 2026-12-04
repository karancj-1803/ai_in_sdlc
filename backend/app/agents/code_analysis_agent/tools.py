"""Tools the investigation agent calls (the 'Copilot-style' read/search loop).

CodeTools also records which line ranges the agent actually opened. The final
answer may only cite code from those ranges, and snippets are re-read from disk
by the program, never copied from the model's text.
"""
from __future__ import annotations

import fnmatch
import re
from collections import defaultdict
from typing import Any, Dict, List, Tuple

from .repo_index import RepoIndex

MAX_READ_LINES = 160
MAX_GREP_HITS = 25


class CodeTools:
    NAMES = ("search_code", "grep", "read_function", "read_lines",
             "find_callers", "find_callees", "list_includes",
             "workspace_symbols", "find_references", "find_definition",
             "read_symbol", "list_entry_points", "trace_reachability", "impact")

    def __init__(self, index: RepoIndex):
        self.index = index
        self.seen: Dict[str, List[Tuple[int, int]]] = defaultdict(list)
        self.direct_reads: Dict[str, List[Tuple[int, int]]] = defaultdict(list)
        self.file_scores: Dict[str, float] = {}
        self.function_scores: Dict[str, Tuple[float, str]] = {}
        self.log: List[Dict[str, Any]] = []

    # ---- read-range bookkeeping -------------------------------------------
    def _see(self, file: str, start: int, end: int) -> None:
        self.seen[file].append((start, end))

    def _read(self, file: str, start: int, end: int) -> None:
        """Record evidence that came from an explicit source-reading tool."""
        self._see(file, start, end)
        self.direct_reads[file].append((start, end))

    def covers(self, file: str, start: int, end: int) -> bool:
        """True if [start, end] overlaps any source range actually opened."""
        return any(s <= end and start <= e for s, e in self.seen.get(file, ()))

    def covers_direct_read(self, file: str, start: int, end: int) -> bool:
        """True only when explicit reads, taken together, opened every line of the range."""
        next_line = start
        for s, e in sorted(self.direct_reads.get(file, ())):
            if s > next_line:
                break
            next_line = max(next_line, e + 1)
        return next_line > end

    # ---- dispatch -----------------------------------------------------------
    def run(self, name: str, args: Dict[str, Any]) -> str:
        args = args if isinstance(args, dict) else {}
        if name not in self.NAMES:
            return f"ERROR: unknown tool '{name}'. Available: {', '.join(self.NAMES)}"
        try:
            out = getattr(self, f"_{name}")(**args)
        except TypeError as exc:
            out = f"ERROR: bad arguments for {name}: {exc}"
        self.log.append({"tool": name, "args": args})
        return out

    # ---- tools ---------------------------------------------------------------
    def _search_code(self, query: str = "") -> str:
        hits = self.index.search(str(query))
        if not hits:
            return "No matches. Try different identifiers, error text, or business terms."
        lines = []
        for h in hits:
            if h["kind"] == "function":
                self.function_scores[h["id"]] = max(self.function_scores.get(h["id"], (0, ""))[0],
                                                    h["score"]), h["file"]
                lines.append(f"[function] {h['id']}  lines {h['start_line']}-{h['end_line']}  score {h['score']}")
            else:
                self.file_scores[h["file"]] = max(self.file_scores.get(h["file"], 0), h["score"])
                lines.append(f"[file] {h['file']}  score {h['score']}")
        return "\n".join(lines)

    def _grep(self, pattern: str = "", file_glob: str = "") -> str:
        try:
            rx = re.compile(pattern, re.I)
        except re.error:
            rx = re.compile(re.escape(pattern), re.I)
        glob = str(file_glob or "").lower()
        hits: List[str] = []
        total = 0
        for file in self.index.file_index:
            if glob and not (fnmatch.fnmatch(file.lower(), glob)
                             or fnmatch.fnmatch(file.lower().rsplit("/", 1)[-1], glob)):
                continue
            for number, text in enumerate(self.index.lines(file), start=1):
                if rx.search(text):
                    total += 1
                    if len(hits) < MAX_GREP_HITS:
                        hits.append(f"{file}:{number}: {text.strip()[:180]}")
                        self._see(file, max(1, number - 2), number + 2)
        if not hits:
            return "No matches."
        more = f"\n... {total - len(hits)} more matches; narrow the pattern or file_glob." if total > len(hits) else ""
        return "\n".join(hits) + more

    def _read_function(self, function: str = "") -> str:
        ids = self.index.resolve_function(function)
        if not ids:
            return f"No function matching '{function}'. Use search_code first."
        if len(ids) > 1:
            return "Ambiguous name. Call again with one full id:\n" + "\n".join(self.index.describe(i) for i in ids[:15])
        meta = self.index.function_index[ids[0]]
        src = self.index.lines(meta["file"])
        start, end = meta["start_line"], meta["end_line"]
        body = src[start - 1:end] if src else meta["body"].splitlines()
        shown = body[:MAX_READ_LINES]
        self._read(meta["file"], start, start + len(shown) - 1)
        numbered = "\n".join(f"{start + i:>5}| {line}" for i, line in enumerate(shown))
        note = f"\n... truncated at {MAX_READ_LINES} lines; use read_lines for the rest." if len(body) > len(shown) else ""
        callers = self.index.function_callers.get(ids[0], [])
        callees = self.index.function_call_graph.get(ids[0], [])
        return (f"{ids[0]}  (lines {start}-{end})\n{numbered}{note}\n"
                f"callers: {', '.join(callers[:8]) or 'none'}\n"
                f"callees: {', '.join(callees[:8]) or 'none'}")

    def _read_lines(self, file: str = "", start: int = 1, end: int = 80) -> str:
        resolved = self.index.resolve_file(file)
        if not resolved:
            return f"File '{file}' not found in the index."
        src = self.index.lines(resolved)
        start = max(1, int(start))
        end = min(len(src), int(end), start + MAX_READ_LINES - 1)
        if end < start:
            return f"{resolved} has {len(src)} lines."
        self._read(resolved, start, end)
        return f"{resolved} lines {start}-{end}\n" + "\n".join(
            f"{n:>5}| {src[n - 1]}" for n in range(start, end + 1))

    def _find_callers(self, function: str = "") -> str:
        ids = self.index.resolve_function(function)
        if not ids:
            return f"No function matching '{function}'."
        return "\n".join(f"{i} <- " + (", ".join(self.index.function_callers.get(i, [])) or "no callers found")
                         for i in ids[:5])

    def _find_callees(self, function: str = "") -> str:
        ids = self.index.resolve_function(function)
        if not ids:
            return f"No function matching '{function}'."
        return "\n".join(f"{i} -> " + (", ".join(self.index.function_call_graph.get(i, [])) or "no callees found")
                         for i in ids[:5])

    def _list_includes(self, file: str = "") -> str:
        resolved = self.index.resolve_file(file)
        if not resolved:
            return f"File '{file}' not found in the index."
        deps = self.index.dependency_index.get(resolved, [])
        rev = self.index.reverse_dependency_index.get(resolved, [])
        return (f"{resolved}\nincludes/references: {', '.join(deps) or 'none'}\n"
                f"included/referenced by ({len(rev)}): {', '.join(rev[:15]) or 'none'}")

    def _workspace_symbols(self, query: str = "", limit: int = 25) -> str:
        hits = []
        needle = str(query or "").lower()
        for sid, meta in getattr(self.index, "analysis_symbols", {}).items():
            if needle and needle not in sid.lower() and needle not in meta.get("name", "").lower():
                continue
            hits.append(f"[symbol] {sid}  {meta['kind']}  lines {meta['start_line']}-{meta['end_line']}")
            if len(hits) >= max(1, int(limit)):
                break
        return "\n".join(hits) or "No matching symbols."

    def _find_references(self, symbol: str = "") -> str:
        needle = str(symbol or "").lower()
        refs = []
        for sid, items in getattr(self.index, "reference_index", {}).items():
            if needle and needle not in sid.lower() and not any(needle in str(r.get("name", "")).lower() for r in items):
                continue
            for ref in items:
                refs.append(f"{ref['file']}:{ref['line']} [{ref['kind']}] {ref['snippet']}")
                if len(refs) >= 40:
                    return "\n".join(refs)
        return "\n".join(refs) or "No references found."

    def _find_definition(self, symbol: str = "") -> str:
        needle = str(symbol or "").lower()
        hits = []
        for sid, meta in getattr(self.index, "analysis_symbols", {}).items():
            if needle in sid.lower() or needle in meta.get("name", "").lower():
                hits.append(f"{sid}  {meta['file']}:{meta['start_line']}-{meta['end_line']}  {meta['kind']}")
        return "\n".join(hits[:30]) or "No definition found."

    def _read_symbol(self, symbol: str = "") -> str:
        meta = getattr(self.index, "analysis_symbols", {}).get(str(symbol or ""))
        if not meta:
            return f"Symbol '{symbol}' not found. Use workspace_symbols or find_definition."
        resolved = self.index.resolve_file(meta["file"])
        if not resolved:
            return f"File '{meta['file']}' not found in the index."
        src = self.index.lines(resolved)
        start = max(1, int(meta["start_line"]))
        end = min(len(src), int(meta["end_line"]))
        self._see(resolved, start, end)
        self._read(resolved, start, end)
        return f"{meta['id']} lines {start}-{end}\n" + "\n".join(
            f"{n:>5}| {src[n - 1]}" for n in range(start, end + 1)
        )

    def _list_entry_points(self, file: str = "", name: str = "") -> str:
        needle = str(name or "").lower()
        hits = []
        for rel, entries in getattr(self.index, "entry_point_index", {}).items():
            if file and rel.lower() != str(file).lower():
                continue
            for entry in entries:
                if needle and needle not in str(entry.get("name", "")).lower():
                    continue
                hits.append(f"{rel}:{entry['line']} [{entry['kind']}] {entry['name']}")
        return "\n".join(hits[:50]) or "No entry points found."

    def _trace_reachability(self, function: str = "", max_depth: int = 8) -> str:
        ids = self.index.resolve_function(function)
        if not ids:
            return f"No function matching '{function}'."
        start = ids[0]
        graph = self.index.function_call_graph
        reverse = self.index.function_callers
        queue = [(start, [start])]
        seen = {start}
        paths = []
        while queue:
            node, path = queue.pop(0)
            if len(path) - 1 >= max_depth:
                continue
            for nxt in graph.get(node, []):
                if nxt in seen:
                    continue
                seen.add(nxt)
                next_path = path + [nxt]
                paths.append(next_path)
                queue.append((nxt, next_path))
        lines = ["reachable from " + start]
        lines.extend(" -> ".join(path) for path in paths[:25])
        entry = [fid for fid, callers in reverse.items() if fid in ids]
        return "\n".join(lines) if paths else f"No transitive callees found from {start}."

    def _impact(self, function: str = "", file: str = "") -> str:
        ids = self.index.resolve_function(function) if function else []
        target_file = self.index.resolve_file(file) if file else (ids and self.index.function_index[ids[0]]["file"])
        if not target_file:
            return "Provide a known function or ASP/INC/JS/XML file."
        included = list(self.index.dependency_index.get(target_file, []))
        included_by = list(self.index.reverse_dependency_index.get(target_file, []))
        db_edges = getattr(self.index, "database_index", {}).get(target_file, [])
        api_edges = getattr(self.index, "api_index", {}).get(target_file, [])
        lines = [f"impact root: {target_file}"]
        lines.append("includes/references: " + (", ".join(included) or "none"))
        lines.append("included/referenced by: " + (", ".join(included_by[:20]) or "none"))
        lines.extend(f"database: line {e['line']} {e['kind']}" for e in db_edges[:15])
        lines.extend(f"api/xml: line {e['line']} {e['kind']} {e.get('name', e.get('expression', ''))}" for e in api_edges[:15])
        return "\n".join(lines)
