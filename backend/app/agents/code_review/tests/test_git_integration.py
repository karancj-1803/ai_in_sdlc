from pathlib import Path
import subprocess

from code_review_agent.git_integration import (
    GitIntegrationError,
    GitReviewConfig,
    build_git_review_payload,
    collect_git_review,
    resolve_ticket_branches,
)


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def test_git_collector_reads_before_and_after_from_two_branches(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init")
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "config", "user.name", "Test User")

    codebase = repo / "src"
    codebase.mkdir()
    old_file = codebase / "sample.asp"
    old_file.write_text('Dim id\nid = Request("ID")\n', encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "base")
    git(repo, "branch", "-M", "main")

    git(repo, "switch", "-c", "issue-123")
    old_file.write_text('Dim id\nid = Request.QueryString("ID")\nIf IsNumeric(id) Then\n', encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "fix")

    context = collect_git_review(GitReviewConfig(
        repository_path=repo,
        codebase_folder="src",
        base_branch="main",
        source_branch="issue-123",
    ))

    assert len(context.changed_files) == 1
    change = context.changed_files[0]
    assert change.path == "src/sample.asp"
    assert 'Request("ID")' in change.before_code
    assert "IsNumeric(id)" in change.after_code
    assert change.patch

    payload = build_git_review_payload(context)
    assert payload["changedRegion"]["file"] == "src/sample.asp"
    assert len(payload["changedRegions"]) == 1


def test_git_collector_rejects_missing_placeholder_branch(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init")

    try:
        collect_git_review(GitReviewConfig(
            repository_path=repo,
            base_branch="<MAIN_BRANCH>",
            source_branch="<LOCAL_BRANCH>",
        ))
    except GitIntegrationError as exc:
        assert "branch is not configured" in str(exc)
    else:
        raise AssertionError("Expected placeholder branch validation")


def test_ticket_metadata_overrides_configured_branches():
    branches = resolve_ticket_branches(
        {
            "ticket_id": "BUG-NEW-200",
            "base_branch": "main",
            "source_branch": "BUG-NEW-200",
        },
        "feat_code_review_enhancement",
        "BUG-FLTR-101",
    )

    assert branches == ("main", "BUG-NEW-200")
