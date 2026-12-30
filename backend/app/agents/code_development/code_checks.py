"""Structure and syntax checks for patched source files, for the languages code analysis knows.

Two kinds of check, both comparing the patched file with the original so that something
already odd in the file is never blamed on the patch:

* structure: brackets (nesting and balance, ignoring strings, comments and regex literals),
  markup tags (JSX, HTML) and SQL blocks;
* syntax: a real parser where one is available (Python, JSON, XML; JSX, TSX, TypeScript,
  JavaScript, CSS, SCSS and Less through backend/tools; plain SQL through sqlglot; PHP through
  ``php -l``; Java through ``javac``; C#, and PHP or Java without those tools, through
  tree-sitter). A tool that is not installed gives "not checked", never a failure.
"""
from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from typing import Dict, List, Tuple
from app.core.env_config import env_int

TOOL_TIMEOUT_SECONDS = env_int("TOOL_TIMEOUT_SECONDS", 20, 1)
PAIRS = {"{": "}", "[": "]", "(": ")"}
CLOSERS = {closer: opener for opener, closer in PAIRS.items()}
C_PARSERS = {"javascript", "typescript", "java", "csharp", "php", "css"}
HTML_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
# After one of these a quote opens a string even in JSX, where an apostrophe in text does not.
STRING_KEYWORDS = {"return", "from", "case", "typeof", "in", "of", "import", "export", "default", "else", "new",
                   "throw", "yield", "await", "delete", "void", "instanceof", "as", "do"}
REGEX_AFTER_WORDS = {"return", "typeof", "case", "in", "of", "delete", "void", "throw", "new", "else", "do", "yield"}
REGEX_AFTER_CHARS = set("(,=:[!&|?{};+-*%~^")


# ---------------------------------------------------------------------------
# masking: blank strings and comments, keep every offset and newline
# ---------------------------------------------------------------------------
def _prev_significant(out: List[str]) -> Tuple[str, str]:
    """(last non-space character, the word that ends there) of the text scanned so far."""
    i = len(out) - 1
    while i >= 0 and out[i].isspace():
        i -= 1
    if i < 0:
        return "", ""
    char, j = out[i], i
    while j >= 0 and (out[j].isalnum() or out[j] in "_$"):
        j -= 1
    return char, ("".join(out[j + 1:i + 1]) if char.isalnum() or char in "_$" else "")


def _blank(span: str) -> str:
    return "".join(c if c in "\r\n" else " " for c in span)


def _template_end(text: str, start: int) -> Tuple[int, bool]:
    """Scan a template literal from `start`; (index after the stop, whether it stopped at `${`)."""
    j, n = start, len(text)
    while j < n and text[j] != "`":
        if text[j] == "\\":
            j += 1
        elif text[j] == "$" and text[j + 1:j + 2] == "{":
            return j + 2, True
        j += 1
    return min(j + 1, n), False


