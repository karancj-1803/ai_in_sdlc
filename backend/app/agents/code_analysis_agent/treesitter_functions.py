"""Function boundaries for Java, C# and PHP from a real parser (tree-sitter).

The indexer used a regular expression per language, which cannot tell a method from a
statement that looks like one and cannot find where a method ends. tree-sitter reads the
file the way the compiler does, so names and line ranges are exact, and a file with a
syntax error still yields every function it can parse.

`find_functions` returns None when tree-sitter or the grammar is not installed, or the
extension is not supported, so the caller can fall back to its regular expressions.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

# extension -> (grammar module, grammar function, node types that are functions)
GRAMMARS: Dict[str, Tuple[str, str, Tuple[str, ...]]] = {
    ".java": ("tree_sitter_java", "language", ("method_declaration", "constructor_declaration")),
    ".cs": ("tree_sitter_c_sharp", "language",
            ("method_declaration", "constructor_declaration", "destructor_declaration", "local_function_statement")),
    ".php": ("tree_sitter_php", "language_php", ("function_definition", "method_declaration")),
    ".phtml": ("tree_sitter_php", "language_php", ("function_definition", "method_declaration")),
}
_PARSERS: Dict[str, Any] = {}

Function = Tuple[str, int, int, str]  # name, first line, last line (1-based), source text


def _parser(ext: str) -> Optional[Any]:
    if ext in _PARSERS:
        return _PARSERS[ext]
    parser = None
    try:
        import importlib
        from tree_sitter import Language, Parser
        module_name, function_name, _ = GRAMMARS[ext]
        grammar = getattr(importlib.import_module(module_name), function_name)
        parser = Parser(Language(grammar()))
    except Exception:  # noqa: BLE001 - not installed or incompatible: the caller falls back
        parser = None
    _PARSERS[ext] = parser
    return parser


def supported(ext: str) -> bool:
    return ext in GRAMMARS and _parser(ext) is not None


def syntax_error(ext: str, content: str) -> Optional[str]:
    """Check a file's syntax with tree-sitter.

    Returns "ok", or a one-line message naming the first problem and its line, or None when
    tree-sitter cannot be used for this extension. tree-sitter recovers from errors, so it
    marks the broken spot instead of giving up: that spot is what is reported.
    """
    if ext not in GRAMMARS:
        return None
    parser = _parser(ext)
    if parser is None:
        return None
    source = content.encode("utf-8")
    try:
        tree = parser.parse(source)
    except Exception:  # noqa: BLE001
        return None
    if not tree.root_node.has_error:
        return "ok"
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.is_missing:
            return f"missing {node.type!r} (line {node.start_point[0] + 1})"[:200]
        if node.type == "ERROR":
            text = source[node.start_byte:node.end_byte].decode("utf-8", errors="replace").strip().splitlines()
            snippet = (text[0] if text else "")[:40]
            return f"unexpected {snippet!r} (line {node.start_point[0] + 1})"[:200]
        if node.has_error:
            stack.extend(reversed(node.children))
    return "syntax error"


def find_functions(ext: str, content: str) -> Optional[List[Function]]:
    """Every function and method in the file, outermost first; None if tree-sitter cannot be used."""
    if ext not in GRAMMARS:
        return None
    parser = _parser(ext)
    if parser is None:
        return None
    source = content.encode("utf-8")
    try:
        tree = parser.parse(source)
    except Exception:  # noqa: BLE001
        return None
    wanted = set(GRAMMARS[ext][2])
    found: List[Function] = []
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.type in wanted:
            name_node = node.child_by_field_name("name")
            if name_node is not None:
                found.append((
                    source[name_node.start_byte:name_node.end_byte].decode("utf-8", errors="replace"),
                    node.start_point[0] + 1,
                    node.end_point[0] + 1,
                    source[node.start_byte:node.end_byte].decode("utf-8", errors="replace"),
                ))
        stack.extend(reversed(node.children))  # depth first, in source order
    return found
