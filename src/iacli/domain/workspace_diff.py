"""Diff des modifications d'une session (ADR 0028)."""

# Au-delà, `/diff` coupe l'affichage et renvoie à `git diff` : le diff n'est pas envoyé au
# modèle, cette limite ne protège que le terminal.
MAX_DIFF_LINES = 2000


class WorkspaceDiffError(Exception):
    """Diff impossible (pas de dépôt Git, Git absent…) ; le message est destiné à l'utilisateur."""


def limit_diff_lines(diff: str, max_lines: int = MAX_DIFF_LINES) -> tuple[str, int]:
    """Début de `diff` limité à `max_lines` lignes, et nombre de lignes retirées (0 si rien)."""
    lines = diff.splitlines()
    if len(lines) <= max_lines:
        return diff, 0
    return "\n".join(lines[:max_lines]), len(lines) - max_lines
