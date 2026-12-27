"""Points de restauration dans un dépôt Git *fantôme*, rangé hors du projet (ADR 0029).

`--git-dir` désigne un dépôt propre à la session, `--work-tree` le projet : aucun dépôt
n'est requis dans le projet, et le sien (index, historique, réserve) n'est jamais touché.
Un fichier verrouillé distingue le dossier d'une session en cours d'un dossier orphelin."""

import os
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import IO

from iacli.domain.rewind import CheckpointError, FileChange

_TIMEOUT_SECONDS = 60
# Dossiers générés, même sans `.gitignore` : les copier serait long et inutile.
_EXCLUDED = (
    "node_modules/",
    ".venv/",
    "venv/",
    "__pycache__/",
    ".mypy_cache/",
    ".pytest_cache/",
    ".ruff_cache/",
)
# Les octets sont copiés tels quels, quel que soit le `.gitattributes` du projet.
_ATTRIBUTES = "* -text -filter -ident -working-tree-encoding\n"
_GIT_VARIABLES = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_COMMON_DIR",
)
_FILE_MODES = ("100644", "100755")
_SUBMODULE = "160000"
_ABSENT = "000000"
# Un dossier sans verrou peut être en train de naître dans une autre fenêtre.
_UNLOCKED_GRACE_SECONDS = 60


