import json
from pathlib import Path

from code_review_agent.models import ReviewReport


class ReportWriter:
    def __init__(self, reports_dir: Path) -> None:
        self.reports_dir = reports_dir

    def write(self, report: ReviewReport) -> Path:
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        safe_ticket = "".join(character if character.isalnum() or character in "-_" else "_" for character in report.ticket_id)
        output_path = self.reports_dir / f"{safe_ticket}_review_report.json"
        output_path.write_text(
            json.dumps(report.model_dump(by_alias=True), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return output_path
