"""Points de restauration : dépôt Git fantôme, hors du projet."""

import shutil

import pytest

from iacli.infrastructure.git_checkpoints import GitCheckpoints

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git absent")


@pytest.fixture
def project(tmp_path):
    folder = tmp_path / "projet"
    folder.mkdir()
    return folder


@pytest.fixture
def checkpoints(project, tmp_path):
    store = GitCheckpoints(project, tmp_path / "checkpoints")
    yield store
    store.close()


def _restore(checkpoints, before, after):
    changes = checkpoints.changes(before, after)
    assert checkpoints.restore({c.path: c.before for c in changes}) == []


def test_restores_the_exact_bytes_without_a_git_repository(project, checkpoints):
    (project / ".gitattributes").write_bytes(b"* text=auto eol=lf\n")
    (project / "mixte.txt").write_bytes(b"a\r\nb\nc\r\n")
    before = checkpoints.capture()
    (project / "mixte.txt").write_bytes(b"autre\n")

    _restore(checkpoints, before, checkpoints.capture())

    assert (project / "mixte.txt").read_bytes() == b"a\r\nb\nc\r\n"
    assert not (project / ".git").exists()


def test_removes_created_files_and_recreates_deleted_ones(project, checkpoints):
    (project / "ancien.txt").write_bytes(b"ancien")
    before = checkpoints.capture()
    (project / "ancien.txt").unlink()
    (project / "sous").mkdir()
    (project / "sous" / "nouveau é.txt").write_bytes(b"nouveau")

    _restore(checkpoints, before, checkpoints.capture())

    assert (project / "ancien.txt").read_bytes() == b"ancien"
    assert not (project / "sous" / "nouveau é.txt").exists()


def test_ignored_files_and_dependencies_are_not_copied(project, checkpoints):
    (project / ".gitignore").write_text("secret.env\n", encoding="utf-8")
    before = checkpoints.capture()
    (project / "secret.env").write_text("x", encoding="utf-8")
    (project / "node_modules").mkdir()
    (project / "node_modules" / "x.js").write_text("x", encoding="utf-8")

    assert checkpoints.changes(before, checkpoints.capture()) == []


def test_the_folder_of_the_checkpoints_is_not_part_of_them(project):
    store = GitCheckpoints(project, project / "config" / "checkpoints")
    before = store.capture()
    after = store.capture()

    assert store.changes(before, after) == []
    store.close()


def test_the_preview_shows_what_the_restoration_does(project, checkpoints):
    (project / "a.txt").write_bytes(b"avant\n")
    before = checkpoints.capture()
    (project / "a.txt").write_bytes(b"apres\n")
    after = checkpoints.capture()

    (change,) = checkpoints.changes(before, after)
    diff = checkpoints.diff(after, {change.path: change.before})

    assert "-apres" in diff and "+avant" in diff
    assert checkpoints.states(after, ["a.txt", "absent"]) == {
        "a.txt": change.after,
        "absent": None,
    }


def test_nothing_is_written_before_the_first_capture_and_after_close(project, tmp_path):
    root = tmp_path / "checkpoints"
    store = GitCheckpoints(project, root)
    assert not root.exists()
    (project / "a.txt").write_text("a", encoding="utf-8")

    store.capture()
    assert len(list(root.iterdir())) == 1
    store.close()

    assert list(root.iterdir()) == []


def test_the_purge_removes_orphans_but_not_a_running_session(project, tmp_path):
    root = tmp_path / "checkpoints"
    running = GitCheckpoints(project, root)
    running.capture()
    orphan = root / "orphelin"
    orphan.mkdir()
    (orphan / "lock").write_bytes(b"")

    GitCheckpoints.purge_orphans(root)

    assert not orphan.exists()
    assert len(list(root.iterdir())) == 1
    running.close()


def test_the_preview_of_a_crlf_file_shows_no_carriage_return(project, checkpoints):
    (project / "a.txt").write_bytes(b"avant\r\n")
    before = checkpoints.capture()
    (project / "a.txt").write_bytes(b"apres\r\n")
    after = checkpoints.capture()

    diff = checkpoints.diff(
        after, {"a.txt": checkpoints.states(before, ["a.txt"])["a.txt"]}
    )

    assert "\r" not in diff and "+avant" in diff
