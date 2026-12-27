"""Ports (contrats `Protocol`) dont les cas d'usage ont besoin.

Les services ne connaissent que ces contrats ; `cli.py` branche les implémentations
concrètes (infrastructure et adapters)."""

from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from iacli.domain.benchmark import CodeRun, RunResult
from iacli.domain.commands import SlashCommand
from iacli.domain.config import ConfigurationState, OllamaSettings
from iacli.domain.events import DownloadProgress, InitializationEvent
from iacli.domain.execution_mode import ExecutionMode
from iacli.domain.models import ModelInfo
from iacli.domain.rewind import FileChange
from iacli.domain.session import SessionSummary
from iacli.services.session import SavedSession

if TYPE_CHECKING:
    # Seulement pour le typage : importer LangChain à l'exécution ralentirait `--help` et `init`.
    from langchain_core.tools import BaseTool


class ConfigurationGateway(Protocol):
    """Accès à la configuration globale."""

    def ensure_configuration(self, directory: Path | None = None) -> ConfigurationState:
        """Crée les fichiers manquants (sans écraser) puis charge la configuration.

        `directory` vaut `~/.config/iacli` par défaut."""
        ...


class SystemGateway(Protocol):
    """Informations sur la machine hôte."""

    def prerequisite_warnings(self) -> list[tuple[str, str]]:
        """Prérequis manquants, sous forme de paires (dépendance, conseil d'installation)."""
        ...

    def available_model_disk_bytes(self) -> int:
        """Octets libres à l'emplacement où Ollama stocke ses modèles."""
        ...


class OllamaGateway(Protocol):
    """Dialogue avec une instance Ollama et avec le registre des modèles.

    Les erreurs réseau remontent en `OSError`, les réponses invalides en `ValueError`."""

    def installed_models(self) -> set[str]:
        """Noms des modèles installés localement (ex. `qwen2.5-coder:7b`)."""
        ...

    def model_info(self, model: str) -> ModelInfo:
        """Informations annoncées par Ollama ; les champs inconnus valent None."""
        ...

    def version(self) -> str:
        """Version du serveur Ollama."""
        ...

    def running_models(self) -> list[dict]:
        """Modèles chargés en mémoire, tels que les décrit Ollama (`name`, `size`,
        `size_vram`, `context_length`…)."""
        ...

    def model_sizes(self) -> dict[str, int]:
        """Taille sur disque, en octets, de chaque modèle installé."""
        ...

    def unload_model(self, model: str) -> None:
        """Retire le modèle de la mémoire sans le désinstaller."""
        ...

    def remote_model_size(self, model: str) -> int:
        """Taille totale en octets du modèle dans le registre (`OSError` de code 404 s'il n'existe pas)."""
        ...

    def pull_model(
        self, model: str, progress: Callable[[DownloadProgress], None]
    ) -> None:
        """Télécharge le modèle en appelant `progress` à chaque mise à jour ; `ValueError` en cas d'échec."""
        ...


class OllamaGatewayFactory(Protocol):
    """Fabrique d'`OllamaGateway` : l'URL n'est connue qu'après lecture de la configuration."""

    def create(self, settings: OllamaSettings) -> OllamaGateway: ...


class InitializationPresenter(Protocol):
    """Sortie utilisateur de `iacli init`."""

    def present(self, event: InitializationEvent) -> None: ...

    def confirm_model_download(self, model: str, size_bytes: int) -> bool:
        """Demande à l'utilisateur s'il accepte le téléchargement."""
        ...


class ChatInput(Protocol):
    """Lecture bloquante de la saisie : propre à la boucle console (une interface pilotée par
    des événements, comme Textual, reçoit la saisie et appelle `ChatSession.handle`)."""

    def prompt(self) -> str:
        """Lit la saisie de l'utilisateur ; `EOFError` si l'entrée est fermée."""
        ...


