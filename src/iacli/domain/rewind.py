"""Retour à un tour de la conversation (`/rewind`)."""

from dataclasses import dataclass

REWIND_USAGE = (
    "Usage : /rewind pour lister les tours, /rewind N pour garder les tours 1 à N."
)


@dataclass(frozen=True, slots=True)
class RewindRequest:
    """`turn` : dernier tour conservé (0 : aucun), None pour lister les tours."""

    turn: int | None


def parse_rewind(argument: str) -> RewindRequest:
    """Argument de `/rewind` ; `ValueError` (avec l'usage) s'il est invalide."""
    words = argument.split()
    if not words:
        return RewindRequest(None)
    if len(words) != 1 or not words[0].isdecimal():
        raise ValueError(f"Argument inconnu : {argument.strip()}. {REWIND_USAGE}")
    return RewindRequest(int(words[0]))
