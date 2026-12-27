"""Retour à un tour de la conversation (`/rewind`), pour les messages et les fichiers."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from itertools import pairwise

REWIND_USAGE = (
    "Usage : /rewind pour lister les tours, /rewind [--mode chat|files|full] N "
    "pour revenir au tour N."
)


class RewindMode(StrEnum):
    """Ce que `/rewind` ramène au tour demandé."""

    CHAT = "chat"  # les messages
    FILES = "files"  # les fichiers
    FULL = "full"  # les deux


REWIND_MODE_LABELS = {
    RewindMode.CHAT: "les messages seulement",
    RewindMode.FULL: "les messages et les fichiers",
    RewindMode.FILES: "les fichiers seulement",
}
TURN_CHOICE_TITLE = "Annuler à partir de quelle demande ? (elle et les suivantes)"
MODE_CHOICE_TITLE = "Que ramener en arrière ?"


class CheckpointError(Exception):
    """Point de restauration impossible ; le message est destiné à l'utilisateur."""


@dataclass(frozen=True, slots=True)
class RewindRequest:
    """`turn` : dernier tour conservé (0 : aucun), None pour le choisir dans la liste.
    `mode` : None s'il n'est pas précisé."""

    turn: int | None
    mode: RewindMode | None = None


@dataclass(frozen=True, slots=True)
class FileChange:
    """Fichier modifié entre deux captures. `before` et `after` identifient un contenu
    (opaque) ; None : le fichier n'existe pas."""

    path: str
    before: str | None
    after: str | None


@dataclass(frozen=True)
class RestorePlan:
    """`targets` : contenu à rétablir par chemin ; `conflicts` : fichiers modifiés par
    ailleurs, laissés tels quels."""

    targets: dict[str, str | None]
    conflicts: list[str]


def parse_rewind(argument: str) -> RewindRequest:
    """Argument de `/rewind` ; `ValueError` (avec l'usage) s'il est invalide."""
    words = argument.split()
    mode = None
    if len(words) >= 2 and words[0] == "--mode" and words[1] in list(RewindMode):
        mode, words = RewindMode(words[1]), words[2:]
    if not words:
        return RewindRequest(None, mode)
    if len(words) != 1 or not words[0].isdecimal():
        raise ValueError(f"Argument inconnu : {argument.strip()}. {REWIND_USAGE}")
    return RewindRequest(int(words[0]), mode)


def plan_restore(
    changes: Sequence[FileChange], current: Mapping[str, str | None]
) -> RestorePlan:
    """Restauration qui annule `changes` (dans l'ordre des tours), vu l'état `current`.

    Un fichier retrouve son contenu d'avant le premier changement. Il y a conflit si son
    contenu a changé entre deux tours ou depuis le dernier : ce travail n'est pas celui
    de l'agent."""
    history: dict[str, list[FileChange]] = {}
    for change in changes:
        history.setdefault(change.path, []).append(change)
    targets: dict[str, str | None] = {}
    conflicts = []
    for path, steps in history.items():
        target = steps[0].before
        if current[path] == target:
            continue
        continuous = all(
            previous.after == following.before
            for previous, following in pairwise(steps)
        )
        if continuous and current[path] == steps[-1].after:
            targets[path] = target
        else:
            conflicts.append(path)
    return RestorePlan(targets, sorted(conflicts))
