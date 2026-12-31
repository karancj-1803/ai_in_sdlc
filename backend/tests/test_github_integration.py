import base64
import hashlib
import os
import subprocess
from pathlib import Path
from unittest.mock import Mock, call, patch

from app.github_integration import (
    GitHubIntegrationError,
    GitHubMergeConflictError,
    _github_api_request,
    _git_command_environment,
    _inspect_merge_conflicts,
    _repository_identity,
    create_ticket_branch,
    prepare_git_repository,
    run_github_action,
)


def test_repository_identity_accepts_https_and_ssh_remotes():
    assert _repository_identity("https://github.com/Example/App.git") == ("example", "app")
    assert _repository_identity("git@github.com:Example/App.git") == ("example", "app")


def test_repository_identity_rejects_urls_with_credentials():
    try:
        _repository_identity("https://user:token@github.com/example/app.git")
    except GitHubIntegrationError:
        pass
    else:
        raise AssertionError("Repository URLs with credentials must be rejected.")


def test_pat_is_available_to_git_without_plaintext_git_header():
    token = "github-pat-for-test"
    with patch.dict(os.environ, {"GITHUB_TOKEN": token}, clear=True):
        environment = _git_command_environment()

    assert "GH_TOKEN" not in environment
    assert environment["GIT_CONFIG_COUNT"] == "3"
    header = environment["GIT_CONFIG_VALUE_2"]
    encoded_credentials = header.removeprefix("AUTHORIZATION: basic ")
    assert token not in header
    assert base64.b64decode(encoded_credentials).decode("utf-8") == f"x-access-token:{token}"


def test_github_api_requests_use_the_pat_without_exposing_it():
    token = "github-pat-for-test"
    response = Mock(ok=True, status_code=200, content=b'{"id":1}')
    response.json.return_value = {"id": 1}
    with patch.dict(os.environ, {"GITHUB_TOKEN": token}, clear=True), patch(
        "app.github_integration.requests.request",
        return_value=response,
    ) as request:
        result = _github_api_request("GET", "/repos/example/app")

    assert result == {"id": 1}
    assert request.call_args.kwargs["headers"]["Authorization"] == f"Bearer {token}"
    assert request.call_args.kwargs["headers"]["X-GitHub-Api-Version"] == "2022-11-28"
    assert token not in str(result)


def test_github_api_errors_redact_the_pat():
    token = "github-pat-for-test"
    response = Mock(ok=False, status_code=401, text="")
    response.json.return_value = {"message": f"Rejected {token}"}
    with patch.dict(os.environ, {"GITHUB_TOKEN": token}, clear=True), patch(
        "app.github_integration.requests.request",
        return_value=response,
    ):
        try:
            _github_api_request("GET", "/repos/example/app")
        except GitHubIntegrationError as exc:
            assert token not in str(exc)
            assert "[REDACTED]" in str(exc)
            assert "HTTP 401" in str(exc)
        else:
            raise AssertionError("GitHub API authentication failures must be surfaced.")


def _git(repository: Path, *arguments: str) -> None:
    subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
    )


def test_merge_conflict_inspection_reports_both_branch_contents_without_switching_checkout(tmp_path: Path):
    origin = tmp_path / "origin.git"
    repository = tmp_path / "checkout"
    subprocess.run(["git", "init", "--bare", str(origin)], check=True, capture_output=True)
    subprocess.run(["git", "init", str(repository)], check=True, capture_output=True)
    _git(repository, "config", "user.name", "Test")
    _git(repository, "config", "user.email", "test@example.com")
    _git(repository, "remote", "add", "origin", str(origin))

    conflict_file = repository / "example.txt"
    conflict_file.write_text("common content\n", encoding="utf-8")
    _git(repository, "add", "example.txt")
    _git(repository, "commit", "-m", "common")
    _git(repository, "branch", "-M", "base")
    _git(repository, "push", "-u", "origin", "base")

    ticket_branch = "ai-sdlc/T-1-run"
    _git(repository, "switch", "-c", ticket_branch)
    conflict_file.write_text("ticket branch content\n", encoding="utf-8")
    _git(repository, "commit", "-am", "ticket version")
    _git(repository, "push", "-u", "origin", ticket_branch)

    _git(repository, "switch", "base")
    conflict_file.write_text("base branch content\n", encoding="utf-8")
    _git(repository, "commit", "-am", "base version")
    _git(repository, "push", "origin", "base")

    conflicts = _inspect_merge_conflicts(
        repository,
        ticket_branch,
        "base",
        "run-conflict",
    )

    assert len(conflicts) == 1
    assert conflicts[0]["path"] == "example.txt"
    assert conflicts[0]["ticket"]["content"] == "ticket branch content\n"
    assert conflicts[0]["base"]["content"] == "base branch content\n"
    assert conflicts[0]["ancestor"]["content"] == "common content\n"
    assert _git_output(repository, "branch", "--show-current") == "base"
    assert _git_output(repository, "status", "--porcelain") == ""
    assert len(_git_output(repository, "worktree", "list", "--porcelain").split("worktree ")) - 1 == 1