class GitCheckpoints:
    """Implémente le port `WorkspaceCheckpoints`. Un contenu est noté « mode empreinte ».

    Rien n'est écrit avant la première capture ; `close` supprime tout."""

    def __init__(self, workspace: Path, root: Path) -> None:
        self._workspace = workspace
        self._root = root
        self._folder: Path | None = None
        self._lock: IO[bytes] | None = None

    def capture(self) -> str:
        try:
            self._open()
        except OSError as error:
            raise CheckpointError(f"dossier de restauration : {error}") from error
        self._git(["add", "-A"])
        return self._text(["write-tree"]).strip()

    def changes(self, before: str, after: str) -> list[FileChange]:
        fields = self._text(
            ["diff-tree", "-r", "-z", "--no-renames", before, after]
        ).split("\0")
        changes = []
        for header, path in zip(fields[::2], fields[1::2], strict=False):
            old_mode, new_mode, old, new, _ = header.lstrip(":").split()
            if _SUBMODULE in (old_mode, new_mode):
                continue
            changes.append(
                FileChange(path, _state(old_mode, old), _state(new_mode, new))
            )
        return changes

    def states(self, tree: str, paths: Sequence[str]) -> dict[str, str | None]:
        found = {}
        for entry in self._text(["ls-tree", "-r", "-z", tree]).split("\0"):
            if entry:
                description, path = entry.split("\t", 1)
                mode, _, sha = description.split()
                found[path] = f"{mode} {sha}"
        return {path: found.get(path) for path in paths}

    def diff(self, tree: str, targets: Mapping[str, str | None]) -> str:
        with tempfile.TemporaryDirectory() as folder:
            index = str(Path(folder) / "index")
            self._git(["read-tree", tree], index=index)
            for path, state in targets.items():
                if state is None:
                    self._git(["update-index", "--force-remove", path], index=index)
                else:
                    mode, sha = state.split()
                    entry = f"{mode},{sha},{path}"
                    self._git(
                        ["update-index", "--add", "--cacheinfo", entry], index=index
                    )
            target = self._text(["write-tree"], index=index).strip()
        arguments = ["diff", "--no-color", "--no-ext-diff", "--no-textconv"]
        # Affichage seul : le retour chariot des lignes CRLF apparaîtrait en `\x0d`.
        diff = self._text([*arguments, tree, target])
        return diff.replace("\r\n", "\n").rstrip("\n")

    def restore(self, targets: Mapping[str, str | None]) -> list[str]:
        """Rétablit chaque fichier et renvoie ceux qui n'ont pas pu l'être."""
        failed = []
        root = self._workspace.resolve()
        for name, state in targets.items():
            path = self._workspace / name
            try:
                # Un lien symbolique apparu depuis ne doit pas mener hors du projet.
                if path.is_symlink() or not path.parent.resolve().is_relative_to(root):
                    failed.append(name)
                elif state is None:
                    path.unlink(missing_ok=True)
                else:
                    mode, sha = state.split()
                    if mode not in _FILE_MODES:
                        failed.append(name)
                        continue
                    content = self._git(["cat-file", "blob", sha])
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(content)
                    _set_executable(path, mode == "100755")
            except (OSError, CheckpointError):
                failed.append(name)
        return failed

    def close(self) -> None:
        if self._lock is not None:
            self._lock.close()
            self._lock = None
        if self._folder is not None:
            _remove(self._folder)
            self._folder = None

    @staticmethod
    def purge_orphans(root: Path) -> None:
        """Supprime les dossiers laissés par des sessions arrêtées brutalement."""
        if not root.is_dir():
            return
        for folder in root.iterdir():
            try:
                if folder.is_symlink() or not folder.is_dir():
                    continue
                lock = folder / "lock"
                if lock.exists():
                    with lock.open("r+b") as file:
                        if not _acquire(file):
                            continue
                elif time.time() - folder.stat().st_mtime < _UNLOCKED_GRACE_SECONDS:
                    continue
                _remove(folder)
            except OSError:
                continue  # nouvel essai au prochain lancement

    def _open(self) -> None:
        if self._folder is not None:
            return
        if shutil.which("git") is None:
            raise CheckpointError("Git n'est pas installé.")
        folder = self._root / secrets.token_hex(8)
        folder.mkdir(mode=0o700, parents=True)
        self._lock = (folder / "lock").open("w+b")
        _acquire(self._lock)
        self._folder = folder
        try:
            self._create_repository(folder / "repo")
        except (OSError, CheckpointError):
            self.close()
            raise

    def _create_repository(self, repository: Path) -> None:
        self._git(["init", "-q"])
        excluded = list(_EXCLUDED)
        workspace = self._workspace.resolve()
        root = self._root.resolve()
        if root.is_relative_to(workspace):
            excluded.append(f"/{root.relative_to(workspace).as_posix()}/")
        project_excludes = workspace / ".git" / "info" / "exclude"
        if project_excludes.is_file():
            excluded.append(project_excludes.read_text("utf-8", errors="replace"))
        info = repository / "info"
        info.mkdir(exist_ok=True)
        (info / "exclude").write_text("\n".join(excluded) + "\n", encoding="utf-8")
        (info / "attributes").write_text(_ATTRIBUTES, encoding="utf-8")

    def _git(self, arguments: list[str], *, index: str | None = None) -> bytes:
        assert self._folder is not None
        env = {k: v for k, v in os.environ.items() if k not in _GIT_VARIABLES}
        if index is not None:
            env["GIT_INDEX_FILE"] = index
        command = [
            "git",
            f"--git-dir={self._folder / 'repo'}",
            f"--work-tree={self._workspace.resolve()}",
            "-c",
            "core.bare=false",
            "-c",
            "core.autocrlf=false",
            "-c",
            "core.safecrlf=false",
            "-c",
            "core.quotepath=off",
            "-c",
            "core.longpaths=true",
            *arguments,
        ]
        try:
            result = subprocess.run(
                command,
                cwd=self._workspace,
                capture_output=True,
                env=env,
                timeout=_TIMEOUT_SECONDS,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise CheckpointError(f"Git n'a pas pu s'exécuter : {error}") from error
        if result.returncode != 0:
            detail = result.stderr.decode("utf-8", errors="replace").strip()
            raise CheckpointError(f"git {arguments[0]} a échoué : {detail}")
        return result.stdout

    def _text(self, arguments: list[str], *, index: str | None = None) -> str:
        return self._git(arguments, index=index).decode(
            "utf-8", errors="surrogateescape"
        )


def _state(mode: str, sha: str) -> str | None:
    return None if mode == _ABSENT else f"{mode} {sha}"


def _set_executable(path: Path, executable: bool) -> None:
    mode = stat.S_IMODE(path.stat().st_mode)
    bits = stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
    path.chmod(mode | bits if executable else mode & ~bits)


def _acquire(file: IO[bytes]) -> bool:
    """Verrou exclusif sans attente, libéré à la fermeture ou à la mort du processus."""
    try:
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _remove(folder: Path) -> None:
    """Git crée ses objets en lecture seule, ce qui bloque la suppression sous Windows."""
    for current, _, names in os.walk(folder):
        for name in names:
            path = Path(current) / name
            try:
                if not path.is_symlink():
                    path.chmod(stat.S_IMODE(path.stat().st_mode) | stat.S_IWRITE)
            except OSError:
                continue
    shutil.rmtree(folder, ignore_errors=True)
