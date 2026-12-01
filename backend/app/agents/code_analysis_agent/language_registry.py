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
    LanguageSpec("vbscript", (".inc", ".vbs", ".bas", ".cls"), "vb"),
    LanguageSpec("javascript", (".js", ".mjs", ".cjs"), "javascript"),
    LanguageSpec("typescript", (".ts", ".tsx", ".jsx"), "typescript"),
    LanguageSpec("python", (".py", ".pyw", ".pyi"), "python"),
    LanguageSpec("java", (".java",), "java"),
    LanguageSpec("csharp", (".cs",), "csharp"),
    LanguageSpec("cpp", (".c", ".h", ".ccr", ".cpp", ".cxx", ".hpp", ".hxx"), "c-family"),
    LanguageSpec("go", (".go",), "go"),
    LanguageSpec("rust", (".rs",), "rust"),
    LanguageSpec("php", (".php", ".phtml"), "php"),
    LanguageSpec("ruby", (".rb", ".rake"), "ruby"),
    LanguageSpec("kotlin", (".kt", ".kts"), "kotlin"),
    LanguageSpec("swift", (".swift",), "swift"),
    LanguageSpec("scala", (".scala",), "scala"),
    LanguageSpec("dart", (".dart",), "dart"),
    LanguageSpec("r", (".r",), "r"),
    LanguageSpec("shell", (".sh", ".bash", ".zsh", ".ksh"), "shell"),
    LanguageSpec("powershell", (".ps1", ".psm1", ".psd1"), "powershell"),
    LanguageSpec("html", (".html", ".htm"), "html"),
    LanguageSpec("css", (".css", ".scss", ".sass", ".less"), "css"),
    LanguageSpec("xml", (".xml", ".xsd", ".xsl", ".xslt", ".config"), "xml"),
    LanguageSpec("sql", (".sql",), "sql"),
    LanguageSpec("json", (".json",), "data"),
    LanguageSpec("yaml", (".yaml", ".yml"), "data"),
    LanguageSpec("toml", (".toml",), "data"),
    LanguageSpec("markdown", (".md", ".markdown"), "text"),
)

EXTENSION_TO_SPEC = {
    ext: spec
    for spec in LANGUAGE_SPECS
    for ext in spec.extensions
}

SKIP_DIRS = {
    ".git", ".svn", ".hg", "node_modules", "vendor", "packages", "bin", "obj",
    "target", "build", "dist", "out", "coverage", ".venv", "venv", "__pycache__",
}

TEXT_EXTENSIONS = frozenset(EXTENSION_TO_SPEC)


def detect_language(ext: str) -> LanguageSpec:
    ext = ext.lower() if ext.startswith(".") else f".{ext.lower()}"
    return EXTENSION_TO_SPEC.get(ext, LanguageSpec("unknown", (ext,), "generic"))
