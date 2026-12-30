"""Live, read-only tools over the repository the agent is investigating.

Any text file can be listed, searched and read, whatever its language. Ignored
files (.gitignore), dependency/build folders, binaries, minified files and files
whose name marks them as secrets are never shown to the model.

RepoTools also records which lines the model actually read; the final answer may
only cite those.
"""
from __future__ import annotations

import fnmatch
import os
import posixpath
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .indexer import read_text_file
from .language_registry import SKIP_DIRS
from app.core.env_config import env_int

MAX_READ_LINES = env_int("CODE_ANALYSIS_MAX_READ_LINES", 200, 1)
MAX_READ_CHARS = env_int("CODE_ANALYSIS_MAX_READ_CHARS", 30000, 100)
MAX_LINE_CHARS = 500
MAX_GREP_HITS = env_int("CODE_ANALYSIS_MAX_GREP_HITS", 50, 1)
MAX_LISTED = 200
MAX_CONTEXT = 5
MAX_FILE_BYTES = env_int("CODE_ANALYSIS_MAX_FILE_BYTES", 2_000_000, 1000)
SECRET_PATTERNS = (".env*", "*.env", "*.pem", "*.key", "*secret*", "*.pfx", "*.p12",
                   "*.keystore", "id_rsa*", "id_ed25519*")


def _glob_regex(pattern: str) -> str:
    """Translate a path glob: * and ? stay inside one folder, ** crosses folders."""
    out, i, n = [], 0, len(pattern)
    while i < n:
        ch = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
            continue
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
            continue
        if ch == "*":
            out.append("[^/]*")
        elif ch == "?":
            out.append("[^/]")
        elif ch == "{" and "}" in pattern[i:]:
            end = pattern.index("}", i)
            out.append("(?:" + "|".join(_glob_regex(p) for p in pattern[i + 1:end].split(",")) + ")")
            i = end
        elif ch == "[" and "]" in pattern[i + 2:]:
            end = pattern.index("]", i + 2)
            body = pattern[i + 1:end].replace("\\", "\\\\")
            out.append("[" + ("^" + body[1:] if body.startswith("!") else body) + "]")
            i = end
        else:
            out.append(re.escape(ch))
        i += 1
    return "".join(out)


def _compile_glob(pattern: str) -> re.Pattern:
    """A pattern without a slash matches the file name in any folder."""
    pattern = pattern.replace("\\", "/")
    prefix = "" if "/" in pattern.rstrip("/") else "(?:.*/)?"
    try:
        return re.compile(prefix + _glob_regex(pattern.lstrip("/")) + r"\Z", re.I)
    except re.error:
        return re.compile(re.escape(pattern) + r"\Z", re.I)


def _is_secret(name: str) -> bool:
    name = name.lower()
    return any(fnmatch.fnmatchcase(name, p) for p in SECRET_PATTERNS)


