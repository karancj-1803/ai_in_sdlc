import base64
import hashlib
import json
import os
from pathlib import Path
from unittest.mock import call, patch

from app.github_integration import (
    GitHubIntegrationError,
    _github_command_environment,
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


def test_pat_is_available_to_gh_and_git_without_plaintext_git_header():
    token = "github-pat-for-test"
    with patch.dict(os.environ, {"GITHUB_TOKEN": token}, clear=True):
        environment = _github_command_environment()

    assert environment["GH_TOKEN"] == token
    assert environment["GIT_CONFIG_COUNT"] == "3"
    header = environment["GIT_CONFIG_VALUE_2"]
    encoded_credentials = header.removeprefix("AUTHORIZATION: basic ")
    assert token not in header
    assert base64.b64decode(encoded_credentials).decode("utf-8") == f"x-access-token:{token}"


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
            call(
                tmp_path.resolve(),
                "diff",
                "--cached",
                "--name-only",
                "--",
                "react-bug-demo/src/App.jsx",
            ),
        ]
    )
    assert all("unrelated.js" not in str(git_call) for git_call in run_git.call_args_list)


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


def test_create_pr_requires_successful_push_before_calling_gh(tmp_path: Path):
    state, _ = _publish_state(tmp_path)
    with patch(
        "app.github_integration._run_git",
        return_value=state["git_ticket_branch"],
    ), patch("app.github_integration._run") as run:
        try:
            run_github_action("create_pr", state)
        except GitHubIntegrationError as exc:
            assert "Push the ticket branch" in str(exc)
        else:
            raise AssertionError("A pull request must not be created before pushing.")
    run.assert_not_called()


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


def test_create_pr_and_merge_use_explicit_gh_actions(tmp_path: Path):
    state, _ = _publish_state(
        tmp_path,
        git_publish={"pushed": True},
    )
    pull_request_url = "https://github.com/example/app/pull/12"
    with patch(
        "app.github_integration._run_git",
        return_value=state["git_ticket_branch"],
    ), patch(
        "app.github_integration._run",
        side_effect=["[]", pull_request_url],
    ) as run:
        result = run_github_action("create_pr", state)

    assert result["url"] == pull_request_url
    assert run.call_args_list[1].args[0] == [
        "gh",
        "pr",
        "create",
        "--base",
        "master",
        "--head",
        state["git_ticket_branch"],
        "--title",
        "Fix the app",
        "--body",
        "Problem fixed.",
    ]

    state["git_publish"] = {"pull_request_url": pull_request_url}
    with patch(
        "app.github_integration._run_git",
        return_value=state["git_ticket_branch"],
    ), patch(
        "app.github_integration._run",
        side_effect=[
            json.dumps({"state": "OPEN", "mergedAt": None, "url": pull_request_url}),
            "",
        ],
    ) as run:
        merged = run_github_action("merge", state)

    assert merged["url"] == pull_request_url
    assert run.call_args_list[1].args[0] == [
        "gh",
        "pr",
        "merge",
        pull_request_url,
        "--merge",
    ]
