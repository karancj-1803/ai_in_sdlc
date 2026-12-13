from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path


PLACEHOLDER_MAIN_BRANCH = "<MAIN_BRANCH>"
PLACEHOLDER_LOCAL_BRANCH = "<LOCAL_BRANCH>"


@dataclass(frozen=True)
class GitReviewConfig:
    repository_path: Path
    codebase_folder: str = ""
    base_branch: str = "feat_code_review_enhancement"
    source_branch: str = "BUG-FLTR-101"


@dataclass(frozen=True)
class GitFileChange:
    path: str
    status: str
    before_code: str
    after_code: str
    patch: str
    additions: int = 0
    deletions: int = 0
    binary: bool = False
    line_start: int = 0
    line_end: int = 0


@dataclass(frozen=True)
class GitReviewContext:
    repository_path: Path
    base_branch: str
    source_branch: str
    merge_base: str
    complete_diff: str
    changed_files: list[GitFileChange]


class GitIntegrationError(RuntimeError):
    pass


def _run_git(repository_path: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repository_path), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "Unknown Git error").strip()
        raise GitIntegrationError(detail)
    return completed.stdout


def _resolve_ref(repository_path: Path, ref: str) -> str:
    return _run_git(repository_path, "rev-parse", "--verify", f"{ref}^{{commit}}").strip()


def _normalize_repo_relative(path_text: str, repository_path: Path) -> str:
    path = Path(path_text)
    if path.is_absolute():
        try:
            path = path.resolve().relative_to(repository_path.resolve())
        except ValueError:
            raise GitIntegrationError(f"Git file is outside the repository: {path_text}")
    return path.as_posix().replace("\\", "/").strip("/")


def _parse_name_status(output: str) -> list[tuple[str, str, str]]:
    fields = output.split("\0")
    result: list[tuple[str, str, str]] = []
    index = 0
    while index < len(fields):
        status = fields[index].strip()
        index += 1
        if not status:
            continue
        if status.startswith(("R", "C")):
            if index + 1 >= len(fields):
                break
            old_path = fields[index]
            new_path = fields[index + 1]
            index += 2
            result.append((status, old_path, new_path))
        else:
            if index >= len(fields):
                break
            file_path = fields[index]
            index += 1
            result.append((status, file_path, file_path))
    return result


def _parse_numstat(output: str) -> dict[str, tuple[int, int, bool]]:
    fields = output.split("\0")
    result: dict[str, tuple[int, int, bool]] = {}
    index = 0
    while index < len(fields):
        line = fields[index]
        index += 1
        if not line:
            continue
        parts = line.split("\t")
        if len(parts) >= 3:
            additions_text, deletions_text, path_text = parts[0], parts[1], parts[2]
            binary = additions_text == "-" or deletions_text == "-"
            try:
                additions = 0 if binary else int(additions_text)
                deletions = 0 if binary else int(deletions_text)
            except ValueError:
                additions = deletions = 0
            result[path_text] = (additions, deletions, binary)
            continue
        if len(parts) >= 1:
            # Rename/copy numstat may separate old and new paths after the tab record.
            if index + 1 < len(fields):
                old_path = fields[index]
                new_path = fields[index + 1]
                index += 2
                binary = parts[0] == "-"
                result[new_path] = (0, 0, binary)
    return result


def _line_range_from_patch(patch: str) -> tuple[int, int]:
    import re

    ranges = re.findall(r"^@@[^+]*\+(\d+)(?:,(\d+))? @@", patch, re.MULTILINE)
    if not ranges:
        return 0, 0
    line_start = int(ranges[0][0])
    line_count = int(ranges[0][1] or "1")
    line_end = line_start + max(line_count - 1, 0)
    return line_start, line_end


def _resolve_codebase_folder(repository_path: Path, codebase_folder: str) -> Path | None:
    if not codebase_folder.strip():
        return None

    folder = Path(codebase_folder)
    if not folder.is_absolute():
        folder = repository_path / folder
    folder = folder.resolve()

    try:
        folder.relative_to(repository_path.resolve())
    except ValueError:
        raise GitIntegrationError("codebase_folder must be inside repository_path")
    if not folder.exists():
        raise GitIntegrationError(f"codebase_folder does not exist: {folder}")
    return folder