def mask(text: str, family: str, jsx: bool = False) -> str:
    """The text with string, comment and regex contents replaced by spaces.

    family: "c" (JavaScript, TypeScript, Java, C#, PHP, CSS), "py" (Python) or "sql".
    """
    n, i, depth = len(text), 0, 0
    out: List[str] = []
    template_depths: List[int] = []  # brace depth at which each open `${` of a template literal began

    def skip_to(marker: str, start: int, include: bool = True) -> int:
        j = text.find(marker, start)
        return n if j < 0 else j + (len(marker) if include else 0)

    while i < n:
        ch, two, three = text[i], text[i:i + 2], text[i:i + 3]
        if (family == "c" and two == "//") or (family == "sql" and two == "--") or (family == "py" and ch == "#"):
            j = skip_to("\n", i, include=False)
            out.append(_blank(text[i:j])); i = j; continue
        if family in ("c", "sql") and two == "/*":
            j = skip_to("*/", i + 2)
            out.append(_blank(text[i:j])); i = j; continue
        if (family == "py" and three in ('"""', "'''")) or (family == "c" and three == '"""'):
            j = skip_to(three, i + 3)
            out.append(_blank(text[i:j])); i = j; continue
        if family == "c" and ch == "}" and template_depths and depth == template_depths[-1]:
            template_depths.pop()  # back inside a template literal after its `${ ... }`
            j, again = _template_end(text, i + 1)
            if again:
                template_depths.append(depth)
            out.append(_blank(text[i:j])); i = j; continue
        if family == "c" and ch == "`":
            j, again = _template_end(text, i + 1)
            if again:
                template_depths.append(depth)
            out.append(_blank(text[i:j])); i = j; continue
        if ch in "\"'":
            if jsx and ch == "'":
                char, word = _prev_significant(out)
                if (char.isalnum() or char in "_$") and word not in STRING_KEYWORDS:
                    out.append(ch); i += 1; continue  # an apostrophe in JSX text, not a string
            verbatim = family == "c" and ch == '"' and bool(out) and out[-1] == "@"
            j = i + 1
            while j < n:
                if verbatim and text[j] == '"':
                    if text[j + 1:j + 2] == '"':
                        j += 2; continue
                    break
                if not verbatim and text[j] == "\\" and family != "sql":
                    j += 2; continue
                if text[j] == ch:
                    if family == "sql" and text[j + 1:j + 2] == ch:
                        j += 2; continue
                    break
                if text[j] == "\n" and not verbatim and family != "sql":
                    j -= 1  # a one-line string never runs past its line
                    break
                j += 1
            out.append(_blank(text[i:j + 1])); i = j + 1
            continue
        if family == "c" and ch == "/":
            char, word = _prev_significant(out)
            if (not char or char in REGEX_AFTER_CHARS or word in REGEX_AFTER_WORDS) and not (jsx and char == "<"):
                j, in_class = i + 1, False
                while j < n and text[j] != "\n":
                    if text[j] == "\\":
                        j += 2; continue
                    if text[j] == "[":
                        in_class = True
                    elif text[j] == "]":
                        in_class = False
                    elif text[j] == "/" and not in_class:
                        break
                    j += 1
                if j < n and text[j] == "/":
                    j += 1
                    while j < n and text[j].isalpha():
                        j += 1
                    out.append(_blank(text[i:j])); i = j; continue
        if family == "c":
            depth += (ch == "{") - (ch == "}")
        out.append(ch); i += 1
    return "".join(out)


def bracket_summary(masked: str) -> Dict[str, object]:
    """Net count of each bracket kind, and whether they ever nest wrongly."""
    stack: List[str] = []
    crossed = False
    for ch in masked:
        if ch in PAIRS:
            stack.append(ch)
        elif ch in CLOSERS:
            if stack and stack[-1] == CLOSERS[ch]:
                stack.pop()
            else:
                crossed = True
    return {"net": {o: masked.count(o) - masked.count(c) for o, c in PAIRS.items()}, "crossed": crossed}


# ---------------------------------------------------------------------------
# markup: JSX, HTML
# ---------------------------------------------------------------------------
def jsx_tag_balance(masked: str) -> Counter:
    """Opens minus closes for every JSX element name (fragments are the empty name)."""
    net: Counter = Counter()
    n = len(masked)
    for match in re.finditer(r"<", masked):
        i = match.start()
        closing = masked[i + 1:i + 2] == "/"
        before = masked[:i].rstrip()
        prev = before[-1:] if before else ""
        word = re.search(r"([A-Za-z_$][\w$]*)$", before)
        if not closing and prev and (prev.isalnum() or prev in "_$)]") and not (word and word.group(1) in REGEX_AFTER_WORDS):
            continue  # a comparison or a generic, not a tag
        name_match = re.match(r"[A-Za-z_$][\w$.:-]*|(?=>)", masked[i + 1 + closing:])
        if not name_match:
            continue
        name = name_match.group(0)
        j, braces = i + 1 + closing + len(name), 0
        while j < n and j - i < 4000:
            c = masked[j]
            if c == "{":
                braces += 1
            elif c == "}":
                braces -= 1
            elif c == ">" and braces <= 0 and masked[j - 1:j] != "=":
                break
            elif c == "<" and braces <= 0:
                j = n  # no tag ends here: it was a comparison
                break
            j += 1
        if j >= n or masked[j] != ">":
            continue
        if closing:
            net[name] -= 1
        elif not masked[i:j].rstrip().endswith("/"):
            net[name] += 1
    return net


