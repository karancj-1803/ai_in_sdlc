"""Loading source files and finding the block of code a change belongs to."""

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.agents.code_analysis_agent.indexer import RepositoryIndexer
from app.agents.code_analysis_agent.language_registry import detect_language
from app.agents.code_development.constants import (
    BRACE_BLOCK_START,
    BRACE_PARSERS,
    CONTEXT_BUFFER,
    PROMPT_CONTEXT_LINES,
    PY_BLOCK_START,
    VB_BLOCK_END,
    VB_BLOCK_START,
    VB_PARSERS,
)


class SourceFileMixin:
    def load_file(self, repo_root: str, likely_file: Dict[str, Any]) -> Path:
        if not isinstance(likely_file, dict):
            raise ValueError("Likely file entry must be an object.")

        file_name = likely_file.get("file")
        if not isinstance(file_name, str) or not file_name.strip():
            raise ValueError("Likely file entry requires a non-empty file path.")

        if not isinstance(repo_root, str) or not repo_root.strip():
            raise ValueError("Repository root is required.")

        repo_path = Path(repo_root).expanduser().resolve()
        if not repo_path.exists() or not repo_path.is_dir():
            raise ValueError(f"Repository root not found or not a directory: {repo_path}")

        candidate = Path(file_name.strip())
        target_path = candidate.resolve() if candidate.is_absolute() else (repo_path / candidate).resolve()

        if not target_path.is_relative_to(repo_path):
            raise ValueError(f"Target file is outside the repository: {target_path}")
        if not target_path.exists() or not target_path.is_file():
            raise FileNotFoundError(f"Target file not found: {target_path}")
        return target_path

    def _read_text_with_encoding(self, path: Path) -> Tuple[str, str]:
        raw = path.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            return raw.decode("utf-8-sig", errors="strict"), "utf-8-sig"

        encodings = ["utf-8", "cp1252", "latin-1"]
        for encoding in encodings:
            try:
                return raw.decode(encoding, errors="strict"), encoding
            except UnicodeDecodeError:
                continue
        raise UnicodeDecodeError("utf-8", b"", 0, 1, f"Unable to decode file: {path}")

    def load_file_lines(self, path: Path) -> List[str]:
        text, _ = self._read_text_with_encoding(path)
        return text.splitlines()

    def parse_line_range(self, line_range: str) -> Tuple[int, int]:
        cleaned = line_range.strip()
        if not cleaned:
            raise ValueError("line_range is empty.")

        match = re.search(r"(\d+)\s*[-–]\s*(\d+)", cleaned)
        if match:
            start, end = int(match.group(1)), int(match.group(2))
            if start < 1 or end < start:
                raise ValueError(f"Invalid line_range: {line_range}")
            return start, end

        single_match = re.fullmatch(r"\s*(\d+)\s*", cleaned)
        if single_match:
            value = int(single_match.group(1))
            if value < 1:
                raise ValueError(f"Invalid line_range: {line_range}")
            return value, value

        raise ValueError(f"Invalid line_range format: {line_range}")

    def extract_context(self, lines: List[str], start_line: int, end_line: int, buffer: int = CONTEXT_BUFFER) -> List[str]:
        start_idx = max(0, start_line - 1 - buffer)
        end_idx = min(len(lines), end_line + buffer)
        return lines[start_idx:end_idx]

    def language_of(self, path: Any) -> Any:
        """The code analysis language spec for a file, chosen by its extension."""
        return detect_language(Path(str(path)).suffix)

    def _enclosing_block(self, lines: List[str], start_line: int, end_line: int, language: Any) -> Optional[List[str]]:
        """The function/class that contains the range, for Python (indentation) and brace languages."""
        first, last = start_line - 1, min(end_line, len(lines)) - 1
        if first < 0 or first >= len(lines):
            return None

        if language.parser == "python":
            for idx in range(first, -1, -1):
                if PY_BLOCK_START.match(lines[idx]):
                    indent = len(lines[idx]) - len(lines[idx].lstrip())
                    end = idx
                    for j in range(idx + 1, len(lines)):
                        if lines[j].strip() and len(lines[j]) - len(lines[j].lstrip()) <= indent:
                            break
                        if lines[j].strip():
                            end = j  # trailing blank lines are not part of the block
                    if end >= last:
                        return lines[idx:end + 1]
            return None

        if language.parser in BRACE_PARSERS:
            for idx in range(first, max(-1, first - 2 * CONTEXT_BUFFER), -1):
                if not BRACE_BLOCK_START.match(lines[idx]):
                    continue
                depth, opened = 0, False
                for j in range(idx, len(lines)):
                    depth += lines[j].count("{") - lines[j].count("}")
                    opened = opened or "{" in lines[j]
                    if opened and depth <= 0:
                        if j >= last:
                            return lines[idx:j + 1]
                        break  # this block ends before the range does: look for an outer one
            return None
        return None

    def function_ranges(self, repo_root: str, path: Path) -> List[Tuple[int, int]]:
        """(first line, last line) of every function in a file, from the code analysis indexer.

        It is the indexer code analysis itself uses, so the boundaries agree with what it reported.
        """
        try:
            indexer = RepositoryIndexer(repo_root)
            resolved = Path(path).resolve()
            indexer._process(resolved)
            rel = resolved.relative_to(indexer.repo_root).as_posix()
            return [(int(f["start_line"]), int(f["end_line"])) for f in indexer.function_index.values() if f["file"] == rel]
        except Exception:  # noqa: BLE001 - the heuristics below are the fallback
            return []

    def expand_to_function(self, lines: List[str], start_line: int, end_line: int, language: Any = None,
                           ranges: Optional[List[Tuple[int, int]]] = None) -> List[str]:
        start_idx = max(0, start_line - 1 - CONTEXT_BUFFER)
        end_idx = min(len(lines), end_line + CONTEXT_BUFFER)

        containing = [(a, b) for a, b in (ranges or []) if a <= start_line and b >= end_line and b - a < 2000]
        if containing:
            a, b = min(containing, key=lambda r: r[1] - r[0])  # the innermost function
            return lines[a - 1:b]

        if language is not None and language.parser not in VB_PARSERS:
            # Other languages: find the enclosing block, else fall back to the plain window.
            return self._enclosing_block(lines, start_line, end_line, language) or lines[start_idx:end_idx]

        # The nearest opening above the lines, unless a function closes in between.
        first = min(start_line, len(lines)) - 1
        for idx in range(first, -1, -1):
            if idx < first and VB_BLOCK_END.match(lines[idx]):
                break
            if not VB_BLOCK_START.match(lines[idx]):
                continue
            for close in range(idx + 1, len(lines)):
                if VB_BLOCK_END.match(lines[close]):
                    if close >= end_line - 1:
                        return lines[idx:close + 1]
                    break
            break

        return lines[start_idx:end_idx]

    def _windows(self, lines: List[str], spans: List[Tuple[int, int]]) -> List[str]:
        """The code around every span, overlapping windows merged, a marker between separate ones."""
        merged: List[List[int]] = []
        for start, end in sorted(spans):
            first, last = max(1, start - PROMPT_CONTEXT_LINES), min(len(lines), end + PROMPT_CONTEXT_LINES)
            if merged and first <= merged[-1][1] + 1:
                merged[-1][1] = max(merged[-1][1], last)
            else:
                merged.append([first, last])
        out: List[str] = []
        for first, last in merged:
            if out:
                out.append(f"--- lines {first}-{last} ---")
            out += lines[first - 1:last]
        return out

    def _normalize_newlines(self, text: str) -> str:
        return text.replace("\r\n", "\n").replace("\r", "\n")

    def _restore_newlines(self, text: str, newline: str) -> str:
        if newline == "\r\n":
            return text.replace("\r\n", "\n").replace("\n", "\r\n")
        return text.replace("\r\n", "\n").replace("\r", "\n")

    def _get_newline_style(self, text: str) -> str:
        return "\r\n" if "\r\n" in text else "\n"

    def _find_flexible_match(self, file_text: str, old_code: str) -> Tuple[int, int, int]:
        normalized_file = self._normalize_newlines(file_text)
        normalized_old = self._normalize_newlines(old_code)

        if not normalized_old.strip():
            return -1, -1, 0

        exact_start = normalized_file.find(normalized_old)
        if exact_start >= 0:
            exact_end = exact_start + len(normalized_old)
            if normalized_file.find(normalized_old, exact_start + 1) >= 0:
                return exact_start, exact_end, 2
            return exact_start, exact_end, 1

        file_lines = normalized_file.splitlines()
        old_lines = [line.strip() for line in normalized_old.splitlines() if line.strip()]
        if not old_lines:
            return -1, -1, 0

        normalized_old_lines = [" ".join(line.split()) for line in old_lines]
        matches: List[Tuple[int, int]] = []

        for start in range(len(file_lines)):
            candidate_lines: List[str] = []
            candidate_positions: List[int] = []
            for line_index in range(start, len(file_lines)):
                line = file_lines[line_index]
                if not line.strip():
                    continue
                candidate_lines.append(" ".join(line.strip().split()))
                candidate_positions.append(line_index)
                if len(candidate_lines) == len(normalized_old_lines):
                    if candidate_lines == normalized_old_lines:
                        matches.append((candidate_positions[0], candidate_positions[-1]))
                    break

        if len(matches) == 1:
            line_start, line_end = matches[0]
            line_offsets: List[int] = []
            cursor = 0
            for line in file_lines:
                line_offsets.append(cursor)
                cursor += len(line) + 1

            start = line_offsets[line_start]
            end = line_offsets[line_end] + len(file_lines[line_end])
            return start, end, 1

        compact_old = "".join(normalized_old.split())
        compact_chars: List[str] = []
        compact_positions: List[int] = []

        for original_index, char in enumerate(normalized_file):
            if char.isspace():
                continue
            compact_chars.append(char)
            compact_positions.append(original_index)

        compact_file = "".join(compact_chars)
        compact_matches: List[int] = []
        search_from = 0

        while True:
            compact_start = compact_file.find(compact_old, search_from)
            if compact_start < 0:
                break
            compact_matches.append(compact_start)
            search_from = compact_start + 1

        if len(compact_matches) != 1:
            return -1, -1, len(compact_matches)

        compact_start = compact_matches[0]
        compact_end = compact_start + len(compact_old) - 1
        if compact_end >= len(compact_positions):
            return -1, -1, 0

        return compact_positions[compact_start], compact_positions[compact_end] + 1, 1
