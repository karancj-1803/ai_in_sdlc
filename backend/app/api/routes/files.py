"""Generated test plans and execution reports: download and preview."""

import re
from pathlib import Path

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import FileResponse, HTMLResponse

from app.agents.stp_execution_agent.stp_execution import artifacts_root
from app.api.context import STP_OUTPUT_DIR
from app.core.env_config import env_str
from app.services.report_preview import docx_blocks, docx_image
from app.services.workbook_preview import read_workbook

router = APIRouter()


def _validated_stp_file(filename: str) -> Path:
    safe_name = Path(filename).name
    if not safe_name or safe_name != filename or not safe_name.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Only generated STP workbook files may be accessed here.")

    target_path = (STP_OUTPUT_DIR / safe_name).resolve()
    if not target_path.is_file() or not (target_path.parent == STP_OUTPUT_DIR or STP_OUTPUT_DIR in target_path.parents):
        raise HTTPException(status_code=404, detail="Workbook not found.")

    return target_path


@router.get("/stp-output/{filename}")
async def serve_stp_output(filename: str):
    target_path = _validated_stp_file(filename)
    return FileResponse(
        path=str(target_path),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=target_path.name,
        headers={"Content-Disposition": f'attachment; filename="{target_path.name}"'},
    )


@router.get("/stp-preview-data/{filename}")
def stp_workbook_data(filename: str):
    """The workbook's sheets as rows, for the in-app preview pop-up."""
    target_path = _validated_stp_file(filename)
    try:
        return read_workbook(target_path)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="This workbook could not be read.") from exc


EXECUTION_REPORT_FILE = "Test_Execution_Report.docx"


_REPORT_TICKET = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


_REPORT_RUN = re.compile(r"^run_\d{8}_\d{6}$")


def _validated_execution_report(ticket_id: str, run_id: str) -> Path:
    """The report for one STP execution run, found by ticket and run folder name, never by a path."""
    if not _REPORT_TICKET.match(ticket_id) or not _REPORT_RUN.match(run_id):
        raise HTTPException(status_code=400, detail="Not a valid execution report location.")

    root = artifacts_root().resolve()
    target_path = (root / ticket_id / run_id / EXECUTION_REPORT_FILE).resolve()
    if root not in target_path.parents or not target_path.is_file():
        raise HTTPException(status_code=404, detail="Execution report not found.")

    return target_path


@router.get("/stp-execution-report/{ticket_id}/{run_id}/download")
def download_execution_report(ticket_id: str, run_id: str):
    target_path = _validated_execution_report(ticket_id, run_id)
    return FileResponse(
        path=str(target_path),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=f"{ticket_id}_{run_id}_{EXECUTION_REPORT_FILE}",
    )


@router.get("/stp-execution-report/{ticket_id}/{run_id}/preview")
def preview_execution_report(ticket_id: str, run_id: str):
    """The report's text and tables as blocks, for the in-app preview pop-up."""
    target_path = _validated_execution_report(ticket_id, run_id)
    try:
        return docx_blocks(target_path)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="This report could not be read.") from exc


@router.get("/stp-execution-report/{ticket_id}/{run_id}/image/{index}")
def execution_report_image(ticket_id: str, run_id: str, index: int):
    """One screenshot from the report; a finished run's report never changes, so browsers may keep it."""
    target_path = _validated_execution_report(ticket_id, run_id)
    try:
        found = docx_image(target_path, index) if index >= 0 else None
    except Exception as exc:
        raise HTTPException(status_code=422, detail="This report could not be read.") from exc
    if found is None:
        raise HTTPException(status_code=404, detail="Screenshot not found.")
    content, content_type = found
    return Response(content=content, media_type=content_type, headers={"Cache-Control": "public, max-age=3600"})


@router.get("/stp-preview/{filename}")
async def preview_stp_output(filename: str):
    target_path = _validated_stp_file(filename)
    file_url = f"{env_str('PUBLIC_BACKEND_URL', 'http://127.0.0.1:8000').rstrip('/')}/stp-output/{target_path.name}"
    viewer_url = f"https://view.officeapps.live.com/op/embed.aspx?src={file_url}"
    return HTMLResponse(
        f"""
        <!DOCTYPE html>
        <html lang="en">
        <head>
            <meta charset="utf-8" />
            <title>STP Workbook Preview</title>
            <style>
                body {{ margin: 0; font-family: Arial, sans-serif; background: #0f172a; color: #e2e8f0; }}
                .topbar {{ display: flex; justify-content: space-between; align-items: center; padding: 12px 18px; background: #111827; border-bottom: 1px solid #334155; }}
                .title {{ font-size: 14px; font-weight: 600; }}
                .link {{ color: #67e8f9; text-decoration: none; font-size: 12px; }}
                iframe {{ width: 100%; height: calc(100vh - 58px); border: 0; background: white; }}
            </style>
        </head>
        <body>
            <div class="topbar">
                <div class="title">STP Workbook Preview: {target_path.name}</div>
                <a class="link" href="{file_url}" target="_blank" rel="noreferrer">Download workbook</a>
            </div>
            <iframe src="{viewer_url}" title="STP Workbook Preview"></iframe>
        </body>
        </html>
        """
    )
