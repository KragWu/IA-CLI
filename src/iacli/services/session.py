"""État d'une conversation tel qu'il est enregistré puis repris."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # Seulement pour le typage : LangChain n'est pas importé au démarrage.
    from langchain_core.messages import BaseMessage


@dataclass
class SavedSession:
    """Historique d'une conversation, sans l'invite système (reconstruite à la reprise)."""

    session_id: str
    workspace: str
    model: str
    created_at: str  # ISO 8601
    updated_at: str  # ISO 8601
    messages: "list[BaseMessage]"