class _TagCounter(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.net: Counter = Counter()

    def handle_starttag(self, tag, attrs):
        if tag not in HTML_VOID:
            self.net[tag] += 1

    def handle_endtag(self, tag):
        if tag not in HTML_VOID:
            self.net[tag] -= 1


def html_tag_balance(text: str) -> Counter:
    parser = _TagCounter()
    try:
        parser.feed(text)
        parser.close()
    except Exception:  # noqa: BLE001 - a malformed page shows up in the comparison, not as a crash
        pass
    return parser.net


# ---------------------------------------------------------------------------
# SQL blocks
# ---------------------------------------------------------------------------
def sql_block_balance(masked: str) -> Dict[str, int]:
    def count(pattern: str) -> int:
        return len(re.findall(pattern, masked, flags=re.IGNORECASE))
    end_if, end_loop, end_case = count(r"\bEND\s+IF\b"), count(r"\bEND\s+LOOP\b"), count(r"\bEND\s+CASE\b")
    openers = count(r"\bBEGIN\b") + count(r"\bCASE\b") - end_case
    closers = count(r"\bEND\b") - end_if - end_loop
    return {
        "BEGIN/CASE ... END": openers - closers,
        "IF ... END IF": count(r"\bIF\b") - 2 * end_if,
        "LOOP ... END LOOP": count(r"\bLOOP\b") - 2 * end_loop,
    }


# ---------------------------------------------------------------------------
# comparison
# ---------------------------------------------------------------------------
def _family(parser: str) -> str:
    if parser == "python":
        return "py"
    if parser == "sql":
        return "sql"
    return "c" if parser in C_PARSERS else ""


def _counter_warnings(kind: str, before: Counter, after: Counter) -> List[str]:
    out = []
    for name in sorted(set(before) | set(after)):
        if before[name] != after[name]:
            label = f"<{name}>" if name else "fragment <>"
            out.append(f"{kind} balance changed: {label} opens minus closes went from {before[name]} to {after[name]}.")
    return out


def structure_warnings(path: Path, parser: str, original: str, patched: str) -> List[str]:
    """What the patch changed about brackets, tags or blocks, plus a new syntax error, as warnings."""
    warnings: List[str] = []
    suffix = path.suffix.lower()
    family = _family(parser)
    jsx = suffix in (".jsx", ".tsx")

    if family:
        before = bracket_summary(mask(original, family, jsx))
        after = bracket_summary(mask(patched, family, jsx))
        for opener, closer in PAIRS.items():
            if after["net"][opener] != before["net"][opener]:
                warnings.append(f"Bracket balance changed: '{opener}' minus '{closer}' went from "
                                f"{before['net'][opener]} to {after['net'][opener]}.")
        if after["crossed"] and not before["crossed"]:
            warnings.append("Brackets no longer nest correctly: a closing bracket does not match the one opened.")

    if suffix in (".jsx", ".tsx", ".js"):
        warnings += _counter_warnings("Tag", jsx_tag_balance(mask(original, "c", jsx)),
                                      jsx_tag_balance(mask(patched, "c", jsx)))
    elif suffix in (".html", ".htm"):
        warnings += _counter_warnings("Tag", html_tag_balance(original), html_tag_balance(patched))
    elif parser == "sql":
        before_blocks = sql_block_balance(mask(original, "sql"))
        after_blocks = sql_block_balance(mask(patched, "sql"))
        warnings += [f"Block balance changed: {name} went from {before_blocks[name]} to {after_blocks[name]}."
                     for name in before_blocks if before_blocks[name] != after_blocks[name]]

    status_after = syntax_status(path, patched)
    if status_after not in ("ok", "not checked") and syntax_status(path, original) == "ok":
        warnings.append(f"The patched file no longer parses: {status_after}")
    return warnings


# ---------------------------------------------------------------------------
# syntax: real parsers
# ---------------------------------------------------------------------------
def _run(command: List[str], cwd: str) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True, timeout=TOOL_TIMEOUT_SECONDS, cwd=cwd)


