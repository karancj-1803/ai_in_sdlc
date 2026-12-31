"""Ticket comments for patched lines, only where a comment is certainly a comment.

A marker is a convenience, a broken file is not: for a file type, or a place in a file, that
is not known to take a comment (JSON, markup inside JSX or a server page, a multi-line string,
a continued line) no marker is offered.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional, Tuple

from app.agents.code_development.code_checks import jsx_tag_balance, mask

SLASH, HASH, DASH, QUOTE = ("//", ""), ("#", ""), ("--", ""), ("'", "")
BLOCK, MARKUP = ("/*", "*/"), ("<!--", "-->")

SCRIPT_SUFFIXES = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}
# suffix -> (comment, mask family used to tell code from strings and comments)
CODE_STYLES = {
    **{s: (SLASH, "c") for s in SCRIPT_SUFFIXES | {".java", ".cs", ".scss", ".less"}},
    ".css": (BLOCK, "c"),
    **{s: (HASH, "py") for s in (".py", ".pyw", ".sh", ".yml", ".yaml", ".rb", ".toml")},
    **{s: (DASH, "sql") for s in (".sql", ".pks", ".pkb", ".pls", ".plb", ".pck", ".prc", ".fnc", ".trg")},
    **{s: (QUOTE, "") for s in (".vbs", ".bas", ".cls", ".vb")},
}
MARKUP_SUFFIXES = {".html", ".htm", ".xhtml", ".xml", ".xsd", ".xsl", ".xslt", ".config"}
# Server pages: a comment is only safe inside a server code block, not in the page around it.
ASP_SUFFIXES = {".asp", ".inc", ".asa"}
JSP_SUFFIXES = {".jsp", ".jspf"}
PHP_SUFFIXES = {".php", ".phtml"}
RAW_TEXT_TAGS = ("script", "style", "textarea", "pre", "title")
YAML_BLOCK_SCALAR = re.compile(r"(?:^|[:\-])[ \t]*[|>][+\-]?\d*[ \t]*(?:#.*)?$", re.M)


def _in_code(text: str, point: int, family: str, jsx: bool = False) -> bool:
    """True when `point` is not inside a string, template or comment."""
    return mask(text[:point] + "\x01" + text[point:], family, jsx)[point] == "\x01"


def _in_jsx(text: str, point: int) -> bool:
    """True inside a JSX element or tag, where `//` would be shown on the page or break the tag."""
    before = mask(text[:point], "c", True)
    balance = jsx_tag_balance(before)
    return any(count > 0 for count in balance.values()) or jsx_tag_balance(before + "\x01>") != balance


def _in_markup_text(text: str, point: int) -> bool:
    """True where `<!-- -->` is a comment: not in a tag, comment, CDATA, or raw-text element."""
    before = text[:point].lower()
    if point == 0 and text.startswith("<?xml"):
        return False
    if before.rfind("<!--") > before.rfind("-->") or before.rfind("<![cdata[") > before.rfind("]]>"):
        return False
    if any(len(re.findall(rf"<{tag}\b", before)) > before.count(f"</{tag}") for tag in RAW_TEXT_TAGS):
        return False
    return before.rfind("<") <= before.rfind(">")


def _server_block(text: str, point: int, suffix: str) -> Optional[int]:
    """Where the server code block that holds `point` starts, or None when it is in the page."""
    before = text[:point]
    opener, closer = ("<?", "?>") if suffix in PHP_SUFFIXES else ("<%", "%>")
    start = before.rfind(opener)
    if start > before.rfind(closer) and before[start + 2:start + 3] not in ("@", "=", "!", "-", "x"):
        return start + 2
    if suffix == ".asa":
        script = list(re.finditer(r"<script\b[^>]*runat\s*=\s*[\"']?server[^>]*>", before, re.I))
        if script and script[-1].end() > before.lower().rfind("</script"):
            return script[-1].end()
    return None


def _continued(text: str, end: int, vb: bool) -> bool:
    """True when the line that ends at `end` carries on to the next one."""
    line = text[text.rfind("\n", 0, end) + 1:end].rstrip()
    return line.endswith(" _") if vb else line.endswith("\\")


def _comment_for(suffix: str, text: str, points: Tuple[int, ...],
                 line_ends: Tuple[int, ...]) -> Optional[Tuple[str, str]]:
    """The comment syntax that is safe at every one of `points`, or None.

    `line_ends` are the ends of the lines that a comment would be put after.
    """
    if suffix in MARKUP_SUFFIXES:
        return MARKUP if all(_in_markup_text(text, p) for p in points) else None

    if suffix in ASP_SUFFIXES | JSP_SUFFIXES | PHP_SUFFIXES:
        blocks = [_server_block(text, p, suffix) for p in points]
        if blocks[0] is None or len(set(blocks)) != 1:
            return None
        if suffix in ASP_SUFFIXES:
            return None if any(_continued(text, e, vb=True) for e in line_ends) else QUOTE
        if "<<<" in text:  # PHP heredocs are not tracked
            return None
        code, offset = text[blocks[0]:], blocks[0]
        return SLASH if all(_in_code(code, p - offset, "c") for p in points) else None

    if suffix not in CODE_STYLES:
        return None
    style, family = CODE_STYLES[suffix]
    if suffix in (".yml", ".yaml") and YAML_BLOCK_SCALAR.search(text):
        return None
    if suffix == ".sh" and "<<" in text:
        return None
    if any(_continued(text, e, vb=style == QUOTE) for e in line_ends):
        return None
    if family and not all(_in_code(text, p, family, suffix in (".jsx", ".tsx", ".js")) for p in points):
        return None
    if suffix in SCRIPT_SUFFIXES and any(_in_jsx(text, p) for p in points):
        return None
    return style


def ticket_markers(path: Path, patched: str, start: int, stop: int, ticket: str,
                   multiline: bool, indent: str) -> Optional[Tuple[str, str]]:
    """(text to put before, text to put after) the patched lines `patched[start:stop]`, or None.

    `start` is the beginning of the first patched line, `stop` the end of the last one.
    """
    points = (start, stop) if multiline else (stop,)
    line_ends = (max(start - 1, 0), stop) if multiline else (stop,)
    style = _comment_for(path.suffix.lower(), patched, points, line_ends)
    if style is None:
        return None

    def comment(word: str) -> str:
        opener, closer = style
        return f"{opener} {ticket} {word}" + (f" {closer}" if closer else "")

    if multiline:
        return f"{indent}{comment('starts')}\n", f"\n{indent}{comment('ends')}"
    return "", ("  " if style == HASH else " ") + comment("fix")