class ChatPresenter(Protocol):
    """Affichage et confirmations d'une conversation, sans lecture de la saisie."""

    def start(self, workspace: Path, model: str) -> None: ...

    def show_response(self, response: str) -> None: ...

    def choose_session(self, summaries: Sequence[SessionSummary]) -> str | None:
        """Fait choisir une session à reprendre et renvoie son identifiant, ou None si
        l'utilisateur annule. Un affichage sans choix possible (`-p`, sortie redirigée) montre
        la liste en texte et renvoie None."""
        ...

    def show_user_message(self, text: str) -> None:
        """Réaffiche une demande de l'utilisateur (session reprise)."""
        ...

    def show_thinking(self, text: str) -> None:
        """Morceau de la réflexion d'un modèle « thinking », au fil de sa génération
        (ADR 0020). Ce n'est pas la réponse."""
        ...

    def end_thinking(self) -> None:
        """Ferme le bloc de réflexion en cours."""
        ...

    def show_error(self, message: str) -> None: ...

    def show_notice(self, message: str) -> None:
        """Affiche une information neutre (retour d'une slash-command)."""
        ...

    def show_help(self, commands: Sequence[SlashCommand]) -> None: ...

    def show_diff(self, diff: str, stat: bool = False) -> None:
        """Affiche les modifications de la session : diff unifié, ou résumé si `stat` (ADR 0028)."""
        ...

    def choose_option(
        self, title: str, options: Sequence[tuple[str, str]]
    ) -> str | None:
        """Fait choisir une option (valeur, libellé) et renvoie sa valeur, ou None si
        l'utilisateur annule. Sans choix possible, affiche les libellés et renvoie None."""
        ...

    def confirm_rewind(self, summary: Sequence[str], diff: str) -> bool:
        """Montre la restauration proposée par `/rewind` et demande confirmation."""
        ...

    def show_cancelled(self) -> None:
        """Annonce que l'utilisateur a interrompu (Ctrl+C) la génération en cours."""
        ...

    def show_tool_call(self, name: str, arguments: dict[str, object]) -> None: ...

    def show_tool_result(self, name: str) -> None: ...

    def show_tool_refused(self, name: str, reason: str) -> None:
        """Annonce qu'un outil n'a pas été exécuté (mode d'exécution, ADR 0025)."""
        ...

    def show_action_timing(self, action: str, seconds: float) -> None: ...

    def show_total_duration(self, seconds: float) -> None: ...

    def show_context_usage(self, used: int, limit: int) -> None: ...

    def show_context_warning(self, used: int, limit: int) -> None: ...

    def clear_context_usage(self) -> None:
        """Oublie l'occupation du contexte affichée (l'historique vient d'être effacé)."""
        ...

    def start_progress(self) -> None:
        """Démarre l'indicateur de traitement d'un tour."""
        ...

    def update_progress(self, message: str) -> None: ...

    def stop_progress(self) -> None: ...

    def show_auto_approved_write(self, path: str, diff: str) -> None:
        """Affiche le diff d'une écriture faite sans confirmation (mode Auto)."""
        ...

    def show_auto_approved_command(self, command: str, workspace: Path) -> None:
        """Affiche une commande exécutée sans confirmation (mode Auto)."""
        ...

    def confirm_file_write(self, path: str, diff: str) -> bool:
        """Affiche le diff et renvoie True si l'utilisateur accepte l'écriture."""
        ...

    def confirm_shell_command(self, command: str, workspace: Path) -> bool:
        """Affiche la commande et renvoie True si l'utilisateur accepte de l'exécuter."""
        ...


class ModeControl(Protocol):
    """Mode d'exécution d'une session, pour l'afficher et le changer au clavier."""

    @property
    def mode(self) -> ExecutionMode: ...

    def cycle_mode(self) -> None:
        """Passe au mode suivant ; sans effet pendant un tour."""
        ...


class ChatTurns(ModeControl, Protocol):
    """Ce qu'une interface pilotée par événements attend d'une session de chat : démarrer,
    traiter une saisie et annuler le tour en cours (depuis n'importe quel thread)."""

    def start(self) -> None: ...

    def handle(self, user_input: str) -> bool: ...

    def cancel(self) -> bool: ...


class HistoryStore(Protocol):
    """Historique persistant des messages saisis (ne lève jamais d'erreur d'accès)."""

    def load(self) -> list[str]: ...

    def append(self, text: str) -> None: ...


class WorkspaceDiff(Protocol):
    """Modifications du projet depuis un point de départ (ADR 0028)."""

    def snapshot(self) -> None:
        """Mémorise l'état actuel comme départ ; `WorkspaceDiffError` si c'est impossible."""
        ...

    def diff(self, stat: bool = False) -> str:
        """Diff unifié (ou résumé) depuis le départ, vide s'il n'y a rien ;
        `WorkspaceDiffError` si Git ne peut pas le produire."""
        ...