def _last_error(stderr: str) -> str:
    lines = [line.strip() for line in stderr.strip().splitlines()]
    errors = [line for line in lines if "Error" in line]
    return (errors or lines or ["syntax error"])[-1][:200]


TOOLS_DIR = Path(__file__).resolve().parents[3] / "tools"
OXC_LANGUAGES = {".jsx": "jsx", ".tsx": "tsx", ".ts": "ts", ".mts": "ts", ".cts": "ts",
                 ".js": "jsx", ".mjs": "jsx", ".cjs": "jsx"}  # a .js file may hold JSX, which is a superset
CSS_LANGUAGES = {".css": "css", ".scss": "scss", ".less": "less"}
TOOL_LANGUAGES = {**OXC_LANGUAGES, **CSS_LANGUAGES}


def _tool_check(text: str, suffix: str):
    """JSX, TSX, TypeScript, JavaScript (oxc) and CSS, SCSS, Less (postcss) through backend/tools.

    None when Node or the package for that language is not installed.
    """
    node = shutil.which("node")
    package = "postcss" if suffix in CSS_LANGUAGES else "rolldown"
    if not node or not (TOOLS_DIR / "node_modules" / package).is_dir():
        return None
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / ("source" + suffix)
        source.write_text(text, encoding="utf-8")
        done = _run([node, str(TOOLS_DIR / "syntax_check.mjs"), TOOL_LANGUAGES[suffix], str(source)], str(TOOLS_DIR))
    if not done.returncode:
        return "ok"
    message = (done.stdout.strip().splitlines() or [""])[0]
    return message[:200] if message else None  # no message: the helper itself failed, so do not judge the file


def _node_check(text: str, suffix: str, typescript: bool) -> str:
    node = shutil.which("node")
    if not node:
        return "not checked"
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / ("source" + suffix)
        source.write_text(text, encoding="utf-8")
        if typescript:
            target = Path(folder) / "stripped.mjs"
            strip = ("const m=require('node:module'),fs=require('fs');"
                     "fs.writeFileSync(process.argv[2],m.stripTypeScriptTypes(fs.readFileSync(process.argv[1],'utf8')))")
            done = _run([node, "-e", strip, str(source), str(target)], folder)
            if done.returncode:
                # TypeScript Node cannot strip (enums, decorators, old Node) is not judged.
                return "not checked" if re.search(r"ERR_UNSUPPORTED_TYPESCRIPT_SYNTAX|stripTypeScriptTypes is not a function",
                                                  done.stderr) else _last_error(done.stderr)
        elif suffix == ".js":
            # A .js file may be a module or CommonJS: judge it as the kind it looks like.
            commonjs = re.search(r"^\s*(?:const|let|var)\s.*=\s*require\(|module\.exports|^\s*require\(", text, re.M)
            target = Path(folder) / ("source.cjs" if commonjs else "source.mjs")
            target.write_text(text, encoding="utf-8")
        else:
            target = source
        done = _run([node, "--check", str(target)], folder)
    return "ok" if not done.returncode else _last_error(done.stderr)


