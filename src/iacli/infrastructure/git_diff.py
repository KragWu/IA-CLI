"""Diff de la session par Git, sans toucher à l'index, à la réserve (stash) ni à l'historique.

Un état du projet est un *arbre* Git construit dans un index temporaire (`git add -A` puis
`git write-tree`) : il contient les fichiers suivis et non suivis, hors `.gitignore`. Le diff
compare l'arbre pris au départ à celui d'aujourd'hui."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from iacli.domain.workspace_diff import WorkspaceDiffError

_TIMEOUT_SECONDS = 60


class GitWorkspaceDiff:
    """Implémente le port `WorkspaceDiff` avec la commande `git` du système."""

    def __init__(self, workspace: Path) -> None:
        self._workspace = workspace
        self._start_tree: str | None = None

    def snapshot(self) -> None:
        """Mémorise l'état actuel du projet comme point de départ."""
        self._start_tree = self._current_tree()

    def diff(self, stat: bool = False) -> str:
        """Diff unifié depuis l'instantané (résumé avec `stat`) ; vide s'il n'y a rien."""
        if self._start_tree is None:
            raise WorkspaceDiffError("Aucun instantané de départ n'a été pris.")
        current = self._current_tree()
        if current == self._start_tree:
            return ""
        arguments = ["diff", "--no-color", "--no-ext-diff"]
        if stat:
            arguments.append("--stat")
        arguments += [self._start_tree, current]
        return self._git(arguments).rstrip("\n")

    def _current_tree(self) -> str:
        self._git(["rev-parse", "--show-toplevel"], not_a_repository=True)
        with tempfile.TemporaryDirectory() as folder:
            env = {**os.environ, "GIT_INDEX_FILE": str(Path(folder) / "index")}
            self._git(["add", "-A"], env=env)
            return self._git(["write-tree"], env=env).strip()

    def _git(
        self,
        arguments: list[str],
        *,
        env: dict[str, str] | None = None,
        not_a_repository: bool = False,
    ) -> str:
        if shutil.which("git") is None:
            raise WorkspaceDiffError("Git n'est pas installé : /diff est indisponible.")
        try:
            result = subprocess.run(
                [
                    "git",
                    "-C",
                    str(self._workspace),
                    "-c",
                    "core.quotepath=off",
                    *arguments,
                ],
                capture_output=True,
                env=env,
                timeout=_TIMEOUT_SECONDS,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise WorkspaceDiffError(f"Git n'a pas pu s'exécuter : {error}") from error
        if result.returncode != 0:
            if not_a_repository:
                raise WorkspaceDiffError(
                    "Le projet courant n'est pas dans un dépôt Git : /diff est indisponible."
                )
            detail = result.stderr.decode("utf-8", errors="replace").strip()
            raise WorkspaceDiffError(f"git {arguments[0]} a échoué : {detail}")
        return result.stdout.decode("utf-8", errors="replace")
