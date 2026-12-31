"""Checks a proposed fix against the real files before anyone relies on it.

A fix is {file, start_line, end_line, old_code, new_code, why}. It is valid when
the old code is found exactly once inside the cited lines, the new code differs
from it, the lines were read by the agent, and the patched file still parses (for
languages that can be checked here). Nothing is written to the repository: the
patched text only exists in memory or in a temporary file.
"""
from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .indexer import CODE_KEYWORDS
from .repo_tools import RepoTools
from app.core.env_config import env_int

NODE_TIMEOUT_SECONDS = env_int("NODE_TIMEOUT_SECONDS", 10, 1)
MAX_WARNED_CALLS = 10
_CALL_RE = re.compile(r"(?<![\w.$])([A-Za-z_][\w$]*)\s*\(")
_DEFINES_RE = re.compile(r"\b(?:def|function|class|sub|fn|func)\s+$", re.I)


def _key(lines: List[str]) -> List[str]:
    return [line.rstrip() for line in lines]


def _syntax(path: str, text: str) -> str:
    """'ok', 'not checked', or an error message."""
    suffix = Path(path).suffix.lower()
    try:
        if suffix in (".py", ".pyw"):
            ast.parse(text)
        elif suffix == ".json":
            json.loads(text)
        elif suffix in (".js", ".mjs", ".cjs"):
            node = shutil.which("node")
            if not node:
                return "not checked"
            with tempfile.TemporaryDirectory() as folder:
                target = Path(folder) / ("check" + suffix)
                target.write_text(text, encoding="utf-8")
                done = subprocess.run([node, "--check", str(target)], capture_output=True, text=True,
                                      timeout=NODE_TIMEOUT_SECONDS)  # parses only, never runs the code
            if done.returncode:
                return (done.stderr.strip().splitlines() or ["syntax error"])[-1][:200]
        else:
            return "not checked"
    except (SyntaxError, ValueError) as exc:
        return str(exc)[:200]
    except (OSError, subprocess.TimeoutExpired):
        return "not checked"
    return "ok"


def _new_calls(old: str, new: str) -> List[str]:
    """Names that look like project functions and are called only in the new code."""
    def called(code: str) -> List[str]:
        return [m.group(1) for m in _CALL_RE.finditer(code)
                if not _DEFINES_RE.search(code[:m.start()][-12:])]
    before = set(called(old))
    names = [n for n in dict.fromkeys(called(new))
             if n not in before and n.lower() not in CODE_KEYWORDS
             and len(n) > 3 and (n != n.lower() or "_" in n)]
    return names[:MAX_WARNED_CALLS]


def _defined_somewhere(tools: RepoTools, names: List[str]) -> set:
    found: set = set()
    pattern = re.compile(r"\b(" + "|".join(map(re.escape, names)) + r")\b")
    for file in tools.files():
        lines = tools.lines(file)
        if lines:
            found.update(m.group(1) for line in lines for m in pattern.finditer(line))
        if len(found) == len(names):
            break
    return found


def check_fix(tools: RepoTools, fix: Dict[str, Any], require_read: bool = True) -> Tuple[Dict[str, Any], List[str]]:
    """Returns (fix with recomputed lines and check results, problems). No problems = valid."""
    out = {k: fix.get(k, "") for k in ("file", "start_line", "end_line", "old_code", "new_code", "why")}
    rel = tools.resolve(str(fix.get("file") or ""))
    if not rel:
        return out, [f"file '{fix.get('file')}' not found, or it is hidden (ignored or a secret)."]
    out["file"] = rel
    lines = tools.lines(rel)
    if lines is None:
        return out, [f"{rel}: binary, minified or too large to check."]
    old, new = str(fix.get("old_code") or ""), str(fix.get("new_code") or "")
    if not old.strip():
        return out, [f"{rel}: old_code is empty."]
    if _key(new.splitlines()) == _key(old.splitlines()) or re.sub(r"\s+", "", new) == re.sub(r"\s+", "", old):
        return out, [f"{rel}: new_code changes nothing."]

    try:
        start = max(1, int(fix.get("start_line") or 1))
        end = min(len(lines), max(start, int(fix.get("end_line") or start)))
    except (TypeError, ValueError):
        return out, [f"{rel}: start_line and end_line must be numbers."]
    wanted = _key(old.splitlines())
    window = _key(lines[start - 1:end])
    at = [i for i in range(len(window) - len(wanted) + 1) if window[i:i + len(wanted)] == wanted]
    if not at:  # the range often ends early: a block that starts inside it may run past its end
        window = _key(lines[start - 1:end + len(wanted) - 1])
        at = [i for i in range(len(window) - len(wanted) + 1) if window[i:i + len(wanted)] == wanted]
    if not at:
        return out, [f"{rel}: old_code not found in lines {start}-{end}. "
                     "Copy it exactly from read_file output, without line numbers."]
    if len(at) > 1:
        return out, [f"{rel}: old_code matches more than once in lines {start}-{end}; include more surrounding lines."]
    first = start + at[0]
    last = first + len(wanted) - 1
    out["start_line"], out["end_line"] = first, last
    if require_read and not tools.covers_direct_read(rel, first, last):
        return out, [f"{rel}: lines {first}-{last} were not read; read them with read_file before proposing a change."]

    patched = lines[:first - 1] + new.splitlines() + lines[last:]
    status = _syntax(rel, "\n".join(patched) + "\n")
    if status not in ("ok", "not checked") and _syntax(rel, "\n".join(lines) + "\n") == "ok":
        return out, [f"{rel}: the patched file has a syntax error: {status}"]
    out["syntax"] = "ok" if status == "ok" else "not checked"

    names = _new_calls(old, new)
    known = _defined_somewhere(tools, names) if names else set()
    out["warnings"] = [f"new_code calls {n}(), which is not defined anywhere in the repository (it may be a built-in)."
                       for n in names if n not in known]
    return out, []


