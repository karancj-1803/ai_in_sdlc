from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from pydantic import ValidationError

from code_review_agent.config import get_llm_config, get_code_review_input_config, load_code_review_env
from code_review_agent.git_integration import (
    GitIntegrationError,
    GitReviewConfig,
    build_git_review_payload,
    collect_git_review,
    load_ticket_metadata,
    resolve_ticket_branches,
)
from code_review_agent.models import ReviewInput
from code_review_agent.orchestrator import CodeReviewOrchestrator
from code_review_agent.report_writer import ReportWriter


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="JSON-report or Git-diff code review agent")
    parser.add_argument("input", nargs="?", default=None, help="Path to the input JSON report (JSON mode)")
    parser.add_argument("--mode", choices=("state", "json", "git"), default=None, help="Input source: state, json, or git")
    parser.add_argument("--repo-path", default=None, help="Existing local Git repository path")
    parser.add_argument("--codebase-folder", default=None, help="Codebase folder inside the repository")
    parser.add_argument("--base-branch", default=None, help="Main/base branch name")
    parser.add_argument("--source-branch", default=None, help="Local/source branch name")
    parser.add_argument("--ticket-json", default=None, help="Optional ticket metadata JSON file")
    parser.add_argument("--api-key", default=None, help="Provider API key (or set its matching environment variable)")
    parser.add_argument(
        "--model",
        default=None,
        help="Model override (otherwise use shared LLM_MODEL or the provider model setting)",
    )
    parser.add_argument("--reports-dir", default="reports", help="Folder for generated reports")
    parser.add_argument("--debug-input", action="store_true", help="Print the complete normalized review input before LLM analysis")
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


def _print_debug_input(payload: dict) -> None:
    print("\n--- Complete normalized review input (before LLM) ---", file=sys.stderr)
    print(json.dumps(payload, indent=2, ensure_ascii=False), file=sys.stderr)


def main() -> int:
    _load_dotenv()
    args = build_parser().parse_args()
    env_config = get_code_review_input_config()

    mode = (args.mode or env_config["mode"]).strip().lower()
    provider, api_key, model = get_llm_config(args.api_key, args.model)
    project_root = Path(__file__).resolve().parents[2]

    try:
        if mode == "json":
            input_path = Path(args.input) if args.input else None
            if not input_path or not input_path.exists():
                print(json.dumps({"error": f"Input file not found: {input_path}"}, indent=2))
                return 2
            payload = _load_tolerant_json(input_path.read_text(encoding="utf-8"))
            review_input = ReviewInput.model_validate(payload)

        elif mode == "state":
            print(json.dumps({"error": "State mode is available only through the LangGraph workflow; use --mode json or --mode git for standalone CLI runs"}, indent=2))
            return 2

        elif mode == "git":
            repo_path_text = args.repo_path or env_config["repository_path"]
            codebase_folder = args.codebase_folder or env_config["codebase_folder"]
            ticket_json = args.ticket_json or env_config["ticket_json"]

            if not repo_path_text:
                print(json.dumps({"error": "Repository path is required in Git mode"}, indent=2))
                return 2

            repository_path = Path(repo_path_text).expanduser().resolve()
            if not repository_path.exists():
                print(json.dumps({"error": f"Repository path not found: {repository_path}"}, indent=2))
                return 2

            ticket_metadata = load_ticket_metadata(ticket_json) if ticket_json else {}
            configured_base_branch = args.base_branch or env_config["base_branch"]
            configured_source_branch = args.source_branch or env_config["source_branch"]
            base_branch, source_branch = resolve_ticket_branches(
                ticket_metadata,
                configured_base_branch,
                configured_source_branch,
            )

            git_context = collect_git_review(GitReviewConfig(
                repository_path=repository_path,
                codebase_folder=codebase_folder,
                base_branch=base_branch,
                source_branch=source_branch,
            ))
            payload = build_git_review_payload(git_context, ticket_metadata)
            review_input = ReviewInput.model_validate(payload)

        else:
            print(json.dumps({"error": "Invalid mode; choose 'json' or 'git'"}, indent=2))
            return 2

    except json.JSONDecodeError as exc:
        print(json.dumps({"error": "Input is not valid JSON", "details": str(exc)}, indent=2))
        return 2
    except ValidationError as exc:
        print(json.dumps({"error": "Input validation failed", "details": exc.errors(include_url=False)}, indent=2))
        return 2
    except GitIntegrationError as exc:
        print(json.dumps({"error": "Failed to collect Git review data", "details": str(exc)}, indent=2))
        return 2

    if mode == "git" or args.debug_input:
        _print_debug_input(payload)

    orchestrator = CodeReviewOrchestrator(
        api_key,
        model,
        project_root,
        provider=provider,
        model=model,
    )
    report = orchestrator.review(review_input)

    reports_dir = Path(args.reports_dir)
    if not reports_dir.is_absolute():
        reports_dir = Path.cwd() / reports_dir
    report_path = ReportWriter(reports_dir).write(report)

    print(json.dumps(report.model_dump(by_alias=True), indent=2, ensure_ascii=False))
    print(f"Report saved to: {report_path}", file=sys.stderr)

    provider = getattr(orchestrator, "provider", None)
    provider_name = getattr(orchestrator, "provider_name", "LLM")
    print(f"\n--- {provider_name} raw response ---", file=sys.stderr)
    if provider:
        raw_response = getattr(provider, "raw_response", "")
        raw_error = getattr(provider, "raw_error", "")
        if raw_response:
            print(raw_response, file=sys.stderr)
        elif raw_error:
            print(raw_error, file=sys.stderr)
        else:
            print("No raw provider response was returned.", file=sys.stderr)
    else:
        print(f"{provider_name} provider was not initialized; no raw response is available.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
