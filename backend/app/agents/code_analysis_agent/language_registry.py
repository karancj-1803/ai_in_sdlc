"""Central language and source-extension registry for code analysis."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LanguageSpec:
    name: str
    extensions: tuple[str, ...]
    parser: str = "generic"


LANGUAGE_SPECS = (
    LanguageSpec("classic-asp", (".asp",), "asp"),
    LanguageSpec("vbscript", (".inc", ".vbs", ".bas", ".cls", ".asa", ".global"), "vb"),
    LanguageSpec("javascript", (".js", ".mjs", ".cjs", ".jsx"), "javascript"),
    LanguageSpec("typescript", (".ts", ".tsx"), "typescript"),
    LanguageSpec("java", (".java",), "java"),
    LanguageSpec("csharp", (".cs", ".cshtml"), "csharp"),
    LanguageSpec("php", (".php", ".phtml"), "php"),
    LanguageSpec("jsp", (".jsp", ".jspf", ".jspx"), "java"),
    LanguageSpec("aspnet", (".aspx", ".ascx", ".asax", ".ashx", ".asmx", ".master"), "csharp"),
    LanguageSpec("vbnet", (".vb", ".vbhtml"), "vbnet"),
    LanguageSpec("plsql", (".pks", ".pkb", ".pls", ".plb", ".pck", ".prc", ".fnc", ".trg"), "sql"),
    LanguageSpec("python", (".py", ".pyw"), "python"),
    LanguageSpec("sql", (".sql",), "sql"),
    LanguageSpec("html", (".html", ".htm"), "html"),
    LanguageSpec("css", (".css", ".scss", ".sass", ".less"), "css"),
    LanguageSpec("xml", (".xml", ".xsd", ".xsl", ".xslt", ".config"), "xml"),
)

EXTENSION_TO_SPEC = {
    ext: spec
    for spec in LANGUAGE_SPECS
    for ext in spec.extensions
}

SKIP_DIRS = {
    # "packages" is not listed: monorepos keep their source there.
    ".git", ".svn", ".hg", "node_modules", "vendor", "bin", "obj",
    "target", "build", "dist", "out", "coverage", ".venv", "venv", "__pycache__",
}

TEXT_EXTENSIONS = frozenset(EXTENSION_TO_SPEC)


def detect_language(ext: str) -> LanguageSpec:
    ext = ext.lower() if ext.startswith(".") else f".{ext.lower()}"
    return EXTENSION_TO_SPEC.get(ext, LanguageSpec("unknown", (ext,), "generic"))
