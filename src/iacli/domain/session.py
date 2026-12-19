"""Sessions enregistrées : identifiant, résumé et erreurs (ADR 0027)."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

# L'identifiant devient un nom de fichier : rien qui permette de sortir du dossier des sessions.
# Longueur de la première demande montrée dans la liste.
_REQUEST_LENGTH = 60
_SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


class SessionError(Exception):
    """Session impossible à lire ou à reprendre ; le message est destiné à l'utilisateur."""


class SessionNotFoundError(SessionError):
    """Aucune session enregistrée sous cet identifiant."""


@dataclass(frozen=True, slots=True)
class SessionSummary:
    """Ce que `/resume` sans argument montre d'une session."""

    session_id: str
    workspace: str
    updated_at: str  # ISO 8601
    first_request: str


def session_list_lines(summaries: Sequence[SessionSummary]) -> list[str]:
    """Liste en texte (en-tête puis une ligne par session), pour les affichages sans choix."""
    return [
        "Sessions de ce projet (/resume identifiant) :",
        *(f"  {format_session_line(summary)}" for summary in summaries),
    ]


def format_session_line(summary: SessionSummary) -> str:
    """Une session sur une ligne : identifiant, date et début de la première demande."""
    request = " ".join(summary.first_request.split())
    if len(request) > _REQUEST_LENGTH:
        request = request[: _REQUEST_LENGTH - 1] + "…"
    date = summary.updated_at.replace("T", " ")[:16]
    return f"{summary.session_id}  {date}  {request}"


def check_session_id(session_id: str) -> str:
    """Renvoie l'identifiant s'il est valide, sinon lève `SessionError`."""
    if not _SESSION_ID.fullmatch(session_id):
        raise SessionError(
            f"Identifiant de session invalide : {session_id} "
            "(lettres, chiffres, « - » et « _ », 64 caractères au plus)."
        )
    return session_id