class RepoTools:
    NAMES = ("list_dir", "glob", "grep", "read_file")

    def __init__(self, root):
        self.root = Path(root).resolve()
        self.read_ranges: Dict[str, List[Tuple[int, int]]] = defaultdict(list)
        self.log: List[Dict[str, Any]] = []
        self._rules: Dict[str, list] = {}
        self._files: Optional[List[str]] = None
        self._text: Dict[str, Optional[List[str]]] = {}

    # ---- what is visible ----------------------------------------------------
    def _ignore_rules(self, folder: str) -> list:
        """(regex, negated, folders_only) from the .gitignore in one folder."""
        if folder not in self._rules:
            rules = []
            try:
                text = read_text_file(self.root / folder / ".gitignore")
            except OSError:
                text = ""
            for line in text.splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                negated = line.startswith("!")
                line = line[1:] if negated else line
                folders_only = line.endswith("/")
                line = line.rstrip("/")
                prefix = "" if "/" in line else "(?:.*/)?"
                try:
                    rx = re.compile(prefix + _glob_regex(line.lstrip("/")) + r"\Z")
                except re.error:
                    continue
                rules.append((rx, negated, folders_only))
            self._rules[folder] = rules
        return self._rules[folder]

    def _hidden(self, rel: str, is_dir: bool) -> bool:
        """True if this one entry is excluded (its parent folders are checked by the caller)."""
        name = posixpath.basename(rel)
        if is_dir and name in SKIP_DIRS:
            return True
        if _is_secret(name):
            return True
        parts = rel.split("/")
        ignored = False
        for depth in range(len(parts)):  # deeper .gitignore files win
            local = "/".join(parts[depth:])
            for rx, negated, folders_only in self._ignore_rules("/".join(parts[:depth])):
                if (is_dir or not folders_only) and rx.match(local):
                    ignored = not negated
        return ignored

    def _safe(self, path: str) -> Optional[str]:
        """Repository-relative form of a path, or None if it leaves the repository."""
        raw = str(path or "").replace("\\", "/").strip()
        if not raw or raw in (".", "/"):
            return ""
        if re.match(r"^[A-Za-z]:", raw) or raw.startswith("//"):
            return None
        rel = posixpath.normpath(raw.lstrip("/"))
        if rel == ".." or rel.startswith("../"):
            return None
        return "" if rel == "." else rel

    def _inside(self, path: Path) -> bool:
        resolved = path.resolve()
        return resolved == self.root or self.root in resolved.parents

    def files(self) -> List[str]:
        if self._files is None:
            found: List[str] = []
            for folder, dirs, names in os.walk(self.root):
                base = Path(folder).relative_to(self.root).as_posix()
                base = "" if base == "." else base + "/"
                dirs[:] = [d for d in dirs
                           if not self._hidden(base + d, True) and self._inside(Path(folder) / d)]
                found.extend(base + n for n in names
                             if not self._hidden(base + n, False) and self._inside(Path(folder) / n))
            self._files = sorted(found)
        return self._files

    def resolve(self, path: str) -> Optional[str]:
        """The visible file a path refers to; a bare file name must be unique."""
        rel = self._safe(path)
        if not rel:
            return None
        files = self.files()
        if rel in files:
            return rel
        lowered = rel.lower()
        matches = [f for f in files if f.lower() == lowered]
        # A hidden file that really is there is never swapped for a namesake.
        if not matches and "/" not in lowered and not (self.root / rel).exists():
            matches = [f for f in files if posixpath.basename(f).lower() == lowered]
        return matches[0] if len(matches) == 1 else None

    def lines(self, rel: str) -> Optional[List[str]]:
        """Lines of a visible file; None for binary, minified or oversized files."""
        if rel not in self._text:
            self._text[rel] = self._load(rel)
        return self._text[rel]

    def _load(self, rel: str) -> Optional[List[str]]:
        path = self.root / rel
        if rel.lower().endswith((".min.js", ".min.css", ".map")):
            return None
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                return None
            with path.open("rb") as handle:
                head = handle.read(65536)
            if not head.startswith((b"\xff\xfe", b"\xfe\xff")) and b"\x00" in head:
                return None
            lines = read_text_file(path).splitlines()
        except OSError:
            return None
        sample = lines[:200]
        if sample and sum(map(len, sample)) / len(sample) > MAX_LINE_CHARS:
            return None
        return lines

    # ---- bookkeeping --------------------------------------------------------
    def covers_direct_read(self, file: str, start: int, end: int) -> bool:
        """True only when reads, taken together, showed every line of the range."""
        next_line = start
        for s, e in sorted(self.read_ranges.get(file, ())):
            if s > next_line:
                break
            next_line = max(next_line, e + 1)
        return next_line > end

    def run(self, name: str, args: Dict[str, Any]) -> str:
        if name not in self.NAMES:
            return f"ERROR: unknown tool '{name}'. Available: {', '.join(self.NAMES)}"
        args = args if isinstance(args, dict) else {}
        self.log.append({"tool": name, "args": args})
        try:
            return getattr(self, name)(**args)
        except (TypeError, ValueError, OSError) as exc:
            return f"ERROR: bad call to {name}: {exc}"

    # ---- tools --------------------------------------------------------------
    def list_dir(self, path: str = ".") -> str:
        rel = self._safe(path)
        if rel is None:
            return "ERROR: path is outside the repository."
        prefix = rel + "/" if rel else ""
        entries = set()
        for file in self.files():
            if file.startswith(prefix):
                head, slash, _ = file[len(prefix):].partition("/")
                entries.add(head + slash)
        if not entries:
            return f"ERROR: no visible folder '{path}'."
        return _capped(sorted(entries, key=lambda e: (not e.endswith("/"), e.lower())), "entries")

    def glob(self, pattern: str = "**/*") -> str:
        rx = _compile_glob(str(pattern))
        found = [f for f in self.files() if rx.match(f)]
        return _capped(found, "files") if found else "No matching files."

    def grep(self, pattern: str = "", glob: str = "", context: int = 2) -> str:
        if not pattern:
            return "ERROR: pattern is required."
        try:
            rx = re.compile(pattern, re.I)
        except re.error:
            rx = re.compile(re.escape(pattern), re.I)
        only = _compile_glob(str(glob)) if glob else None
        context = max(0, min(MAX_CONTEXT, int(context)))
        out: List[str] = []
        shown = total = 0
        for file in self.files():
            if only and not only.match(file):
                continue
            lines = self.lines(file)
            if not lines:
                continue
            hits = [n for n, text in enumerate(lines) if rx.search(text[:MAX_LINE_CHARS])]
            total += len(hits)
            last = -1
            for hit in hits:
                if shown >= MAX_GREP_HITS or sum(map(len, out)) > MAX_READ_CHARS:
                    break
                shown += 1
                first = max(last + 1, hit - context)
                last = max(last, min(len(lines) - 1, hit + context))
                for n in range(first, last + 1):
                    mark = ":" if rx.search(lines[n][:MAX_LINE_CHARS]) else "-"
                    out.append(f"{file}{mark}{n + 1}{mark} {lines[n][:200]}")
        if not out:
            return "No matches."
        if total > shown:
            out.append(f"... {total - shown} more matches not shown; narrow the pattern or glob.")
        return "\n".join(out)

    def read_file(self, path: str = "", start: int = 1, end: int = MAX_READ_LINES) -> str:
        rel = self.resolve(path)
        if not rel:
            return (f"ERROR: cannot read '{path}': not found, outside the repository, ignored, "
                    "or a secret file. Use glob to find visible files.")
        lines = self.lines(rel)
        if lines is None:
            return f"ERROR: '{rel}' is binary, minified or too large to read."
        start = max(1, int(start))
        end = min(len(lines), int(end), start + MAX_READ_LINES - 1)
        if end < start:
            return f"{rel} has {len(lines)} lines."
        shown: List[str] = []
        size = 0
        for n in range(start, end + 1):
            row = f"{n:>5}| {lines[n - 1][:MAX_LINE_CHARS]}"
            size += len(row)
            if shown and size > MAX_READ_CHARS:
                break
            shown.append(row)
        last = start + len(shown) - 1
        self.read_ranges[rel].append((start, last))
        more = f"\n... {len(lines) - last} more lines; read from {last + 1}." if last < len(lines) else ""
        return f"{rel} lines {start}-{last} of {len(lines)}\n" + "\n".join(shown) + more


def _capped(items: List[str], what: str) -> str:
    extra = len(items) - MAX_LISTED
    tail = f"\n... {extra} more {what} not shown; narrow the path or pattern." if extra > 0 else ""
    return "\n".join(items[:MAX_LISTED]) + tail