def _once_per_place(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One edit per (file, start_line, end_line); the first one wins.

    Each fix is checked alone, so the model listing the same edit twice passes the check twice.
    Two edits to the very same lines cannot both be applied, so a repeat is only noise.
    """
    seen: set = set()
    out: List[Dict[str, Any]] = []
    for item in items:
        place = (item.get("file"), item.get("start_line"), item.get("end_line"))
        if place not in seen:
            seen.add(place)
            out.append(item)
    return out


def check_fixes(tools: RepoTools, fixes: List[Dict[str, Any]], require_read: bool = True):
    """(valid fixes with recomputed lines, problems for the rest). Each place appears once."""
    valid: List[Dict[str, Any]] = []
    problems: List[str] = []
    for item in fixes or []:
        checked, errors = check_fix(tools, item if isinstance(item, dict) else {}, require_read)
        if errors:
            problems.extend(errors)
        else:
            valid.append(checked)
    return _once_per_place(valid), problems


def rejected_places(tools: RepoTools, fixes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Where the edits that failed their check were aimed.

    The edit itself cannot be trusted, but the place still has to be looked at: dropping it
    would turn a fix for several places into a fix for some of them, with nothing to show it.
    An edit that changes nothing, or names no readable file, marks no place.
    """
    places: List[Dict[str, Any]] = []
    for item in fixes or []:
        if not isinstance(item, dict):
            continue
        errors = check_fix(tools, item)[1]
        if not errors or any("changes nothing" in error for error in errors):
            continue
        rel = tools.resolve(str(item.get("file") or ""))
        lines = tools.lines(rel) if rel else None
        if not lines:
            continue
        try:
            start = min(len(lines), max(1, int(item.get("start_line") or 1)))
            end = min(len(lines), max(start, int(item.get("end_line") or start)))
        except (TypeError, ValueError):
            start = end = 1
        places.append({"file": rel, "start_line": start, "end_line": end, "why": str(item.get("why") or ""),
                       "new_code": str(item.get("new_code") or ""), "problem": errors[0]})
    return _once_per_place(places)


def merge_fixes(tools: RepoTools, earlier: List[Dict[str, Any]],
                later: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The resubmitted fixes plus the ones from the first try that the resubmission did not replace.

    The model is told its good fixes are kept, so it may send only the corrected ones.
    """
    merged = list(later or [])
    for item in earlier or []:
        file = tools.resolve(str(item.get("file") or ""))
        same_file = [f for f in later or [] if tools.resolve(str(f.get("file") or "")) == file]
        if not same_file:
            merged.append(item)
            continue
        checked, errors = check_fix(tools, item)
        if not errors and all(int(f.get("end_line") or 0) < checked["start_line"]
                              or int(f.get("start_line") or 0) > checked["end_line"] for f in same_file):
            merged.append(item)
    return merged


def verify_fix(root, fix: Dict[str, Any]) -> List[str]:
    """Problems with one fix against the repository at root; empty means valid."""
    return check_fix(RepoTools(root), fix, require_read=False)[1]
