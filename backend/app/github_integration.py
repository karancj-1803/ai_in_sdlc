"""Controlled Git/GitHub operations for Git-enabled workflow runs."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlparse

class GitHubIntegrationError(RuntimeError):
    """A Git or GitHub CLI operation could not be completed safely."""


def _github_command_environment() -> dict[str, str]:
    environment = os.environ.copy()
    token = environment.get("GITHUB_TOKEN", "").strip()
    if not token:
        return environment

    environment["GH_TOKEN"] = token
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
            env=_github_command_environment(),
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


def _safe_component(value: str, fallback: str) -> str:
    component = re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip()).strip(".-_")
    return component[:60] or fallback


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

    try:
        _run(["gh", "auth", "status", "--hostname", "github.com"])
    except GitHubIntegrationError as exc:
        raise GitHubIntegrationError(
            "GITHUB_TOKEN is invalid or GitHub CLI authentication failed. Check the token and its repository permissions."
        ) from exc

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
        if not isinstance(files, list) or not files or not isinstance(hashes, dict):
            raise GitHubIntegrationError("The applied patch does not identify files to commit.")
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
        _run_git(repository, "add", "--", *relative_files)
        staged = _run_git(repository, "diff", "--cached", "--name-only", "--", *relative_files)
        if not staged:
            raise GitHubIntegrationError("The approved patch has no staged changes to commit.")
        ticket_id = _safe_component(str(state.get("ticket_id") or "ticket"), "ticket")
        summary = str(code_patch.get("summary") or "Apply approved ticket changes")
        message = f"AI SDLC: {ticket_id} - {' '.join(summary.split())[:100]}"
        _run_git(repository, "commit", "-m", message)
        sha = _run_git(repository, "rev-parse", "--verify", "HEAD")
        return {"status": "completed", "message": f"Committed ticket changes as {sha[:12]}.", "sha": sha}

    if action == "push":
        if not publish.get("commit_sha"):
            raise GitHubIntegrationError("Commit the approved ticket changes before pushing.")
        _run_git(repository, "push", "--set-upstream", "origin", branch)
        return {"status": "completed", "message": f"Pushed {branch} to origin."}

    if action == "create_pr":
        if not publish.get("pushed"):
            raise GitHubIntegrationError("Push the ticket branch before creating a pull request.")
        existing = json.loads(
            _run(
                [
                    "gh",
                    "pr",
                    "list",
                    "--head",
                    branch,
                    "--base",
                    base_branch,
                    "--json",
                    "url,state",
                    "--limit",
                    "1",
                ]
            )
            or "[]"
        )
        if existing:
            pull_request = existing[0]
            if pull_request.get("state") == "OPEN":
                return {
                    "status": "completed",
                    "message": f"Pull request already exists: {pull_request['url']}",
                    "url": str(pull_request["url"]),
                }
            raise GitHubIntegrationError("A pull request for this ticket branch already exists but is not open.")
        jira = state.get("jira_raw_data")
        jira = jira if isinstance(jira, dict) else {}
        title = " ".join(str(jira.get("Summary") or f"{state.get('ticket_id')} changes").split())[:200]
        body = str(closure.get("comment") or f"Automated changes for {state.get('ticket_id')}.")
        url = _run(
            [
                "gh",
                "pr",
                "create",
                "--base",
                base_branch,
                "--head",
                branch,
                "--title",
                title,
                "--body",
                body,
            ]
        )
        return {"status": "completed", "message": f"Created pull request: {url}", "url": url}

    if action == "merge":
        pull_request_url = str(publish.get("pull_request_url") or "")
        if not pull_request_url:
            raise GitHubIntegrationError("Create the pull request before requesting its merge.")
        pull_request = json.loads(
            _run(["gh", "pr", "view", pull_request_url, "--json", "state,mergedAt,url"])
        )
        if pull_request.get("state") == "MERGED" or pull_request.get("mergedAt"):
            return {
                "status": "completed",
                "message": f"Pull request is already merged: {pull_request.get('url', pull_request_url)}",
                "url": str(pull_request.get("url") or pull_request_url),
            }
        _run(["gh", "pr", "merge", pull_request_url, "--merge"])
        return {"status": "completed", "message": f"Merged pull request {pull_request_url}.", "url": pull_request_url}

    raise GitHubIntegrationError(f"Unsupported GitHub action: {action}")