def _git_output(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def test_git_repository_refuses_to_run_without_a_pat(tmp_path: Path):
    with patch.dict(os.environ, {}, clear=True), patch(
        "app.github_integration._run_git"
    ) as run_git:
        try:
            prepare_git_repository(
                repository_path=tmp_path,
                repository_url="https://github.com/example/app",
                base_branch="master",
                run_id="run-id",
            )
        except GitHubIntegrationError as exc:
            assert "GITHUB_TOKEN must be configured" in str(exc)
        else:
            raise AssertionError("A Git-enabled run must require the configured PAT.")

    run_git.assert_not_called()


def test_git_repository_setup_does_not_require_github_cli(tmp_path: Path):
    repository = tmp_path / "checkout"
    application = repository / "react-bug-demo"
    application.mkdir(parents=True)
    sha = "b" * 40

    with patch.dict(os.environ, {"GITHUB_TOKEN": "test-token"}, clear=True), patch(
        "app.github_integration._run_git",
        side_effect=[
            "true",
            str(repository),
            "https://github.com/example/app.git",
            "",
            "",
            "",
            sha,
            "master",
            "",
            "",
            sha,
        ],
    ) as run_git, patch("app.github_integration._run") as run_command:
        result = prepare_git_repository(
            repository_path=application,
            repository_url="https://github.com/example/app.git",
            base_branch="master",
            run_id="run-123",
        )

    assert result["repository_path"] == str(repository.resolve())
    assert result["workspace_path"] == str(repository.resolve())
    run_command.assert_not_called()
    assert run_git.call_args_list[0] == call(
        application.resolve(),
        "rev-parse",
        "--is-inside-work-tree",
    )
    assert run_git.call_args_list[1].args[0] == application.resolve()
    assert all(git_call.args[0] == repository.resolve() for git_call in run_git.call_args_list[2:])


def test_ticket_branch_is_created_from_the_configured_base_branch(tmp_path: Path):
    with patch(
        "app.github_integration._run_git",
        side_effect=["", "", "master", ""],
    ) as run_git:
        branch = create_ticket_branch(
            repository_path=tmp_path,
            ticket_id="ABC-123",
            run_id="12345678-run",
            base_branch="master",
        )

    assert branch == "ai-sdlc/ABC-123-12345678"
    assert run_git.call_args_list == [
        call(tmp_path.resolve(), "check-ref-format", "--branch", branch),
        call(tmp_path.resolve(), "status", "--porcelain", "--untracked-files=all"),
        call(tmp_path.resolve(), "branch", "--show-current"),
        call(tmp_path.resolve(), "switch", "--create", branch),
    ]


def test_ticket_branch_refuses_to_switch_from_a_non_base_branch(tmp_path: Path):
    with patch(
        "app.github_integration._run_git",
        side_effect=["", "", "existing-branch"],
    ):
        try:
            create_ticket_branch(
                repository_path=tmp_path,
                ticket_id="ABC-123",
                run_id="12345678-run",
                base_branch="master",
            )
        except GitHubIntegrationError as exc:
            assert "Expected the configured base branch" in str(exc)
        else:
            raise AssertionError("Branch creation must refuse a non-base branch.")


def test_ticket_branch_refuses_to_switch_a_dirty_checkout(tmp_path: Path):
    with patch(
        "app.github_integration._run_git",
        side_effect=["", " M src/app.js"],
    ) as run_git:
        try:
            create_ticket_branch(
                repository_path=tmp_path,
                ticket_id="ABC-123",
                run_id="12345678-run",
                base_branch="master",
            )
        except GitHubIntegrationError as exc:
            assert "uncommitted or untracked files" in str(exc)
        else:
            raise AssertionError("Branch creation must refuse a dirty checkout.")

    assert run_git.call_count == 2


def _publish_state(repository: Path, **overrides):
    target_root = repository / "react-bug-demo"
    target_root.mkdir()
    patch_file = target_root / "src" / "App.jsx"
    patch_file.parent.mkdir()
    patch_file.write_text("export const answer = 42;\n", encoding="utf-8")
    state = {
        "git_integration_enabled": True,
        "git_ticket_branch": "ai-sdlc/T-1-12345678",
        "git_repository_path": str(repository),
        "git_repository_url": "https://github.com/example/app.git",
        "git_base_branch": "master",
        "repo_root": str(target_root),
        "ticket_id": "T-1",
        "jira_raw_data": {"Summary": "Fix the app"},
        "jira_closure_status": {"outcome": "fixed", "comment": "Problem fixed."},
        "stp_execution_report": {
            "overall_status": "PASSED",
            "git_preview_verified": True,
        },
        "review_feedback": {"overallResult": "PASS"},
        "code_patch": {
            "patch_applied": True,
            "files_modified": [str(patch_file)],
            "applied_file_hashes": {
                str(patch_file): hashlib.sha256(patch_file.read_bytes()).hexdigest()
            },
            "summary": "Fix app behavior",
        },
    }
    state.update(overrides)
    return state, patch_file


def test_commit_stages_only_hashed_applied_files_under_target_directory(tmp_path: Path):
    state, patch_file = _publish_state(tmp_path)
    other_file = tmp_path / "react-bug-demo" / "src" / "unrelated.js"
    other_file.write_text("unreviewed change\n", encoding="utf-8")
    sha = "a" * 40

    with patch(
        "app.github_integration._run_git",
        side_effect=[
            state["git_ticket_branch"],
            "",
            "",
            patch_file.relative_to(tmp_path).as_posix(),
            "",
            sha,
        ],
    ) as run_git:
        result = run_github_action("commit", state)

    assert result["sha"] == sha
    run_git.assert_has_calls(
        [
            call(tmp_path.resolve(), "add", "--", "react-bug-demo/src/App.jsx"),
            call(tmp_path.resolve(), "diff", "--cached", "--name-only"),
        ]
    )
    assert all("unrelated.js" not in str(git_call) for git_call in run_git.call_args_list)


def test_commit_refuses_to_include_previously_staged_files(tmp_path: Path):
    state, _ = _publish_state(tmp_path)
    with patch(
        "app.github_integration._run_git",
        side_effect=[
            state["git_ticket_branch"],
            "react-bug-demo/src/unrelated.js",
        ],
    ) as run_git:
        try:
            run_github_action("commit", state)
        except GitHubIntegrationError as exc:
            assert "already has staged changes" in str(exc)
        else:
            raise AssertionError("Commit must refuse unrelated staged changes.")

    assert run_git.call_count == 2


def test_commit_refuses_a_patch_file_changed_after_review(tmp_path: Path):
    state, patch_file = _publish_state(tmp_path)
    patch_file.write_text("changed after review\n", encoding="utf-8")

    with patch(
        "app.github_integration._run_git",
        return_value=state["git_ticket_branch"],
    ) as run_git:
        try:
            run_github_action("commit", state)
        except GitHubIntegrationError as exc:
            assert "changed after review" in str(exc)
        else:
            raise AssertionError("Commit must refuse a reviewed file changed after approval.")

    run_git.assert_called_once_with(tmp_path.resolve(), "branch", "--show-current")


def test_publish_requires_a_passed_review_and_verified_branch_preview(tmp_path: Path):
    state, _ = _publish_state(
        tmp_path,
        stp_execution_report={
            "overall_status": "PASSED",
            "git_preview_verified": False,
        },
    )
    with patch(
        "app.github_integration._run_git",
        return_value=state["git_ticket_branch"],
    ) as run_git:
        try:
            run_github_action("commit", state)
        except GitHubIntegrationError as exc:
            assert "branch preview" in str(exc)
        else:
            raise AssertionError("Publishing must require branch-preview verification.")
    run_git.assert_called_once()


def test_git_disabled_run_never_executes_a_publish_command():
    with patch("app.github_integration._run_git") as run_git:
        try:
            run_github_action("commit", {"git_integration_enabled": False})
        except GitHubIntegrationError as exc:
            assert "disabled" in str(exc)
        else:
            raise AssertionError("Git-disabled runs must not publish changes.")
    run_git.assert_not_called()


def test_commit_refuses_files_outside_the_configured_application(tmp_path: Path):
    state, _ = _publish_state(tmp_path)
    outside_file = tmp_path / "notes.txt"
    outside_file.write_text("not an app file\n", encoding="utf-8")
    state["code_patch"]["files_modified"] = [str(outside_file)]
    state["code_patch"]["applied_file_hashes"] = {
        str(outside_file): hashlib.sha256(outside_file.read_bytes()).hexdigest()
    }

    with patch(
        "app.github_integration._run_git",
        return_value=state["git_ticket_branch"],
    ) as run_git:
        try:
            run_github_action("commit", state)
        except GitHubIntegrationError as exc:
            assert "outside the configured application directory" in str(exc)
        else:
            raise AssertionError("Commit must refuse files outside the target application.")

    run_git.assert_called_once_with(tmp_path.resolve(), "branch", "--show-current")


def test_create_pr_requires_successful_push_before_calling_github_api(tmp_path: Path):
    state, _ = _publish_state(tmp_path)
    with patch(
        "app.github_integration._run_git",
        return_value=state["git_ticket_branch"],
    ), patch("app.github_integration._github_api_request") as request:
        try:
            run_github_action("create_pr", state)
        except GitHubIntegrationError as exc:
            assert "Push the ticket branch" in str(exc)
        else:
            raise AssertionError("A pull request must not be created before pushing.")
    request.assert_not_called()


def test_push_requires_a_committed_patch(tmp_path: Path):
    state, _ = _publish_state(tmp_path)
    with patch(
        "app.github_integration._run_git",
        return_value=state["git_ticket_branch"],
    ) as run_git:
        try:
            run_github_action("push", state)
        except GitHubIntegrationError as exc:
            assert "Commit the approved ticket changes" in str(exc)
        else:
            raise AssertionError("A branch must not be pushed before its approved patch is committed.")

    run_git.assert_called_once_with(tmp_path.resolve(), "branch", "--show-current")


def test_push_refuses_a_branch_changed_after_the_approved_commit(tmp_path: Path):
    state, _ = _publish_state(
        tmp_path,
        git_publish={"commit_sha": "a" * 40},
    )
    with patch(
        "app.github_integration._run_git",
        side_effect=[state["git_ticket_branch"], "b" * 40],
    ) as run_git:
        try:
            run_github_action("push", state)
        except GitHubIntegrationError as exc:
            assert "ticket branch changed after the approved commit" in str(exc)
        else:
            raise AssertionError("Push must not publish a branch changed after review.")

    assert run_git.call_count == 2


def test_push_requires_approved_commit_and_matching_origin(tmp_path: Path):
    commit_sha = "a" * 40
    state, _ = _publish_state(
        tmp_path,
        git_publish={"commit_sha": commit_sha},
    )
    with patch(
        "app.github_integration._run_git",
        side_effect=[
            state["git_ticket_branch"],
            commit_sha,
            "https://github.com/example/app.git",
            "",
        ],
    ) as run_git:
        result = run_github_action("push", state)

    assert result["status"] == "completed"
    assert run_git.call_args_list[-1] == call(
        tmp_path.resolve(),
        "push",
        "--set-upstream",
        "origin",
        state["git_ticket_branch"],
    )


def test_merge_requires_a_created_pull_request(tmp_path: Path):
    state, _ = _publish_state(tmp_path)
    with patch(
        "app.github_integration._run_git",
        return_value=state["git_ticket_branch"],
    ), patch("app.github_integration._run") as run:
        try:
            run_github_action("merge", state)
        except GitHubIntegrationError as exc:
            assert "Create the pull request" in str(exc)
        else:
            raise AssertionError("A pull request must exist before merge is requested.")

    run.assert_not_called()


def test_merge_api_conflicts_include_local_file_details(tmp_path: Path):
    state, _ = _publish_state(
        tmp_path,
        git_publish={
            "pull_request_url": "https://github.com/example/app/pull/12",
            "pull_request_number": "12",
            "commit_sha": "a" * 40,
            "pushed": True,
        },
    )
    conflicts = [
        {
            "path": "src/App.jsx",
            "ticket": {"content": "ticket side\n", "exists": True},
            "base": {"content": "base side\n", "exists": True},
            "ancestor": {"content": "common side\n", "exists": True},
        }
    ]
    with patch(
        "app.github_integration._run_git",
        return_value=state["git_ticket_branch"],
    ), patch(
        "app.github_integration._github_api_request",
        side_effect=[
            {
                "state": "open",
                "merged": False,
                "head": {
                    "ref": state["git_ticket_branch"],
                    "sha": "a" * 40,
                    "repo": {"full_name": "example/app"},
                },
                "base": {
                    "ref": "master",
                    "repo": {"full_name": "example/app"},
                },
            },
            GitHubIntegrationError("GitHub reported a merge conflict.", status_code=405),
        ],
    ), patch(
        "app.github_integration._inspect_merge_conflicts",
        return_value=conflicts,
    ) as inspect:
        try:
            run_github_action("merge", state)
        except GitHubMergeConflictError as exc:
            assert exc.conflicts == conflicts
            assert "conflicting files" in str(exc)
        else:
            raise AssertionError("Merge conflicts must include the local file report.")

    inspect.assert_called_once_with(
        tmp_path.resolve(),
        state["git_ticket_branch"],
        "master",
        "T-1",
    )


def test_create_pr_refuses_a_remote_branch_not_at_the_approved_commit(tmp_path: Path):
    commit_sha = "a" * 40
    state, _ = _publish_state(
        tmp_path,
        git_publish={"pushed": True, "commit_sha": commit_sha},
    )
    with patch(
        "app.github_integration._run_git",
        side_effect=[
            state["git_ticket_branch"],
            commit_sha,
            f'{"b" * 40}\trefs/heads/{state["git_ticket_branch"]}',
        ],
    ) as run_git, patch(
        "app.github_integration._github_api_request"
    ) as request:
        try:
            run_github_action("create_pr", state)
        except GitHubIntegrationError as exc:
            assert "does not match the approved commit" in str(exc)
        else:
            raise AssertionError("A pull request must not use a branch changed after pushing.")

    assert run_git.call_count == 3
    request.assert_not_called()


def test_merge_refuses_a_pull_request_for_a_different_ticket_branch(tmp_path: Path):
    state, _ = _publish_state(
        tmp_path,
        git_publish={
            "pull_request_url": "https://github.com/example/app/pull/12",
            "pull_request_number": "12",
            "commit_sha": "a" * 40,
            "pushed": True,
        },
    )
    pull_request = {
        "state": "open",
        "merged": False,
        "head": {
            "ref": "ai-sdlc/OTHER-2-run",
            "sha": "a" * 40,
            "repo": {"full_name": "example/app"},
        },
        "base": {
            "ref": "master",
            "repo": {"full_name": "example/app"},
        },
    }
    with patch(
        "app.github_integration._run_git",
        return_value=state["git_ticket_branch"],
    ), patch(
        "app.github_integration._github_api_request",
        return_value=pull_request,
    ) as request:
        try:
            run_github_action("merge", state)
        except GitHubIntegrationError as exc:
            assert "no longer matches the approved ticket branch" in str(exc)
        else:
            raise AssertionError("Merge must refuse a pull request for another ticket branch.")

    request.assert_called_once_with("GET", "/repos/example/app/pulls/12")


def test_create_pr_and_merge_use_github_rest_api(tmp_path: Path):
    state, _ = _publish_state(
        tmp_path,
        git_publish={"pushed": True, "commit_sha": "a" * 40},
    )
    pull_request_url = "https://github.com/example/app/pull/12"
    with patch(
        "app.github_integration._run_git",
        side_effect=[
            state["git_ticket_branch"],
            "a" * 40,
            f'{"a" * 40}\trefs/heads/{state["git_ticket_branch"]}',
        ],
    ), patch(
        "app.github_integration._github_api_request",
        side_effect=[
            [],
            {"number": 12, "html_url": pull_request_url},
        ],
    ) as request:
        result = run_github_action("create_pr", state)

    assert result["url"] == pull_request_url
    assert result["number"] == "12"
    assert request.call_args_list == [
        call(
            "GET",
            "/repos/example/app/pulls",
            params={
                "state": "all",
                "head": f"example:{state['git_ticket_branch']}",
                "base": "master",
                "per_page": "100",
            },
        ),
        call(
            "POST",
            "/repos/example/app/pulls",
            json_body={
                "base": "master",
                "head": state["git_ticket_branch"],
                "title": "Fix the app",
                "body": "Problem fixed.",
            },
        ),
    ]

    state["git_publish"] = {
        "pull_request_url": pull_request_url,
        "pull_request_number": "12",
        "commit_sha": "a" * 40,
        "pushed": True,
    }
    with patch(
        "app.github_integration._run_git",
        return_value=state["git_ticket_branch"],
    ), patch(
        "app.github_integration._github_api_request",
        side_effect=[
            {
                "state": "open",
                "merged": False,
                "html_url": pull_request_url,
                "head": {
                    "ref": state["git_ticket_branch"],
                    "sha": "a" * 40,
                    "repo": {"full_name": "example/app"},
                },
                "base": {
                    "ref": "master",
                    "repo": {"full_name": "example/app"},
                },
            },
            {"merged": True, "sha": "a" * 40, "message": "Pull Request successfully merged"},
        ],
    ) as request:
        merged = run_github_action("merge", state)

    assert merged["url"] == pull_request_url
    assert request.call_args_list == [
        call("GET", "/repos/example/app/pulls/12"),
        call(
            "PUT",
            "/repos/example/app/pulls/12/merge",
            json_body={"merge_method": "merge"},
        ),
    ]
