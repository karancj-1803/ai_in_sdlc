"""Limits and patterns used when reading and patching source files."""

import re

from dotenv import load_dotenv

from app.core.env_config import env_int

load_dotenv()


CONTEXT_BUFFER = env_int("CODE_DEV_CONTEXT_BUFFER", 200, 0)


VBSCRIPT_SUFFIXES = {".asp", ".inc", ".asa", ".vbs", ".bas", ".cls", ".vb"}


# Parser families from the shared language registry, grouped by how a block is delimited.
VB_PARSERS = {"asp", "vb", "vbnet"}


BRACE_PARSERS = {"javascript", "typescript", "java", "csharp", "php", "css"}


PAIRS = {"{": "}", "[": "]", "(": ")"}


# A line that opens a function, method or class in a brace language.
BRACE_BLOCK_START = re.compile(
    r"^\s*(?:(?:export|default|public|private|protected|static|async|final|override|virtual|abstract)\s+)*"
    r"(?:function\b|class\b|interface\b"
    r"|(?:const|let|var)\s+\w+\s*=\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*=>|\w+\s*=>)"
    r"|[\w<>\[\],.]+\s+\w+\s*\([^;]*\)\s*(?:throws\s+[\w.,\s]+)?\s*\{?\s*$)"
)


VB_MODIFIERS = r"(?:(?:Public|Private|Protected|Friend|Default|Shared)\s+)*"


VB_BLOCK_START = re.compile(rf"^\s*{VB_MODIFIERS}(?:Function|Sub)\s+\w+", re.IGNORECASE)


VB_BLOCK_END = re.compile(r"^\s*End\s+(?:Function|Sub)\b", re.IGNORECASE)


PY_BLOCK_START = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+\w+")


MAX_CHANGES_PER_FILE = env_int("CODE_DEV_MAX_CHANGES_PER_FILE", 12, 1)


PROMPT_CONTEXT_LINES = env_int("CODE_DEV_PROMPT_CONTEXT_LINES", 80, 1)  # lines of code shown to the model on each side of a place to fix
