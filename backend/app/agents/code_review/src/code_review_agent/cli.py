from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from pydantic import ValidationError

from code_review_agent.config import get_gemini_config, load_code_review_env
from code_review_agent.models import ReviewInput
from code_review_agent.orchestrator import CodeReviewOrchestrator
from code_review_agent.report_writer import ReportWriter


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ASP-focused before-and-after code review agent")
    parser.add_argument("input", help="Path to the input JSON report")
    parser.add_argument("--api-key", default=None, help="Gemini API key (or set GEMINI_API_KEY)")
    parser.add_argument("--model", default=None, help="Gemini model (or set GEMINI_MODEL)")
    parser.add_argument("--reports-dir", default="reports", help="Folder for generated reports")
    return parser


def _load_tolerant_json(text: str) -> dict:
    try:
        payload = json.loads(text)
        if isinstance(payload, dict):
            return payload
    except json.JSONDecodeError:
        pass

    repaired = text
    match = re.search(r'(?s)["\']?Developed_code["\']?\s*:\s*["\'](.+?)["\']\s*}', repaired)
    if match:
        developed_code = match.group(1)
        developed_code = developed_code.replace("\\t", "\t")
        replacement = '"Developed_code": ' + json.dumps(developed_code, ensure_ascii=False) + "\n}"
        repaired = repaired[:match.start()] + replacement + repaired[match.end():]

    in_string = False
    escaped = False
    result: list[str] = []
    for character in repaired:
        if in_string:
            if escaped:
                result.append(character)
                escaped = False
            elif character == "\\":
                result.append(character)
                escaped = True
            elif character == '"':
                in_string = False
                result.append(character)
            elif character == "\n":
                result.append("\\n")
            elif character == "\r":
                result.append("\\r")
            elif character == "\t":
                result.append("\\t")
            else:
                result.append(character)
        else:
            if character == '"':
                in_string = True
            result.append(character)

    payload = json.loads("".join(result))
    if not isinstance(payload, dict):
        raise json.JSONDecodeError("Top-level JSON value must be an object", "", 0)
    return payload


def _load_dotenv() -> None:
    project_root = Path(__file__).resolve().parents[2]
    load_code_review_env(project_root)


def main() -> int:
    _load_dotenv()
    args = build_parser().parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        print(json.dumps({"error": f"Input file not found: {input_path}"}, indent=2))
        return 2

    try:
        payload = _load_tolerant_json(input_path.read_text(encoding="utf-8"))
        review_input = ReviewInput.model_validate(payload)
    except json.JSONDecodeError as exc:
        print(json.dumps({"error": "Input is not valid JSON", "details": str(exc)}, indent=2))
        return 2
    except ValidationError as exc:
        print(json.dumps({"error": "Input validation failed", "details": exc.errors(include_url=False)}, indent=2))
        return 2

    api_key, model = get_gemini_config(args.api_key, args.model)

    project_root = Path(__file__).resolve().parents[2]
    orchestrator = CodeReviewOrchestrator(api_key, model, project_root)
    report = orchestrator.review(review_input)

    reports_dir = Path(args.reports_dir)
    if not reports_dir.is_absolute():
        reports_dir = Path.cwd() / reports_dir
    report_path = ReportWriter(reports_dir).write(report)

    print(json.dumps(report.model_dump(by_alias=True), indent=2, ensure_ascii=False))
    print(f"Report saved to: {report_path}", file=sys.stderr)

    provider = getattr(orchestrator, "provider", None)
    print("\n--- Gemini raw response ---", file=sys.stderr)
    if provider:
        raw_response = getattr(provider, "raw_response", "")
        raw_error = getattr(provider, "raw_error", "")
        if raw_response:
            print(raw_response, file=sys.stderr)
        elif raw_error:
            print(raw_error, file=sys.stderr)
        else:
            print("No raw Gemini response was returned.", file=sys.stderr)
    else:
        print("Gemini provider was not initialized; no raw response is available.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
