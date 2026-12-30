"""Read an .xlsx workbook into plain rows so the UI can show it in a pop-up.

Workbooks written by openpyxl carry formulas with no stored result, so a viewer that only reads
stored values would show blanks. The two formula shapes the STP template uses are worked out here
(`=SUM(C4)` or a range, and `=Sheet!A1`); any other formula is shown as its own text.
"""
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List

from openpyxl import load_workbook
from openpyxl.utils import range_boundaries

MAX_ROWS = 500
MAX_COLS = 30
MAX_DEPTH = 4

_SUM = re.compile(r"^=SUM\(\s*([A-Za-z]+\d+(?::[A-Za-z]+\d+)?)\s*\)$", re.IGNORECASE)
_REF = re.compile(r"^=(?:'([^']+)'|([A-Za-z0-9_]+))!\$?([A-Za-z]+)\$?(\d+)$")


def _resolve(wb, ws, value: Any, depth: int = 0) -> Any:
    """The value to show for a cell, with simple formulas worked out."""
    if not (isinstance(value, str) and value.startswith("=")) or depth >= MAX_DEPTH:
        return value

    total = _SUM.match(value.strip())
    if total:
        bounds = range_boundaries(total.group(1).upper())
        numbers: List[float] = []
        for row in ws.iter_rows(min_col=bounds[0], min_row=bounds[1], max_col=bounds[2], max_row=bounds[3]):
            for cell in row:
                item = _resolve(wb, ws, cell.value, depth + 1)
                if isinstance(item, (int, float)) and not isinstance(item, bool):
                    numbers.append(item)
        result = sum(numbers)
        return int(result) if float(result).is_integer() else result

    ref = _REF.match(value.strip())
    if ref:
        sheet_name = ref.group(1) or ref.group(2)
        if sheet_name in wb.sheetnames:
            target = wb[sheet_name]
            return _resolve(wb, target, target[f"{ref.group(3).upper()}{ref.group(4)}"].value, depth + 1)

    return value


def _display(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%d-%b-%Y %H:%M") if (value.hour or value.minute) else value.strftime("%d-%b-%Y")
    if isinstance(value, date):
        return value.strftime("%d-%b-%Y")
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def read_workbook(path: Path) -> Dict[str, Any]:
    """Every visible sheet as rows of text, with merged-cell spans, capped for the browser."""
    wb = load_workbook(path)
    sheets = []
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            continue

        rows: List[List[str]] = []
        last_row = last_col = 0
        for r_index, row in enumerate(ws.iter_rows(max_row=MAX_ROWS, max_col=MAX_COLS), start=1):
            shown = [_display(_resolve(wb, ws, cell.value)) for cell in row]
            if any(shown):
                last_row = r_index
                last_col = max(last_col, max(i for i, text in enumerate(shown, start=1) if text))
            rows.append(shown)

        rows = [row[:last_col] for row in rows[:last_row]]
        merges = []
        for rng in ws.merged_cells.ranges:
            if rng.min_row > last_row or rng.min_col > last_col:
                continue
            merges.append({
                "row": rng.min_row - 1,
                "col": rng.min_col - 1,
                "rowspan": min(rng.max_row, last_row) - rng.min_row + 1,
                "colspan": min(rng.max_col, last_col) - rng.min_col + 1,
            })

        sheets.append({
            "name": ws.title,
            "rows": rows,
            "merges": merges,
            "truncated": ws.max_row > MAX_ROWS or ws.max_column > MAX_COLS,
        })

    return {"filename": path.name, "size_bytes": path.stat().st_size, "sheets": sheets}