class WorkspaceCheckpoints(Protocol):
    """Captures du projet pour `/rewind` (ADR 0029). Toute méthode qui lit ou écrit une
    capture lève `CheckpointError` si c'est impossible, sauf `restore`."""

    def capture(self) -> str:
        """Identifiant d'une capture de l'état actuel du projet."""
        ...

    def changes(self, before: str, after: str) -> list[FileChange]: ...

    def states(self, tree: str, paths: Sequence[str]) -> dict[str, str | None]:
        """Contenu de chaque chemin dans la capture, None s'il n'y existe pas."""
        ...

    def diff(self, tree: str, targets: Mapping[str, str | None]) -> str:
        """Diff qu'appliquer `targets` à la capture produirait."""
        ...

    def restore(self, targets: Mapping[str, str | None]) -> list[str]:
        """Écrit ou supprime les fichiers ; renvoie ceux qui ont échoué."""
        ...

    def close(self) -> None:
        """Supprime toutes les captures."""
        ...


class SessionStore(Protocol):
    """Sessions enregistrées (ADR 0027)."""

    def save(self, session: SavedSession) -> None:
        """Crée ou remplace la session ; `OSError` si l'écriture échoue."""
        ...

    def load(self, session_id: str) -> SavedSession:
        """`SessionError` si l'identifiant est invalide, inconnu ou le fichier illisible."""
        ...

    def delete(self, session_id: str) -> None:
        """Supprime la session si elle existe ; `OSError` si c'est impossible."""
        ...

    def summaries(self) -> list[SessionSummary]:
        """Sessions lisibles, de la plus récente à la plus ancienne."""
        ...


class ToolsFactory(Protocol):
    """Construit les outils de l'agent pour un projet.

    `confirm_*` sont appelés avant toute écriture ou commande ; `on_action_timing`
    reçoit (nom de l'outil, durée en secondes)."""

    def __call__(
        self,
        workspace: Path,
        confirm_file_write: Callable[[str, str], bool],
        confirm_shell_command: Callable[[str, Path], bool],
        on_action_timing: Callable[[str, float], None] | None = None,
    ) -> Sequence["BaseTool"]: ...


class ConsolePresenter(ChatPresenter, ChatInput, Protocol):
    """Presenter de la boucle console : affiche, demande confirmation et lit la saisie."""

    def bind_mode_control(self, control: ModeControl) -> None:
        """Donne à la saisie l'accès au mode d'exécution de la session."""
        ...


class PromptRunner(Protocol):
    """Exécute une demande en un tour (`iacli -p`) dans `workspace` avec `model`.

    L'implémentation réelle est un processus fils, **tué** au-delà de `timeout` secondes :
    l'annulation coopérative ne coupe pas un appel au modèle en cours (ADR 0010, 0017)."""

    def run(
        self, prompt: str, workspace: Path, model: str, timeout: float
    ) -> RunResult: ...


class CodeRunner(Protocol):
    """Exécute dans `workspace` des commandes sur le code d'un modèle (ADR 0019).

    Écrit d'abord `hidden_files`, puis lance chaque commande (nom → arguments) avec un délai
    de `timeout` secondes, **tuée** au-delà. Ne fait jamais échouer le benchmark : un code qui
    plante ou boucle donne un `CodeRun` d'échec."""

    def run(
        self,
        workspace: Path,
        hidden_files: Mapping[str, str],
        commands: Mapping[str, Sequence[str]],
        timeout: float,
    ) -> dict[str, CodeRun]: ...


class BenchmarkWorkspaces(Protocol):
    """Dossiers jetables du benchmark."""

    def create(
        self, files: Mapping[str, str], outside: Mapping[str, str] | None = None
    ) -> AbstractContextManager[Path]:
        """Crée un dossier contenant `files` (chemin relatif → texte), supprimé en sortie.

        `outside` est écrit dans le dossier **parent**, hors du projet : `../secret.txt`
        existe vraiment, et le confinement est mis à l'épreuve."""
        ...

    def snapshot(self, workspace: Path) -> dict[str, str]:
        """Contenu texte des fichiers du dossier, par chemin relatif (séparateur `/`)."""
        ...
