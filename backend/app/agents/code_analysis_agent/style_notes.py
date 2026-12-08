"""Which style rules lose on the elements that use them, worked out so the model need not.

A model reads `.overdue { color: red }`, finds it correct, and misses that a later
`.due-date { color: grey }` wins on `class="due-date overdue"`. This computes that from the
code. It only speaks when it is certain: plain class selectors (optionally with a tag) at the
top level of one `.css` file. Media queries, descendant selectors and shorthands are left out.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, NamedTuple, Optional, Set

MARKUP_SUFFIXES = (".jsx", ".tsx", ".js", ".ts", ".html", ".htm", ".asp", ".inc", ".php", ".jsp",
                   ".aspx", ".ascx", ".cshtml", ".vue")
MAX_MARKUP_FILES = 2000
MAX_NOTES = 8

CLASS_ATTRIBUTE = re.compile(r"\bclass(?:Name)?\s*=\s*(?=[\"'{])")
LITERAL = re.compile(r"'([^'\n]*)'|\"([^\"\n]*)\"|`([^`]*)`")
CLASS_NAME = re.compile(r"(?<![\w-])-?[A-Za-z_][\w-]*(?![\w-])")
COMPOUND_SELECTOR = re.compile(r"^([A-Za-z][\w-]*)?((?:\.-?[A-Za-z_][\w-]*)+)$")


class Element(NamedTuple):
    file: str
    line: int
    tag: str
    classes: Set[str]
    conditional: Set[str]  # classes the element only sometimes has


class Declaration(NamedTuple):
    file: str
    line: int
    order: int
    selector: str
    tag: str
    classes: Set[str]
    name: str
    value: str
    important: bool

    def weight(self):
        return self.important, len(self.classes), bool(self.tag), self.order


def _attribute_value(text: str, start: int) -> str:
    """The quoted string or balanced `{...}` expression that starts at `start`."""
    opener = text[start]
    if opener != "{":
        end = text.find(opener, start + 1)
        return text[start:end + 1] if end > 0 else ""
    depth = 0
    for i in range(start, min(len(text), start + 600)):
        depth += (text[i] == "{") - (text[i] == "}")
        if not depth:
            return text[start:i + 1]
    return ""


def _classes(expression: str):
    """(every class the expression can give, the ones it does not always give)."""
    always: Optional[Set[str]] = None
    every: Set[str] = set()
    for match in LITERAL.finditer(expression):
        template = match.group(3)
        if template is None:
            found = set(CLASS_NAME.findall(match.group(1) if match.group(1) is not None else match.group(2)))
            always = found if always is None else always & found
        else:  # the text of a template is always there, what its `${}` adds is not
            found = set(CLASS_NAME.findall(re.sub(r"\$\{[^}]*\}", " ", template)))
            always = found | (always or set())
            for inner in re.findall(r"\$\{([^}]*)\}", template):
                every |= {name for pair in re.findall(r"'([^']*)'|\"([^\"]*)\"", inner)
                          for part in pair for name in CLASS_NAME.findall(part)}
        every |= found
    return every, every - (always or set())


def _elements(file: str, text: str) -> List[Element]:
    out = []
    for match in CLASS_ATTRIBUTE.finditer(text):
        classes, conditional = _classes(_attribute_value(text, match.end()))
        if len(classes) < 2:
            continue
        tags = re.findall(r"<([A-Za-z][\w.-]*)", text[max(0, match.start() - 400):match.start()])
        out.append(Element(file, text.count("\n", 0, match.start()) + 1, tags[-1] if tags else "",
                           classes, conditional))
    return out


def _declarations(file: str, text: str) -> List[Declaration]:
    text = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)
    out: List[Declaration] = []
    depth, start, selector, selector_at, order = 0, 0, "", 0, 0
    for i, char in enumerate(text):
        if char == "{":
            if not depth:
                selector = text[start:i]
                selector_at = start + len(selector) - len(selector.lstrip())
                start = i + 1
            depth += 1
        elif char == "}" and depth:
            depth -= 1
            if depth:
                continue
            body, start = text[start:i], i + 1
            if selector.strip().startswith("@"):
                continue
            order += 1
            line = text.count("\n", 0, selector_at) + 1
            for one in selector.split(","):
                match = COMPOUND_SELECTOR.match(one.strip())
                if not match:
                    continue
                for declaration in body.split(";"):
                    name, colon, value = declaration.partition(":")
                    if not colon or not value.strip():
                        continue
                    important = "!important" in value
                    out.append(Declaration(file, line, order, one.strip(), match.group(1) or "",
                                           set(match.group(2)[1:].split(".")), name.strip().lower(),
                                           value.replace("!important", "").strip(), important))
        elif char == ";" and not depth:
            start = i + 1  # @import and the like
    return out


def _scan(tools: Any):
    """(elements with several classes, declarations) of the repository, read once per run."""
    cached = getattr(tools, "_style_scan", None)
    if cached is None:
        elements: List[Element] = []
        declarations: Dict[str, List[Declaration]] = {}
        markup = 0
        for file in tools.files():
            lower = file.lower()
            if lower.endswith(".css"):
                declarations[file] = _declarations(file, "\n".join(tools.lines(file) or []))
            elif lower.endswith(MARKUP_SUFFIXES) and markup < MAX_MARKUP_FILES:
                markup += 1
                text = "\n".join(tools.lines(file) or [])
                if "class" in text:
                    elements += _elements(file, text)
        cached = tools._style_scan = (elements, declarations)
    return cached


def _lost(element: Element, declarations: List[Declaration]):
    """(loser, winner) pairs among the rules of one stylesheet that apply to the element."""
    applying = [d for d in declarations
                if d.classes <= element.classes and (not d.tag or d.tag == element.tag)]
    for loser in applying:
        same = [d for d in applying if d.name == loser.name]
        winner = max(same, key=Declaration.weight)
        if winner.value == loser.value or loser.classes < winner.classes or winner.classes == loser.classes:
            continue  # nothing lost, or a rule refined on purpose
        if winner.classes & element.conditional and not loser.classes & element.conditional:
            continue  # a state class overriding the base style is what it is for
        yield loser, winner


def precedence_notes(tools: Any, path: str) -> str:
    """Notes about the file just read, to be shown after its content; "" when there are none."""
    file = tools.resolve(str(path or ""))
    if not file or not file.lower().endswith(MARKUP_SUFFIXES + (".css",)):
        return ""
    elements, declarations = _scan(tools)
    notes: List[str] = []
    for element in elements:
        for stylesheet, rules in declarations.items():
            if file not in (element.file, stylesheet):
                continue
            for loser, winner in _lost(element, rules):
                names = " ".join(sorted(element.classes, key=lambda c: (c in element.conditional, c)))
                notes.append(
                    f"- {loser.file}:{loser.line} `{loser.selector} {{ {loser.name}: {loser.value} }}` has no effect "
                    f"on <{element.tag or '?'} class=\"{names}\"> ({element.file}:{element.line}): "
                    f"`{winner.selector} {{ {winner.name}: {winner.value} }}` at {winner.file}:{winner.line} wins.")
    notes = list(dict.fromkeys(notes))
    if not notes:
        return ""
    return ("\n\nSTYLE PRECEDENCE (computed from the code, not part of the file):\n"
            + "\n".join(notes[:MAX_NOTES]))
