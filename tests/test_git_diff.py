"""Adaptateur Git de `/diff` : instantané de départ puis diff de la session (ADR 0028)."""

import shutil
import subprocess
from pathlib import Path

import pytest

from iacli.domain.workspace_diff import WorkspaceDiffError
from iacli.infrastructure.git_diff import GitWorkspaceDiff

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git absent")


def _git(path: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-C",
            str(path),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.com",
            *args,
        ],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path):
    _git(tmp_path, "init", "-q")
    (tmp_path / "a.txt").write_text("un\n", encoding="utf-8")
    (tmp_path / "b.txt").write_text("deux\n", encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "initial")
    return tmp_path


def test_git_diff_generation_is_empty_before_any_change(repo):
    diff = GitWorkspaceDiff(repo)
    diff.snapshot()

    assert diff.diff() == ""


def test_git_diff_generation_shows_the_changes_made_since_the_snapshot(repo):
    diff = GitWorkspaceDiff(repo)
    diff.snapshot()

    (repo / "a.txt").write_text("un modifié\n", encoding="utf-8")
    (repo / "b.txt").write_text("deux modifié\n", encoding="utf-8")

    result = diff.diff()
    assert "a/a.txt" in result and "b/b.txt" in result
    assert "-un" in result and "+un modifié" in result


def test_changes_already_present_at_the_snapshot_are_not_reported(repo):
    (repo / "a.txt").write_text("déjà modifié\n", encoding="utf-8")
    diff = GitWorkspaceDiff(repo)
    diff.snapshot()

    (repo / "b.txt").write_text("deux modifié\n", encoding="utf-8")

    result = diff.diff()
    assert "b.txt" in result
    assert "a.txt" not in result


def test_new_untracked_files_are_reported(repo):
    diff = GitWorkspaceDiff(repo)
    diff.snapshot()

    (repo / "nouveau.txt").write_text("contenu\n", encoding="utf-8")

    result = diff.diff()
    assert "nouveau.txt" in result and "+contenu" in result


def test_ignored_files_are_not_reported(repo):
    (repo / ".gitignore").write_text("secret.txt\n", encoding="utf-8")
    diff = GitWorkspaceDiff(repo)
    diff.snapshot()

    (repo / "secret.txt").write_text("mot de passe\n", encoding="utf-8")

    assert diff.diff() == ""


def test_stat_summarizes_the_changed_files(repo):
    diff = GitWorkspaceDiff(repo)
    diff.snapshot()
    (repo / "a.txt").write_text("un modifié\n", encoding="utf-8")

    result = diff.diff(stat=True)

    assert "a.txt" in result and "1 file changed" in result
    assert "+un modifié" not in result


def test_the_real_index_and_stash_are_left_untouched(repo):
    (repo / "a.txt").write_text("modifié\n", encoding="utf-8")
    diff = GitWorkspaceDiff(repo)

    diff.snapshot()
    diff.diff()

    status = subprocess.run(
        ["git", "-C", str(repo), "status", "--porcelain"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert status.strip() == "M a.txt"  # modifié, mais pas indexé
    stash = subprocess.run(
        ["git", "-C", str(repo), "stash", "list"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert stash == ""


def test_a_repository_without_commit_is_supported(tmp_path):
    _git(tmp_path, "init", "-q")
    diff = GitWorkspaceDiff(tmp_path)
    diff.snapshot()

    (tmp_path / "x.txt").write_text("x\n", encoding="utf-8")

    assert "+x" in diff.diff()


def test_a_subfolder_of_a_repository_reports_the_whole_repository(repo):
    sub = repo / "sous"
    sub.mkdir()
    diff = GitWorkspaceDiff(sub)
    diff.snapshot()

    (repo / "a.txt").write_text("changé\n", encoding="utf-8")

    assert "a.txt" in diff.diff()


def test_outside_a_repository_the_error_is_readable(tmp_path):
    diff = GitWorkspaceDiff(tmp_path)

    with pytest.raises(WorkspaceDiffError, match="dépôt Git"):
        diff.snapshot()


def test_diff_without_snapshot_is_refused(repo):
    with pytest.raises(WorkspaceDiffError, match="instantané"):
        GitWorkspaceDiff(repo).diff()


def test_missing_git_is_reported(repo, monkeypatch):
    monkeypatch.setattr("iacli.infrastructure.git_diff.shutil.which", lambda _n: None)

    with pytest.raises(WorkspaceDiffError, match="Git"):
        GitWorkspaceDiff(repo).snapshot()