def _java_check(path: Path, text: str) -> str:
    javac = shutil.which("javac")
    if not javac:
        return "not checked"
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / path.name).write_text(text, encoding="utf-8")
        done = _run([javac, "-proc:none", "-d", folder, path.name], folder)
    if not done.returncode:
        return "ok"
    syntax = re.compile(r"error: (?:.*expected|illegal start|unclosed|not a statement|reached end of file|"
                        r"orphaned|unterminated|malformed|invalid method declaration)")
    for line in done.stderr.splitlines():
        if syntax.search(line):
            return line.split("error:", 1)[1].strip()[:200]
    return "not checked"  # only missing types or symbols: this file alone cannot be compiled


SQL_DIALECTS = (None, "postgres", "mysql", "tsql", "oracle", "sqlite")


def _sql_check(text: str):
    """Plain SQL through sqlglot. A file is fine if any common dialect reads it (TOP is T-SQL only,
    for example). None when sqlglot is not installed."""
    try:
        import sqlglot
        from sqlglot.errors import SqlglotError
    except ImportError:
        return None
    first_error = ""
    for dialect in SQL_DIALECTS:
        try:
            sqlglot.parse(text, read=dialect)
            return "ok"
        except SqlglotError as exc:
            first_error = first_error or re.sub(r"\x1b\[[0-9;]*m", "", str(exc)).strip().splitlines()[0][:200]
    return first_error or "syntax error"


def _treesitter_check(suffix: str, text: str) -> str:
    """C#, PHP and Java through tree-sitter; "not checked" when it or the grammar is not installed."""
    try:
        from app.agents.code_analysis_agent.treesitter_functions import syntax_error
    except Exception:  # noqa: BLE001
        return "not checked"
    result = syntax_error(suffix, text)
    return "not checked" if result is None else result


def _php_check(text: str) -> str:
    php = shutil.which("php")
    if not php:
        return "not checked"
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "check.php"
        source.write_text(text, encoding="utf-8")
        done = _run([php, "-l", str(source)], folder)
    return "ok" if not done.returncode else ((done.stdout + done.stderr).strip().splitlines() or ["syntax error"])[0][:200]


def syntax_status(path: Path, text: str) -> str:
    """'ok', 'not checked', or the parser's error message."""
    suffix = path.suffix.lower()
    try:
        if suffix in (".py", ".pyw"):
            ast.parse(text)
        elif suffix == ".json":
            json.loads(text)
        elif suffix in (".xml", ".xsd", ".xsl", ".xslt", ".config"):
            ET.fromstring(text.encode("utf-8"))
        elif suffix in TOOL_LANGUAGES:
            checked = _tool_check(text, suffix)
            if checked is not None:
                return checked
            # backend/tools is not installed: fall back to Node itself, which cannot read JSX, TSX or CSS.
            if suffix in CSS_LANGUAGES or suffix in (".jsx", ".tsx"):
                return "not checked"
            return _node_check(text, suffix, typescript=suffix in (".ts", ".mts", ".cts"))
        elif suffix == ".java":
            checked = _java_check(path, text)  # the compiler when there is one, else tree-sitter
            return _treesitter_check(suffix, text) if checked == "not checked" else checked
        elif suffix == ".cs":
            return _treesitter_check(suffix, text)
        elif suffix == ".sql":  # PL/SQL files (.pks, .pkb, ...) have procedural code sqlglot cannot read
            checked = _sql_check(text)
            return "not checked" if checked is None else checked
        elif suffix in (".php", ".phtml"):
            checked = _php_check(text)  # php -l when installed, else tree-sitter
            return _treesitter_check(suffix, text) if checked == "not checked" else checked
        else:
            return "not checked"
    except (SyntaxError, ValueError, ET.ParseError) as exc:
        return str(exc)[:200]
    except (OSError, subprocess.TimeoutExpired):
        return "not checked"
    return "ok"
