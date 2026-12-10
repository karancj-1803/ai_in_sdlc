"""Read the STP execution report (.docx) into plain blocks so the UI can show it in a pop-up.

The report is written by stp_execution_agent/agent/reporter.py: a title, tables, headings and one
screenshot per step. Text and tables come back as small JSON blocks; screenshots stay in the file
and are served one at a time, so opening the preview does not ship every image at once.
"""
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.table import Table
from docx.text.paragraph import Paragraph

_BLIP = "{http://schemas.openxmlformats.org/drawingml/2006/main}blip"
_EMBED = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
_PARAGRAPH = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"
_TABLE = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tbl"

_STATUS_TONE = {"PASS": "ok", "FAIL": "danger", "ERROR": "warn", "SKIPPED": "neutral"}


def _body_items(doc) -> Iterator[Any]:
    """Paragraphs and tables in the order they appear in the document."""
    for child in doc.element.body.iterchildren():
        if child.tag == _PARAGRAPH:
            yield Paragraph(child, doc)
        elif child.tag == _TABLE:
            yield Table(child, doc)


def _heading_level(paragraph: Paragraph) -> Optional[int]:
    name = (paragraph.style.name or "") if paragraph.style is not None else ""
    if name == "Title":
        return 0
    if name.startswith("Heading "):
        suffix = name.split(" ", 1)[1]
        return int(suffix) if suffix.isdigit() else None
    return None


def _table_block(table: Table) -> Dict[str, Any]:
    rows = []
    for row in table.rows:
        cells = []
        for cell in row.cells:
            text = cell.text.strip()
            runs = cell.paragraphs[0].runs if cell.paragraphs else []
            cells.append({
                "text": text,
                "bold": bool(runs and runs[0].bold),
                "tone": _STATUS_TONE.get(text.upper()),
            })
        rows.append(cells)
    return {"type": "table", "rows": rows}


def docx_blocks(path: Path) -> Dict[str, Any]:
    doc = Document(str(path))
    blocks: List[Dict[str, Any]] = []
    image_index = 0

    for item in _body_items(doc):
        if isinstance(item, Table):
            blocks.append(_table_block(item))
            continue

        for _ in item._p.iter(_BLIP):
            blocks.append({"type": "image", "index": image_index})
            image_index += 1

        text = item.text.strip()
        if not text:
            continue
        level = _heading_level(item)
        if level is not None:
            blocks.append({"type": "heading", "level": level, "text": text})
        else:
            runs = [run for run in item.runs if run.text.strip()]
            blocks.append({
                "type": "paragraph",
                "text": text,
                "center": item.alignment == WD_ALIGN_PARAGRAPH.CENTER,
                "italic": bool(runs) and all(run.italic for run in runs),
            })

    return {"filename": path.name, "size_bytes": path.stat().st_size, "blocks": blocks}


def docx_image(path: Path, index: int) -> Optional[Tuple[bytes, str]]:
    """The nth screenshot in the document, as (bytes, content type), or None if there is no such one."""
    doc = Document(str(path))
    position = 0
    for item in _body_items(doc):
        if not isinstance(item, Paragraph):
            continue
        for blip in item._p.iter(_BLIP):
            if position == index:
                part = doc.part.related_parts[blip.get(_EMBED)]
                return part.blob, part.content_type
            position += 1
    return None