def collect_git_review(config: GitReviewConfig) -> GitReviewContext:
    repository_path = config.repository_path.resolve()
    if not repository_path.exists():
        raise GitIntegrationError(f"Repository path does not exist: {repository_path}")

    _run_git(repository_path, "rev-parse", "--is-inside-work-tree")

    if config.base_branch in {"", PLACEHOLDER_MAIN_BRANCH}:
        raise GitIntegrationError("Main/base branch is not configured")
    if config.source_branch in {"", PLACEHOLDER_LOCAL_BRANCH}:
        raise GitIntegrationError("Local/source branch is not configured")

    _resolve_ref(repository_path, config.base_branch)
    _resolve_ref(repository_path, config.source_branch)

    merge_base = _run_git(repository_path, "merge-base", config.base_branch, config.source_branch).strip()
    if not merge_base:
        raise GitIntegrationError("Could not establish a merge base between main and local branch")

    codebase_folder = _resolve_codebase_folder(repository_path, config.codebase_folder)
    scope_args: list[str] = []
    if codebase_folder:
        relative_scope = codebase_folder.relative_to(repository_path).as_posix()
        scope_args = ["--", relative_scope]

    name_status = _run_git(
        repository_path,
        "diff",
        "--name-status",
        "-z",
        merge_base,
        config.source_branch,
        *scope_args,
    )
    numstat = _run_git(
        repository_path,
        "diff",
        "--numstat",
        "-z",
        merge_base,
        config.source_branch,
        *scope_args,
    )
    complete_diff = _run_git(
        repository_path,
        "diff",
        merge_base,
        config.source_branch,
        *scope_args,
    )

    numstat_by_path = _parse_numstat(numstat)
    changed_files: list[GitFileChange] = []

    for status, old_path, new_path in _parse_name_status(name_status):
        old_path = _normalize_repo_relative(old_path, repository_path)
        new_path = _normalize_repo_relative(new_path, repository_path)
        selected_path = new_path if status != "D" else old_path

        if codebase_folder:
            try:
                (repository_path / selected_path).resolve().relative_to(codebase_folder)
            except ValueError:
                continue

        additions, deletions, binary = numstat_by_path.get(selected_path, (0, 0, False))

        before_code = ""
        if status != "A":
            try:
                before_code = _run_git(repository_path, "show", f"{merge_base}:{old_path}")
            except GitIntegrationError:
                before_code = ""

        after_code = ""
        if status != "D":
            try:
                after_code = _run_git(repository_path, "show", f"{config.source_branch}:{new_path}")
            except GitIntegrationError:
                after_code = ""

        diff_args = ["diff", merge_base, config.source_branch, "--"]
        if status.startswith(("R", "C")):
            diff_args.extend([old_path, new_path])
        else:
            diff_args.append(selected_path)
        patch = _run_git(repository_path, *diff_args)
        line_start, line_end = _line_range_from_patch(patch)

        changed_files.append(GitFileChange(
            path=selected_path,
            status=status,
            before_code=before_code,
            after_code=after_code,
            patch=patch,
            additions=additions,
            deletions=deletions,
            binary=binary,
            line_start=line_start,
            line_end=line_end,
        ))

    return GitReviewContext(
        repository_path=repository_path,
        base_branch=config.base_branch,
        source_branch=config.source_branch,
        merge_base=merge_base,
        complete_diff=complete_diff,
        changed_files=changed_files,
    )


def load_ticket_metadata(ticket_json_path: str | Path | None) -> dict:
    if not ticket_json_path:
        return {}
    path = Path(ticket_json_path)
    if not path.exists():
        raise GitIntegrationError(f"Ticket JSON file does not exist: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise GitIntegrationError(f"Ticket JSON is invalid: {exc}") from exc
    if not isinstance(payload, dict):
        raise GitIntegrationError("Ticket JSON must contain a top-level JSON object")
    return payload


def build_git_review_payload(context: GitReviewContext, ticket_metadata: dict | None = None) -> dict:
    ticket = dict(ticket_metadata or {})

    ticket_id = ticket.get("ticket_id", ticket.get("ticketId", ticket.get("id", "")))
    summary = ticket.get("summary", "")
    description = ticket.get("description", "")
    expected_output = ticket.get("expected_output", ticket.get("expectedOutput", ""))
    actual_output = ticket.get("actual_output", ticket.get("actualOutput", ""))
    affected_area = ticket.get("affected_area", ticket.get("affectedArea", ""))

    if not ticket_id:
        ticket_id = context.source_branch
    if not summary:
        summary = f"Review Git changes from {context.base_branch} to {context.source_branch}"
    if not description:
        description = f"Review the changed files in the codebase folder. Base ref: {context.base_branch}. Source ref: {context.source_branch}."

    changed_regions = []
    for change in context.changed_files:
        if change.binary:
            continue
        changed_regions.append({
            "file": change.path,
            "lineStart": change.line_start,
            "lineEnd": change.line_end,
            "beforeCode": change.before_code,
            "afterCode": change.after_code,
            "patch": change.patch,
            "gitStatus": change.status,
            "additions": change.additions,
            "deletions": change.deletions,
            "binary": change.binary,
        })

    if not changed_regions:
        raise GitIntegrationError("No reviewable text changed files were found in the selected Git range")

    return {
        "ticket": {
            "id": ticket_id,
            "summary": summary,
            "description": description,
            "expected_output": expected_output,
            "actual_output": actual_output,
            "affected_area": affected_area,
        },
        "root_cause": ticket.get("root_cause", ticket.get("rootCause", {})),
        "evidence": ticket.get("evidence", []),
        "recommended_fix_strategy": ticket.get("recommended_fix_strategy", ticket.get("recommendedFixStrategy", "")),
        "minimum_safe_change": ticket.get("minimum_safe_change", ticket.get("minimumSafeChange", "")),
        "alternative_fix_strategies": ticket.get("alternative_fix_strategies", ticket.get("alternativeFixStrategies", [])),
        "potential_risks": ticket.get("potential_risks", ticket.get("potentialRisks", [])),
        "codingStandardsProfile": ticket.get("coding_standards_profile", ticket.get("codingStandardsProfile", "classic-asp-team")),
        "changedRegion": changed_regions[0],
        "changedRegions": changed_regions,
        "gitContext": {
            "repositoryPath": str(context.repository_path),
            "baseBranch": context.base_branch,
            "sourceBranch": context.source_branch,
            "mergeBase": context.merge_base,
            "completeDiff": context.complete_diff,
        },
    }


def resolve_ticket_branches(ticket_metadata: dict | None, configured_base_branch: str, configured_source_branch: str) -> tuple[str, str]:
    ticket = ticket_metadata if isinstance(ticket_metadata, dict) else {}

    base_branch = (
        ticket.get("base_branch")
        or ticket.get("baseBranch")
        or ticket.get("main_branch")
        or ticket.get("mainBranch")
        or configured_base_branch
    )
    source_branch = (
        ticket.get("source_branch")
        or ticket.get("sourceBranch")
        or ticket.get("local_branch")
        or ticket.get("localBranch")
        or ticket.get("ticket_branch")
        or ticket.get("ticketBranch")
        or configured_source_branch
    )

    return str(base_branch).strip(), str(source_branch).strip()
