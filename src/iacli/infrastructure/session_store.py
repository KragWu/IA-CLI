"""Sessions enregistrées, un fichier par session, réservé à son propriétaire.

Deux lignes JSON : l'en-tête, seul lu pour lister les sessions, puis les messages."""

import contextlib
import json
import os
import tempfile
import time
from pathlib import Path

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    ToolMessage,
    messages_from_dict,
    messages_to_dict,
)

from iacli.domain.session import (
    SessionError,
    SessionNotFoundError,
    SessionSummary,
    check_session_id,
)
from iacli.services.session import SavedSession

_VERSION = 1
_HEADER_KEYS = ("workspace", "model", "created_at", "updated_at", "first_request")
# La première demande ne sert qu'à reconnaître la session dans la liste.
_FIRST_REQUEST_LENGTH = 200
# Une invite système venue d'un fichier s'ajouterait à celle de la session.
_MESSAGE_TYPES = (HumanMessage, AIMessage, ToolMessage)


class FileSessionStore:
    """Implémente le port `SessionStore` dans un dossier (`sessions/` de la configuration).

    Le contenu est en clair : messages, réponses et sorties d'outils."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def _path(self, session_id: str) -> Path:
        return self._directory / f"{check_session_id(session_id)}.json"

    def save(self, session: SavedSession) -> None:
        """Remplace le fichier d'un seul coup : une interruption garde l'ancien contenu."""
        path = self._path(session.session_id)
        first_request = next(
            (
                str(message.content)
                for message in session.messages
                if isinstance(message, HumanMessage)
            ),
            "",
        )
        header = {
            "version": _VERSION,
            "id": session.session_id,
            "workspace": session.workspace,
            "model": session.model,
            "created_at": session.created_at,
            "updated_at": session.updated_at,
            "first_request": first_request[:_FIRST_REQUEST_LENGTH],
        }
        # `json.dumps` n'écrit aucun saut de ligne : chaque partie tient sur la sienne.
        content = (
            f"{json.dumps(header)}\n{json.dumps(messages_to_dict(session.messages))}\n"
        )
        self._directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        # `mkstemp` crée le fichier en mode 0600.
        descriptor, temporary = tempfile.mkstemp(dir=self._directory, suffix=".tmp")
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                file.write(content)
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)

    def delete(self, session_id: str) -> None:
        self._path(session_id).unlink(missing_ok=True)

    def purge(self, retention_days: int) -> int:
        """Supprime les sessions non modifiées depuis `retention_days` jours (0 : aucune) et
        renvoie leur nombre. La date du fichier suffit : une session abîmée ou un fichier
        temporaire abandonné partent aussi. Un échec n'empêche pas le chat de démarrer."""
        if retention_days <= 0:
            return 0
        now = time.time()
        removed = 0
        for pattern in ("*.json", "*.tmp"):
            for path in self._directory.glob(pattern):
                with contextlib.suppress(OSError):
                    if now - path.stat().st_mtime > retention_days * 86_400:
                        path.unlink()
                        removed += 1
        return removed

    def load(self, session_id: str) -> SavedSession:
        path = self._path(session_id)
        try:
            with path.open(encoding="utf-8") as file:
                header = _parse_header(file.readline())
                messages = messages_from_dict(json.loads(file.readline()))
            if not all(isinstance(message, _MESSAGE_TYPES) for message in messages):
                raise ValueError("type de message inattendu")
        except FileNotFoundError:
            raise SessionNotFoundError(f"Session introuvable : {session_id}") from None
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            raise SessionError(f"Session {session_id} illisible : {path}") from error
        return SavedSession(
            session_id,
            header["workspace"],
            header["model"],
            header["created_at"],
            header["updated_at"],
            messages,
        )

    def summaries(self) -> list[SessionSummary]:
        """Sessions lisibles, de la plus récente à la plus ancienne, d'après leur en-tête."""
        summaries = []
        for path in self._directory.glob("*.json"):
            try:
                session_id = check_session_id(path.stem)
                with path.open(encoding="utf-8") as file:
                    header = _parse_header(file.readline())
            except (SessionError, OSError, ValueError, KeyError, TypeError):
                continue
            summaries.append(
                SessionSummary(
                    session_id,
                    header["workspace"],
                    header["updated_at"],
                    header["first_request"],
                )
            )
        return sorted(summaries, key=lambda s: s.updated_at, reverse=True)


def _parse_header(line: str) -> dict[str, str]:
    """En-tête d'une session ; `ValueError`, `KeyError` ou `TypeError` s'il est invalide."""
    document = json.loads(line)
    if document["version"] != _VERSION:
        raise ValueError("version de format inconnue")
    header = {key: document[key] for key in _HEADER_KEYS}
    if not all(isinstance(value, str) for value in header.values()):
        raise ValueError("champ qui n'est pas du texte")
    return header
