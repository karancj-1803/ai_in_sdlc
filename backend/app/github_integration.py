"""Controlled Git/GitHub operations for Git-enabled workflow runs."""

from __future__ import annotations

import base64
import hashlib
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests


class GitHubIntegrationError(RuntimeError):
    """A Git or GitHub API operation could not be completed safely."""

    def __init__(self, message: str, *, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class GitHubMergeConflictError(GitHubIntegrationError):
    def __init__(self, message: str, conflicts: list[dict[str, Any]]):
        super().__init__(message)
        self.conflicts = conflicts


def _git_command_environment() -> dict[str, str]:
    environment = os.environ.copy()
    token = environment.get("GITHUB_TOKEN", "").strip()
    if not token:
        return environment

    try:
        config_count = int(environment.get("GIT_CONFIG_COUNT", "0"))
    except ValueError as exc:
        raise GitHubIntegrationError("GIT_CONFIG_COUNT must be a non-negative integer.") from exc
    if config_count < 0:
        raise GitHubIntegrationError("GIT_CONFIG_COUNT must be a non-negative integer.")

    config = [
        ("url.https://github.com/.insteadOf", "git@github.com:"),
        ("url.https://github.com/.insteadOf", "ssh://git@github.com/"),
        (
            "http.https://github.com/.extraheader",
            "AUTHORIZATION: basic "
            + base64.b64encode(f"x-access-token:{token}".encode("utf-8")).decode("ascii"),
        ),
    ]
    for offset, (key, value) in enumerate(config):
        environment[f"GIT_CONFIG_KEY_{config_count + offset}"] = key
        environment[f"GIT_CONFIG_VALUE_{config_count + offset}"] = value
    environment["GIT_CONFIG_COUNT"] = str(config_count + len(config))
    return environment


def _run(command: list[str], *, cwd: Path | None = None, timeout: int = 120) -> str:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    try:
        result = subprocess.run(
            command,
            cwd=str(cwd) if cwd else None,
            env=_git_command_environment(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitHubIntegrationError(
            f"Could not run {Path(command[0]).name}: {exc}"
        ) from exc
    if result.returncode:
        detail = (result.stderr or result.stdout or "No command output").strip()
        if token:
            detail = detail.replace(token, "[REDACTED]")
            encoded_credentials = base64.b64encode(
                f"x-access-token:{token}".encode("utf-8")
            ).decode("ascii")
            detail = detail.replace(encoded_credentials, "[REDACTED]")
        raise GitHubIntegrationError(
            f"{Path(command[0]).name} failed with exit code {result.returncode}: {detail}"
        )
    return result.stdout.strip()


def _run_git(repository: Path, *arguments: str) -> str:
    return _run(["git", "-C", str(repository), *arguments])


def _repository_identity(url: str) -> tuple[str, str]:
    value = url.strip()
    if value.startswith("git@github.com:"):
        path = value.partition(":")[2]
    else:
        parsed = urlparse(value)
        if (
            parsed.scheme != "https"
            or parsed.hostname != "github.com"
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise GitHubIntegrationError("GitHub repository URL must be an HTTPS github.com URL without credentials.")
        path = parsed.path.strip("/")

    if path.endswith(".git"):
        path = path[:-4]
    parts = path.split("/")
    if len(parts) != 2 or not all(re.fullmatch(r"[A-Za-z0-9_.-]+", part) for part in parts):
        raise GitHubIntegrationError("GitHub repository URL must identify exactly one owner and repository.")
    return parts[0].lower(), parts[1].lower()


def _github_api_request(
    method: str,
    path: str,
    *,
    params: dict[str, str] | None = None,
    json_body: dict[str, str] | None = None,
) -> Any:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        raise GitHubIntegrationError(
            "GITHUB_TOKEN must be configured to use GitHub publishing."
        )

    try:
        response = requests.request(
            method,
            f"https://api.github.com{path}",
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            params=params,
            json=json_body,
            timeout=30,
        )
    except requests.RequestException as exc:
        raise GitHubIntegrationError(
            f"GitHub API request failed ({type(exc).__name__})."
        ) from exc

    if not response.ok:
        try:
            error_payload = response.json()
        except ValueError:
            error_payload = {}
        detail = (
            str(error_payload.get("message") or "")
            if isinstance(error_payload, dict)
            else ""
        ) or response.text.strip() or "No response details"
        detail = detail.replace(token, "[REDACTED]")
        raise GitHubIntegrationError(
            f"GitHub API {method.upper()} {path} failed with HTTP "
            f"{response.status_code}: {detail}",
            status_code=response.status_code,
        )

    if response.status_code == 204 or not response.content:
        return None
    try:
        return response.json()
    except ValueError as exc:
        raise GitHubIntegrationError(
            f"GitHub API {method.upper()} {path} returned invalid JSON."
        ) from exc


def _pull_request_number(url: str, owner: str, repository: str) -> int:
    parsed = urlparse(url)
    parts = parsed.path.strip("/").split("/")
    if (
        parsed.scheme != "https"
        or parsed.hostname != "github.com"
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or len(parts) != 4
        or parts[0].lower() != owner
        or parts[1].lower() != repository
        or parts[2] != "pull"
        or not parts[3].isdigit()
    ):
        raise GitHubIntegrationError("The stored pull request URL is not for the configured repository.")
    return int(parts[3])


def _git_blob_side(repository: Path, object_id: str | None) -> dict[str, Any]:
    if not object_id:
        return {"exists": False, "content": None, "binary": False, "truncated": False}

    try:
        result = subprocess.run(
            ["git", "-C", str(repository), "cat-file", "blob", object_id],
            env=_git_command_environment(),
            capture_output=True,
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitHubIntegrationError(
            f"Could not read merge-conflict content ({type(exc).__name__})."
        ) from exc
    if result.returncode:
        raise GitHubIntegrationError(
            f"Could not read merge-conflict content (git exited with code {result.returncode})."
        )

    blob = result.stdout
    if b"\0" in blob[:8192]:
        return {"exists": True, "content": None, "binary": True, "truncated": False}
    max_bytes = 128 * 1024
    truncated = len(blob) > max_bytes
    return {
        "exists": True,
        "content": blob[:max_bytes].decode("utf-8", errors="replace"),
        "binary": False,
        "truncated": truncated,
    }


def _inspect_merge_conflicts(
    repository: Path,
    ticket_branch: str,
    base_branch: str,
    run_id: str,
) -> list[dict[str, Any]]:
    safe_run_id = _safe_component(run_id, "run")
    ticket_ref = f"refs/ai-sdlc/runs/{safe_run_id}/conflict-ticket"
    base_ref = f"refs/ai-sdlc/runs/{safe_run_id}/conflict-base"
    _run_git(
        repository,
        "fetch",
        "--no-tags",
        "origin",
        f"+refs/heads/{ticket_branch}:{ticket_ref}",
        f"+refs/heads/{base_branch}:{base_ref}",
    )

    conflicts = []
    with tempfile.TemporaryDirectory(prefix="ai-sdlc-merge-conflicts-") as temporary_root:
        worktree = Path(temporary_root) / "checkout"
        worktree_added = False
        try:
            _run_git(repository, "worktree", "add", "--detach", str(worktree), ticket_ref)
            worktree_added = True
            merge_error = None
            try:
                _run_git(
                    worktree,
                    "-c",
                    "merge.conflictStyle=diff3",
                    "merge",
                    "--no-commit",
                    "--no-ff",
                    base_ref,
                )
            except GitHubIntegrationError as exc:
                merge_error = exc

            raw_entries = _run_git(worktree, "ls-files", "--unmerged", "-z")
            if not raw_entries:
                if merge_error:
                    raise merge_error
                return []

            entries_by_path: dict[str, dict[str, str]] = {}
            for entry in raw_entries.split("\0"):
                if not entry:
                    continue
                metadata, separator, path = entry.partition("\t")
                fields = metadata.split()
                if not separator or len(fields) != 3:
                    raise GitHubIntegrationError("Git returned malformed merge-conflict entries.")
                _, object_id, stage = fields
                entries_by_path.setdefault(path, {})[stage] = object_id

            for path, stages in sorted(entries_by_path.items()):
                conflicts.append(
                    {
                        "path": path,
                        "ticket": _git_blob_side(worktree, stages.get("2")),
                        "base": _git_blob_side(worktree, stages.get("3")),
                        "ancestor": _git_blob_side(worktree, stages.get("1")),
                    }
                )
        finally:
            if worktree_added:
                _run_git(repository, "worktree", "remove", "--force", str(worktree))

    return conflicts


def _safe_component(value: str, fallback: str) -> str:
    component = re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip()).strip(".-_")
    return component[:60] or fallback


def _require_approved_commit(repository: Path, commit_sha: str) -> None:
    if _run_git(repository, "rev-parse", "--verify", "HEAD") != commit_sha:
        raise GitHubIntegrationError(
            "The ticket branch changed after the approved commit; re-run review before publishing."
        )


def _require_remote_branch_commit(
    repository: Path,
    branch: str,
    commit_sha: str,
) -> None:
    remote_ref = f"refs/heads/{branch}"
    result = _run_git(repository, "ls-remote", "--heads", "origin", remote_ref)
    entries = [line.split() for line in result.splitlines() if line.strip()]
    if (
        len(entries) != 1
        or len(entries[0]) < 2
        or entries[0][0] != commit_sha
        or entries[0][1] != remote_ref
    ):
        raise GitHubIntegrationError(
            "The pushed ticket branch does not match the approved commit; push it again before continuing."
        )


def prepare_git_repository(
    *,
    repository_path: str | Path,
    repository_url: str,
    base_branch: str,
    run_id: str,
) -> dict[str, str]:
    """Synchronize the configured base branch in the clean, shared local checkout."""
    local_repo = Path(repository_path).expanduser().resolve()
    if not local_repo.is_dir():
        raise GitHubIntegrationError(f"Local repository directory does not exist: {local_repo}")
    if not repository_url.strip():
        raise GitHubIntegrationError("GITHUB_REPO_URL must be configured when GitHub integration is enabled.")
    if not base_branch.strip():
        raise GitHubIntegrationError("GITHUB_BASE_BRANCH must be configured when GitHub integration is enabled.")
    if not run_id.strip():
        raise GitHubIntegrationError("Workflow run ID is required for Git operations.")
    if not os.environ.get("GITHUB_TOKEN", "").strip():
        raise GitHubIntegrationError(
            "GITHUB_TOKEN must be configured in the local .env file when GitHub integration is enabled."
        )

    if _run_git(local_repo, "rev-parse", "--is-inside-work-tree") != "true":
        raise GitHubIntegrationError("BASE_ROOT_DIRECTORY must point to a Git working tree.")
    repository_root = _run_git(local_repo, "rev-parse", "--show-toplevel")
    if not repository_root.strip():
        raise GitHubIntegrationError("Could not determine the Git repository root.")
    local_repo = Path(repository_root).expanduser().resolve()
    configured_identity = _repository_identity(repository_url)
    remote_url = _run_git(local_repo, "remote", "get-url", "origin")
    if _repository_identity(remote_url) != configured_identity:
        raise GitHubIntegrationError(
            "The origin remote does not match GITHUB_REPO_URL; refusing to use a different repository."
        )
    _run_git(local_repo, "check-ref-format", "--branch", base_branch)
    if _run_git(local_repo, "status", "--porcelain", "--untracked-files=all"):
        raise GitHubIntegrationError(
            "The local repository has uncommitted or untracked files. Clean it before starting a Git-enabled run; no files were changed."
        )

    safe_run_id = _safe_component(run_id, "run")
    base_ref = f"refs/ai-sdlc/runs/{safe_run_id}/base"
    _run_git(
        local_repo,
        "fetch",
        "--no-tags",
        "origin",
        f"+refs/heads/{base_branch}:{base_ref}",
    )
    base_sha = _run_git(local_repo, "rev-parse", "--verify", f"{base_ref}^{{commit}}")

    branches = _run_git(local_repo, "branch", "--format=%(refname:short)").splitlines()
    if base_branch in branches:
        _run_git(local_repo, "switch", base_branch)
    else:
        _run_git(local_repo, "switch", "--create", base_branch, base_ref)
    _run_git(local_repo, "merge", "--ff-only", base_ref)
    if _run_git(local_repo, "rev-parse", "--verify", "HEAD") != base_sha:
        raise GitHubIntegrationError(
            f"Local {base_branch} does not match origin/{base_branch}. Resolve local commits before starting a Git-enabled run."
        )

    return {
        "repository_path": str(local_repo),
        "workspace_path": str(local_repo),
        "base_branch": base_branch,
        "base_sha": base_sha,
        "repository_url": repository_url,
    }


def create_ticket_branch(
    *,
    repository_path: str | Path,
    ticket_id: str,
    run_id: str,
    branch_prefix: str = "ai-sdlc",
    base_branch: str = "master",
    expected_base_sha: str = "",
) -> str:
    """Create the unique ticket branch in the clean local checkout."""
    repository = Path(repository_path).expanduser().resolve()
    if not repository.is_dir():
        raise GitHubIntegrationError(f"Local repository does not exist: {repository}")
    prefix = "/".join(
        _safe_component(part, "ai-sdlc")
        for part in branch_prefix.strip("/").split("/")
        if part.strip()
    ) or "ai-sdlc"
    ticket = _safe_component(ticket_id, "ticket")
    run_suffix = _safe_component(run_id, "run")[:8]
    branch = f"{prefix}/{ticket}-{run_suffix}"

    _run_git(repository, "check-ref-format", "--branch", branch)
    if _run_git(repository, "status", "--porcelain", "--untracked-files=all"):
        raise GitHubIntegrationError(
            "The local repository has uncommitted or untracked files. No branch was switched."
        )
    current_branch = _run_git(repository, "branch", "--show-current")
    if current_branch == branch:
        return branch
    if current_branch != base_branch:
        raise GitHubIntegrationError(
            f"Expected the configured base branch {base_branch} before branch creation, found {current_branch or 'detached HEAD'}."
        )
    if expected_base_sha and _run_git(repository, "rev-parse", "--verify", "HEAD") != expected_base_sha:
        raise GitHubIntegrationError(
            "The local base branch changed after Code Analysis. Restart the Git-enabled workflow before applying a patch."
        )
    _run_git(repository, "switch", "--create", branch)
    return branch


def run_github_action(action: str, state: dict) -> dict[str, str]:
    """Run one ordered publish action for a fully reviewed and branch-tested ticket."""
    if not state.get("git_integration_enabled"):
        raise GitHubIntegrationError("GitHub publishing is disabled for this workflow run.")
    branch = str(state.get("git_ticket_branch") or "")
    repository = Path(str(state.get("git_repository_path") or "")).expanduser().resolve()
    base_branch = str(state.get("git_base_branch") or "")
    if not branch or not repository.is_dir() or not base_branch:
        raise GitHubIntegrationError("This workflow run has no prepared ticket branch.")
    current_branch = _run_git(repository, "branch", "--show-current")
    if current_branch != branch:
        raise GitHubIntegrationError(
            f"Expected to publish ticket branch {branch}, found {current_branch or 'detached HEAD'}."
        )

    closure = state.get("jira_closure_status")
    report = state.get("stp_execution_report")
    review = state.get("review_feedback")
    if not isinstance(closure, dict) or closure.get("outcome") != "fixed":
        raise GitHubIntegrationError("Publishing is blocked until Jira Closure reports a fixed outcome.")
    if (
        not isinstance(report, dict)
        or report.get("overall_status") != "PASSED"
        or report.get("git_preview_verified") is not True
    ):
        raise GitHubIntegrationError("Publishing is blocked until STP passes against the ticket branch preview.")
    review_result = ""
    if isinstance(review, dict):
        review_result = str(review.get("overallResult") or review.get("overall_result") or "").upper()
    if review_result not in {"PASS", "PASS_WITH_COMMENTS"}:
        raise GitHubIntegrationError("Publishing is blocked until Code Review passes.")

    publish = state.get("git_publish")
    publish = publish if isinstance(publish, dict) else {}

    if action == "commit":
        if publish.get("commit_sha"):
            return {
                "status": "completed",
                "message": "Ticket changes are already committed.",
                "sha": str(publish["commit_sha"]),
            }
        code_patch = state.get("code_patch")
        if not isinstance(code_patch, dict) or code_patch.get("patch_applied") is not True:
            raise GitHubIntegrationError("There is no approved, applied patch to commit.")
        target_root_value = state.get("repo_root")
        if not isinstance(target_root_value, str) or not target_root_value.strip():
            raise GitHubIntegrationError("The configured application directory is missing from workflow state.")
        target_root = Path(target_root_value).expanduser().resolve()
        try:
            target_root.relative_to(repository)
        except ValueError as exc:
            raise GitHubIntegrationError(
                "The configured application directory is outside the Git repository."
            ) from exc
        files = code_patch.get("files_modified")
        hashes = code_patch.get("applied_file_hashes")
        if not isinstance(files, list) or not files:
            raise GitHubIntegrationError("The applied patch does not identify files to commit.")
        if not isinstance(hashes, dict):
            raise GitHubIntegrationError(
                "The applied patch is missing file verification hashes; reapply the approved patch before committing."
            )
        relative_files = []
        for value in files:
            path = Path(str(value)).expanduser().resolve()
            try:
                path.relative_to(target_root)
                relative_files.append(path.relative_to(repository).as_posix())
            except ValueError as exc:
                raise GitHubIntegrationError(
                    "A patch file is outside the configured application directory; refusing to commit it."
                ) from exc
            expected_hash = hashes.get(str(value))
            if not expected_hash or not path.is_file():
                raise GitHubIntegrationError("An approved patch file is missing its verification hash.")
            actual_hash = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual_hash != expected_hash:
                raise GitHubIntegrationError(
                    f"{path.name} changed after review. Re-run Code Development and review before publishing."
                )
        if _run_git(repository, "diff", "--cached", "--name-only"):
            raise GitHubIntegrationError(
                "The repository already has staged changes; unstage them before committing the approved patch."
            )
        _run_git(repository, "add", "--", *relative_files)
        staged = _run_git(repository, "diff", "--cached", "--name-only")
        if not staged:
            raise GitHubIntegrationError("The approved patch has no staged changes to commit.")
        if set(staged.splitlines()) != set(relative_files):
            raise GitHubIntegrationError(
                "The staged files do not exactly match the approved patch; refusing to commit."
            )
        ticket_id = _safe_component(str(state.get("ticket_id") or "ticket"), "ticket")
        summary = str(code_patch.get("summary") or "Apply approved ticket changes")
        message = f"AI SDLC: {ticket_id} - {' '.join(summary.split())[:100]}"
        _run_git(repository, "commit", "-m", message)
        sha = _run_git(repository, "rev-parse", "--verify", "HEAD")
        return {"status": "completed", "message": f"Committed ticket changes as {sha[:12]}.", "sha": sha}

    if action == "push":
        commit_sha = str(publish.get("commit_sha") or "")
        if not commit_sha:
            raise GitHubIntegrationError("Commit the approved ticket changes before pushing.")
        _require_approved_commit(repository, commit_sha)
        repository_url = str(state.get("git_repository_url") or "")
        if not repository_url:
            raise GitHubIntegrationError("The configured GitHub repository URL is missing from workflow state.")
        if _repository_identity(_run_git(repository, "remote", "get-url", "origin")) != _repository_identity(
            repository_url
        ):
            raise GitHubIntegrationError(
                "The origin remote no longer matches the configured GitHub repository; refusing to push."
            )
        _run_git(repository, "push", "--set-upstream", "origin", branch)
        return {"status": "completed", "message": f"Pushed {branch} to origin."}

    if action == "create_pr":
        commit_sha = str(publish.get("commit_sha") or "")
        if not publish.get("pushed") or not commit_sha:
            raise GitHubIntegrationError("Push the ticket branch before creating a pull request.")
        _require_approved_commit(repository, commit_sha)
        _require_remote_branch_commit(repository, branch, commit_sha)
        repository_url = str(state.get("git_repository_url") or "")
        if not repository_url:
            raise GitHubIntegrationError("The configured GitHub repository URL is missing from workflow state.")
        owner, repository_name = _repository_identity(repository_url)
        existing = _github_api_request(
            "GET",
            f"/repos/{owner}/{repository_name}/pulls",
            params={
                "state": "all",
                "head": f"{owner}:{branch}",
                "base": base_branch,
                "per_page": "100",
            },
        )
        if not isinstance(existing, list):
            raise GitHubIntegrationError("GitHub API returned an invalid pull request list.")
        if existing:
            pull_request = existing[0]
            if not isinstance(pull_request, dict):
                raise GitHubIntegrationError("GitHub API returned an invalid pull request entry.")
            if str(pull_request.get("state") or "").lower() == "open":
                existing_url = pull_request.get("html_url")
                existing_number = pull_request.get("number")
                if not existing_url or not isinstance(existing_number, int):
                    raise GitHubIntegrationError("GitHub API returned an incomplete pull request entry.")
                if _pull_request_number(str(existing_url), owner, repository_name) != existing_number:
                    raise GitHubIntegrationError("GitHub API returned an inconsistent pull request entry.")
                return {
                    "status": "completed",
                    "message": f"Pull request already exists: {existing_url}",
                    "url": str(existing_url),
                    "number": str(existing_number),
                }
            raise GitHubIntegrationError("A pull request for this ticket branch already exists but is not open.")
        jira = state.get("jira_raw_data")
        jira = jira if isinstance(jira, dict) else {}
        title = " ".join(str(jira.get("Summary") or f"{state.get('ticket_id')} changes").split())[:200]
        body = str(closure.get("comment") or f"Automated changes for {state.get('ticket_id')}.")
        pull_request = _github_api_request(
            "POST",
            f"/repos/{owner}/{repository_name}/pulls",
            json_body={
                "base": base_branch,
                "head": branch,
                "title": title,
                "body": body,
            },
        )
        if (
            not isinstance(pull_request, dict)
            or not pull_request.get("html_url")
            or not isinstance(pull_request.get("number"), int)
        ):
            raise GitHubIntegrationError("GitHub API returned an invalid pull request response.")
        url = str(pull_request["html_url"])
        number_value = pull_request["number"]
        if _pull_request_number(url, owner, repository_name) != number_value:
            raise GitHubIntegrationError("GitHub API returned an inconsistent pull request response.")
        number = str(number_value)
        return {
            "status": "completed",
            "message": f"Created pull request: {url}",
            "url": url,
            "number": number,
        }

    if action == "merge":
        pull_request_url = str(publish.get("pull_request_url") or "")
        if not pull_request_url:
            raise GitHubIntegrationError("Create the pull request before requesting its merge.")
        commit_sha = str(publish.get("commit_sha") or "")
        if not publish.get("pushed") or not commit_sha:
            raise GitHubIntegrationError("Push the approved ticket commit before requesting its merge.")
        repository_url = str(state.get("git_repository_url") or "")
        if not repository_url:
            raise GitHubIntegrationError("The configured GitHub repository URL is missing from workflow state.")
        owner, repository_name = _repository_identity(repository_url)
        url_number = _pull_request_number(pull_request_url, owner, repository_name)
        stored_number = publish.get("pull_request_number")
        if isinstance(stored_number, bool):
            raise GitHubIntegrationError("The stored pull request number is invalid.")
        if isinstance(stored_number, int):
            if stored_number != url_number:
                raise GitHubIntegrationError("The stored pull request number does not match its URL.")
        elif isinstance(stored_number, str):
            if not stored_number.isdigit() or int(stored_number) != url_number:
                raise GitHubIntegrationError("The stored pull request number does not match its URL.")
        elif stored_number is not None:
            raise GitHubIntegrationError("The stored pull request number is invalid.")
        pull_request_number = url_number
        pull_request = _github_api_request(
            "GET",
            f"/repos/{owner}/{repository_name}/pulls/{pull_request_number}",
        )
        if not isinstance(pull_request, dict):
            raise GitHubIntegrationError("GitHub API returned an invalid pull request response.")
        head = pull_request.get("head")
        base = pull_request.get("base")
        head = head if isinstance(head, dict) else {}
        base = base if isinstance(base, dict) else {}
        head_repo = head.get("repo")
        base_repo = base.get("repo")
        head_repo = head_repo if isinstance(head_repo, dict) else {}
        base_repo = base_repo if isinstance(base_repo, dict) else {}
        expected_full_name = f"{owner}/{repository_name}"
        if (
            head.get("ref") != branch
            or base.get("ref") != base_branch
            or str(head_repo.get("full_name") or "").lower() != expected_full_name
            or str(base_repo.get("full_name") or "").lower() != expected_full_name
            or head.get("sha") != commit_sha
        ):
            raise GitHubIntegrationError(
                "The pull request no longer matches the approved ticket branch, base branch, and commit."
            )
        if pull_request.get("merged") or pull_request.get("merged_at"):
            return {
                "status": "completed",
                "message": f"Pull request is already merged: {pull_request.get('html_url', pull_request_url)}",
                "url": str(pull_request.get("html_url") or pull_request_url),
            }
        if pull_request.get("state") != "open":
            raise GitHubIntegrationError("The pull request is not open and cannot be merged.")
        try:
            merge_result = _github_api_request(
                "PUT",
                f"/repos/{owner}/{repository_name}/pulls/{pull_request_number}/merge",
                json_body={"merge_method": "merge"},
            )
        except GitHubIntegrationError as exc:
            if exc.status_code not in {405, 409}:
                raise
            try:
                conflicts = _inspect_merge_conflicts(
                    repository,
                    branch,
                    base_branch,
                    str(state.get("workflow_run_id") or state.get("ticket_id") or "run"),
                )
            except GitHubIntegrationError as diagnostic_error:
                raise GitHubIntegrationError(
                    f"{exc} Could not inspect the conflicting files: {diagnostic_error}"
                ) from diagnostic_error
            if conflicts:
                raise GitHubMergeConflictError(
                    "GitHub could not merge the pull request. Review the conflicting files and compare the ticket and base versions.",
                    conflicts,
                ) from exc
            raise
        if not isinstance(merge_result, dict) or merge_result.get("merged") is not True:
            raise GitHubIntegrationError("GitHub did not confirm that the pull request was merged.")
        return {
            "status": "completed",
            "message": f"Merged pull request {pull_request_url}.",
            "url": pull_request_url,
        }

    raise GitHubIntegrationError(f"Unsupported GitHub action: {action}")
