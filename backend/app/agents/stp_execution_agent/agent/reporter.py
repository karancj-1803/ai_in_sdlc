"""Builds the Word (.docx) execution report with screenshots."""
import os
from datetime import datetime

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

COLORS = {"PASS": "C6EFCE", "FAIL": "FFC7CE", "ERROR": "FFEB9C", "SKIPPED": "E7E6E6"}
TEXT_COLORS = {"PASS": RGBColor(0x00, 0x61, 0x00), "FAIL": RGBColor(0x9C, 0x00, 0x06), "ERROR": RGBColor(0x9C, 0x57, 0x00), "SKIPPED": RGBColor(0x59, 0x59, 0x59)}


def _shade(cell, hex_color):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tcPr.append(shd)


def _status_cell(cell, status):
    cell.text = ""
    run = cell.paragraphs[0].add_run(status)
    run.bold = True
    run.font.color.rgb = TEXT_COLORS.get(status, RGBColor(0, 0, 0))
    _shade(cell, COLORS.get(status, "FFFFFF"))


def _kv_table(doc, rows):
    t = doc.add_table(rows=0, cols=2)
    t.style = "Light Grid Accent 1"
    for k, v in rows:
        cells = t.add_row().cells
        cells[0].text, cells[1].text = k, str(v)
        cells[0].paragraphs[0].runs[0].bold = True
        cells[0].width, cells[1].width = Inches(1.8), Inches(4.7)
    return t


def build_report(results, out_path, suite_name, provider, model, started, finished, gate=None, ticket_id=""):
    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(10.5)

    title = doc.add_heading("Test Execution Report", 0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub = doc.add_paragraph(suite_name)
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub.runs[0].font.size = Pt(14)

    total = len(results)
    passed = sum(r.status == "PASS" for r in results)
    failed = sum(r.status == "FAIL" for r in results)
    errored = sum(r.status == "ERROR" for r in results)
    _kv_table(
        doc,
        [
            ("Executed on", started.strftime("%d %b %Y, %H:%M:%S")),
            ("Total duration", f"{(finished - started).total_seconds():.1f} s"),
            ("LLM", f"{provider} / {model}"),
            ("Testcases", f"{total}  (Passed: {passed}, Failed: {failed}, Errored: {errored})"),
        ]
        + ([("Ticket", ticket_id)] if ticket_id else [])
        + (
            [
                (
                    "Exit criteria",
                    f"{'MET' if gate['met'] else 'NOT MET'} - pass rate {gate['pass_rate']}% "
                    f"(required {gate['required_pass_rate']}%)"
                    + (f"; blocking critical/high cases: {', '.join(gate['blocking_cases'])}" if gate["blocking_cases"] else ""),
                )
            ]
            if gate
            else []
        ),
    )

    doc.add_heading("Summary", 1)
    t = doc.add_table(rows=1, cols=5)
    t.style = "Light Grid Accent 1"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for c, h in zip(t.rows[0].cells, ["ID", "Title", "Priority", "Status", "Duration"]):
        c.text = h
        c.paragraphs[0].runs[0].bold = True
    for r in results:
        cells = t.add_row().cells
        cells[0].text, cells[1].text = r.testcase.id, r.testcase.title
        cells[2].text = str(getattr(r.testcase, "priority", "medium")).capitalize()
        _status_cell(cells[3], r.status)
        cells[4].text = f"{r.duration_sec:.1f} s"

    for r in results:
        tc = r.testcase
        doc.add_page_break()
        doc.add_heading(f"{tc.id} - {tc.title}", 1)
        info = [("Status", r.status), ("Priority", str(getattr(tc, "priority", "medium")).capitalize()), ("Duration", f"{r.duration_sec:.1f} s")]
        trace = getattr(tc, "trace", None) or {}
        if trace:
            info.append(("Traceability", "; ".join(f"{k.upper()}: {v}" for k, v in trace.items())))
        if tc.preconditions:
            info.append(("Preconditions", tc.preconditions))
        if tc.expected_result:
            info.append(("Expected result", tc.expected_result))
        if r.error:
            info.append(("Failure", r.error))
        tbl = _kv_table(doc, info)
        _status_cell(tbl.rows[0].cells[1], r.status)

        for s in r.steps:
            doc.add_heading(f"Step {s.index}: {s.description}", 3)
            rows = []
            if s.expected:
                rows.append(("Expected", s.expected))
            if s.approach:
                rows.append(("Approach (LLM)", s.approach))
            if s.actions_run:
                rows.append(("Actions executed", "\n".join(f"{n}. {a}" for n, a in enumerate(s.actions_run, 1))))
            if s.fallback_used:
                rows.append(("Note", "Planned actions could not be carried out; re-planned on the live page."))
            if s.attempts > 1:
                rows.append(("Attempts", str(s.attempts)))
            if s.error:
                rows.append(("Error", s.error))
            rows.append(("Result", s.status))
            kv = _kv_table(doc, rows)
            _status_cell(kv.rows[-1].cells[1], s.status)

            if s.screenshot and os.path.exists(s.screenshot):
                doc.add_paragraph()
                doc.add_picture(s.screenshot, width=Inches(6.2))
                doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
                cap = doc.add_paragraph(f"Screenshot - {tc.id} step {s.index} ({s.status})")
                cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
                cap.runs[0].italic = True
                cap.runs[0].font.size = Pt(8.5)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    doc.save(out_path)
    return out_path
