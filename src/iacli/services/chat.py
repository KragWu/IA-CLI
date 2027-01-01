"""Cas d'usage du chat interactif, piloté par le graphe LangGraph de `agent_graph`."""

import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from threading import Event, Lock
from time import perf_counter
from typing import Any

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from iacli.domain.commands import COMMANDS, InputKind, SlashCommand, parse_input
from iacli.domain.execution_mode import (
    MODE_DESCRIPTIONS,
    ExecutionMode,
    next_mode,
    tool_refusal,
)
from iacli.domain.model_profiles import (
    system_prompt_addendum,
    writes_python_tool_calls,
)
from iacli.domain.rewind import (
    MODE_CHOICE_TITLE,
    REWIND_MODE_LABELS,
    TURN_CHOICE_TITLE,
    CheckpointError,
    RestorePlan,
    RewindMode,
    parse_rewind,
)
from iacli.domain.session import SessionError
from iacli.domain.shell_denylist import denied_command
from iacli.domain.status import format_tokens
from iacli.domain.workspace_diff import WorkspaceDiffError, limit_diff_lines
from iacli.services.agent_graph import AgentState, build_control_graph
from iacli.services.ports import (
    ChatPresenter,
    ConsolePresenter,
    SessionStore,
    ToolsFactory,
    WorkspaceCheckpoints,
    WorkspaceDiff,
)
from iacli.services.rewind import CheckpointJournal
from iacli.services.session import SavedSession
from iacli.services.tool_call_parser import is_tool_call_feedback
from iacli.services.usage import SessionUsage

# Nombre maximal d'exécutions d'outils par tour avant d'abandonner (évite les boucles).
MAX_TOOL_ITERATIONS = 25
# Part de la fenêtre de contexte à partir de laquelle l'utilisateur est alerté.
CONTEXT_WARNING_RATIO = 0.8
# Extrait de l'erreur 400 d'Ollama quand la demande ne tient pas dans `num_ctx`.
_CONTEXT_OVERFLOW = "longer than the context length"
_REMOVED_OUTPUT = "[sortie retirée de l'historique : trop grande pour le contexte]"
# Sessions proposées par `/resume` sans argument.
_LISTED_SESSIONS = 20
# Demandes proposées par `/rewind` sans numéro (`/rewind N` atteint les plus anciennes).
_LISTED_TURNS = 20
# Longueur de la demande montrée pour chaque tour par `/rewind`.
_TURN_TEXT_LENGTH = 60
_DIFF_UNAVAILABLE = "diff> /diff est indisponible dans ce mode."
_DIFF_USAGE = "Usage : /diff, ou /diff --stat pour un résumé."
_SESSIONS_DISABLED = (
    "Les sessions ne sont pas enregistrées : ajoutez save_sessions = true dans la "
    "section [chat] de config.toml."
)


def evaluate_response(state: AgentState) -> bool:
    """Évaluateur de fin de tour : accepte la réponse ou lève une exception.

    Refuse un dernier message qui n'est pas de l'assistant, qui garde des appels
    d'outils en attente ou dont le contenu est vide."""
    response = state["messages"][-1]
    if not isinstance(response, AIMessage):
        raise TypeError("Le modèle n'a pas terminé par un message assistant.")
    if response.tool_calls:
        raise ValueError("Le modèle a terminé avec des appels d'outils en attente.")
    if not response.content:
        raise ValueError("Le modèle a renvoyé une réponse vide.")
    return True


class ChatSession:
    """Une conversation : l'historique, le graphe agent et la gestion des commandes.

    La session ne lit jamais la saisie : c'est à l'appelant (boucle de `run_chat`, ou une
    interface pilotée par événements) de lui transmettre chaque message avec `handle`.
    `cancel` peut être appelé depuis un autre thread pour interrompre le tour en cours.

    `model` doit supporter `bind_tools` (ex. `ChatOllama`). `workspace` est le projet
    courant, `instructions` le contenu d'`IACLI.md` ajouté à l'invite système et
    `context_limit` la fenêtre de contexte en tokens (None : pas d'affichage). `mode` est le
    mode d'exécution de départ (ADR 0025), que `/mode` change en cours de session.
    `shell_denylist` complète la liste noire du mode Auto (ADR 0026). `session_store`
    (None : rien n'est écrit) enregistre l'historique après chaque tour (ADR 0027).
    `workspace_diff` (None : `/diff` indisponible) prend à la création de la session
    l'instantané de départ que `/diff` compare à l'état du projet (ADR 0028).
    `workspace_checkpoints` (None : `/rewind` ne touche que les messages) permet de
    restaurer les fichiers (ADR 0029) ; l'appelant le ferme en fin de session.
    """

    def __init__(
        self,
        model: object,
        workspace: Path,
        instructions: str,
        model_name: str,
        *,
        presenter: ChatPresenter,
        tools_factory: ToolsFactory,
        context_limit: int | None = None,
        mode: ExecutionMode = ExecutionMode.INTERACTIVE,
        shell_denylist: Sequence[str] = (),
        session_store: SessionStore | None = None,
        workspace_diff: WorkspaceDiff | None = None,
        workspace_checkpoints: WorkspaceCheckpoints | None = None,
    ) -> None:
        self._presenter = presenter
        self._journal = (
            CheckpointJournal(workspace_checkpoints)
            if workspace_checkpoints is not None
            else None
        )
        self._session_store = session_store
        self._workspace_diff = workspace_diff
        self._mode = mode
        # Maj+Tab ne mène au mode Auto que si la session a été lancée dans ce mode.
        self._auto_in_cycle = mode is ExecutionMode.AUTO
        self._shell_denylist = tuple(shell_denylist)
        self._workspace = workspace
        self._model_name = model_name
        self._context_limit = context_limit
        tools = tools_factory(
            workspace,
            self._confirm_file_write,
            self._confirm_shell_command,
            presenter.show_action_timing,
        )
        self._graph = build_control_graph(
            model,
            tools,
            evaluate_response,
            max_iterations=MAX_TOOL_ITERATIONS,
            on_agent_timing=lambda elapsed: presenter.show_action_timing(
                "modèle", elapsed
            ),
            on_thinking=presenter.show_thinking,
            on_thinking_end=presenter.end_thinking,
            python_tool_calls=writes_python_tool_calls(model_name),
            tool_refusal=self._refuse_tool,
        )
        # Historique de la conversation, en mémoire. Il n'est écrit sur disque que par
        # `session_store`, si `[chat] save_sessions` est activé (ADR 0027).
        # Complément propre à certains modèles (ADR 0024) ; vide pour les autres, dont
        # l'invite reste identique à l'octet près.
        addendum = system_prompt_addendum(model_name)
        if addendum:
            addendum += "\n\n"
        self._initial_messages: list[BaseMessage] = [
            SystemMessage(
                content=(
                    "Tu es un assistant de programmation local. Réponds en français par défaut. "
                    "Le répertoire de travail est le projet courant. Tu disposes des outils "
                    "suivants :\n"
                    "- read_file : lire un fichier du projet ;\n"
                    "- list_files : lister les fichiers d'un dossier ;\n"
                    "- search_files : rechercher du texte dans le projet ;\n"
                    "- write_file : créer un fichier ou remplacer tout son contenu ;\n"
                    "- edit_file : remplacer un bloc de texte exact (old_string, qui doit "
                    "apparaître une seule fois) par new_string dans un fichier existant ;\n"
                    "- run_shell : exécuter une commande shell.\n"
                    "write_file, edit_file et run_shell demandent une confirmation "
                    "explicite de l'utilisateur, qui voit le diff ou la commande avant de "
                    "valider. Pour créer un fichier, appelle write_file ; pour modifier un "
                    "fichier existant, préfère edit_file (lis le fichier d'abord pour "
                    "copier old_string exactement) et garde write_file pour le réécrire "
                    "en entier. Quand l'utilisateur demande de créer ou de modifier un "
                    "fichier, utilise ces outils : ne colle pas de code dans le chat à la "
                    "place, et ne dis jamais que tu ne peux pas créer de fichiers ni "
                    "exécuter de commandes. "
                    "Quand tu dois utiliser un outil, appelle-le via l'interface d'outils; "
                    "ne renvoie pas un appel d'outil sous forme de JSON dans ta réponse.\n\n"
                    f"{addendum}"
                    f"Instructions globales :\n{instructions}"
                )
            )
        ]
        self._messages = list(self._initial_messages)
        self._new_session()
        self._last_context_tokens: int | None = None
        self._cancel_requested = Event()
        # `_handling` : une saisie est en cours de traitement. Il évite de perdre une annulation
        # demandée juste après `handle` (autre thread) et d'en garder une venue hors traitement.
        self._state_lock = Lock()
        self._handling = False
        self._diff_error: str | None = None
        if workspace_diff is not None:
            try:
                workspace_diff.snapshot()
            except WorkspaceDiffError as error:
                self._diff_error = str(error)

    def start(self) -> None:
        """Affiche l'en-tête de la conversation."""
        self._presenter.start(self._workspace, self._model_name)
        if self._mode is not ExecutionMode.INTERACTIVE:
            self._show_mode()

    def _show_mode(self) -> None:
        self._presenter.show_notice(
            f"mode> {self._mode} : {MODE_DESCRIPTIONS[self._mode]}"
        )

    def _refuse_tool(self, name: str) -> str | None:
        refusal = tool_refusal(self._mode, name)
        if refusal is not None:
            self._presenter.show_tool_refused(name, f"mode {self._mode.title()}")
        return refusal

    def _confirm_file_write(self, path: str, diff: str) -> bool:
        if self._mode is ExecutionMode.AUTO:
            self._presenter.show_auto_approved_write(path, diff)
            accepted = True
        else:
            accepted = self._presenter.confirm_file_write(path, diff)
        if accepted:
            self._checkpoint()
        return accepted

    def _confirm_shell_command(self, command: str, workspace: Path) -> bool:
        accepted = self._approve_shell_command(command, workspace)
        if accepted:
            self._checkpoint()
        return accepted

    def _checkpoint(self) -> None:
        if self._journal is None:
            return
        try:
            self._journal.before_write()
        except CheckpointError as error:
            self._presenter.show_error(
                f"point de restauration impossible, /rewind ne rétablira pas les "
                f"fichiers de ce tour : {error}"
            )

    def _approve_shell_command(self, command: str, workspace: Path) -> bool:
        if self._mode is ExecutionMode.AUTO:
            rule = denied_command(command, self._shell_denylist)
            if rule is None:
                self._presenter.show_auto_approved_command(command, workspace)
                return True
            self._presenter.show_notice(
                f"auto> commande de la liste noire ({rule}) : confirmation requise"
            )
        return self._presenter.confirm_shell_command(command, workspace)

    def _change_mode(self, argument: str) -> None:
        if argument:
            try:
                self._mode = ExecutionMode(argument.casefold())
            except ValueError:
                choices = ", ".join(ExecutionMode)
                self._presenter.show_error(
                    f"Mode inconnu : {argument}. Modes disponibles : {choices}."
                )
                return
        self._show_mode()

    @property
    def mode(self) -> ExecutionMode:
        return self._mode

    def cycle_mode(self) -> None:
        """Passe au mode suivant (Maj+Tab) ; sans effet pendant un tour : ses actions
        gardent le mode sous lequel il a été demandé."""
        with self._state_lock:
            if not self._handling:
                self._mode = next_mode(self._mode, auto_in_cycle=self._auto_in_cycle)

    def cancel(self) -> bool:
        """Demande l'arrêt du tour en cours, à la prochaine étape du graphe.

        Utilisable depuis n'importe quel thread ; sans effet (et renvoie False) quand aucune
        saisie n'est en cours de traitement (`handle`) : l'appelant peut réessayer si son thread
        de travail n'est pas encore entré dans `handle`. Un appel déjà lancé (modèle, commande
        shell) n'est pas interrompu de force."""
        with self._state_lock:
            if self._handling:
                self._cancel_requested.set()
            return self._handling

    def handle(self, user_input: str) -> bool:
        """Traite une saisie (message ou slash-command) ; False quand la session doit se terminer."""
        with self._state_lock:
            self._handling = True
            self._cancel_requested.clear()
        try:
            return self._dispatch(user_input)
        finally:
            with self._state_lock:
                self._handling = False

    def _dispatch(self, user_input: str) -> bool:
        if not user_input.strip():
            return True
        parsed = parse_input(user_input)
        if parsed.kind is InputKind.MESSAGE:
            self._run_turn(_clean_message(user_input))
            return True
        command = parsed.command
        if command is None:
            self._presenter.show_error(
                f"Commande inconnue : {parsed.word}. "
                "Tapez /help pour la liste des commandes."
            )
            return True
        if parsed.kind is InputKind.COMMAND_WITH_ARGUMENTS:
            self._presenter.show_error(
                f"La commande {command.name} n'accepte pas d'argument : "
                "le reste de la saisie n'a pas été envoyé."
            )
            return True
        return self._handle_command(command, parsed.argument)

    def _handle_command(self, command: SlashCommand, argument: str = "") -> bool:
        presenter = self._presenter
        if command.name in {"/exit", "/quit"}:
            self._save()  # sans effet si le dernier tour est déjà enregistré
            return False
        if command.name == "/help":
            presenter.show_help(COMMANDS)
        elif command.name == "/clear":
            self._save()
            self._messages = list(self._initial_messages)
            self._new_session()  # l'ancienne session reste telle quelle
            self._reset_journal()
            self._last_context_tokens = None
            presenter.clear_context_usage()
            presenter.show_notice("Historique effacé")
        elif command.name == "/resume":
            self._resume(argument)
        elif command.name == "/rewind":
            self._rewind(argument)
        elif command.name == "/mode":
            self._change_mode(argument)
        elif command.name == "/diff":
            self._show_diff(argument)
        elif command.name == "/usage":
            presenter.show_notice(self._usage.summary())
        elif command.name == "/context":
            if self._context_limit is None or self._last_context_tokens is None:
                presenter.show_notice("contexte> aucune mesure pour l'instant")
            else:
                presenter.show_context_usage(
                    self._last_context_tokens, self._context_limit
                )
        return True

    def _turn_starts(self) -> list[int]:
        """Index, dans l'historique, de la demande qui ouvre chaque tour."""
        return [
            index
            for index, message in enumerate(self._messages)
            if isinstance(message, HumanMessage) and not is_tool_call_feedback(message)
        ]

    def _rewind(self, argument: str) -> None:
        presenter = self._presenter
        try:
            request = parse_rewind(argument)
        except ValueError as error:
            presenter.show_error(str(error))
            return
        starts = self._turn_starts()
        turn, mode = request.turn, request.mode
        if turn is None:
            turn = self._choose_turn(starts)
            if turn is None:
                return
            if mode is None:
                mode = self._choose_rewind_mode(turn)
                if mode is None:
                    return
        mode = mode or RewindMode.CHAT
        if mode is not RewindMode.CHAT and not self._restore_files(turn):
            return
        if mode is RewindMode.FILES:
            return
        if turn >= len(starts):
            presenter.show_notice(
                f"rewind> aucun message à retirer : la conversation compte "
                f"{len(starts)} tour(s)"
            )
            return
        self._truncate_history(starts[turn])
        presenter.show_notice(
            f"rewind> {len(starts) - turn} tour(s) retiré(s), {turn} conservé(s)"
        )

    def _choose_turn(self, starts: list[int]) -> int | None:
        """Tour à conserver d'après la demande choisie, la plus récente d'abord."""
        if not starts:
            self._presenter.show_notice("rewind> aucun tour dans l'historique")
            return None
        options = []
        for number in range(len(starts), max(len(starts) - _LISTED_TURNS, 0), -1):
            text = " ".join(str(self._messages[starts[number - 1]].content).split())
            if len(text) > _TURN_TEXT_LENGTH:
                text = text[: _TURN_TEXT_LENGTH - 1] + "…"
            options.append((str(number), f"{number}  {text}"))
        chosen = self._presenter.choose_option(TURN_CHOICE_TITLE, options)
        return None if chosen is None else int(chosen) - 1

    def _choose_rewind_mode(self, turn: int) -> RewindMode | None:
        """Ne demande quoi ramener que si des fichiers peuvent l'être."""
        journal = self._journal
        if journal is None or not journal.has_changes(turn):
            return RewindMode.CHAT
        if not journal.can_restore(turn):
            self._presenter.show_notice(
                "rewind> pas de point de restauration : fichiers inchangés"
            )
            return RewindMode.CHAT
        chosen = self._presenter.choose_option(
            MODE_CHOICE_TITLE,
            [(mode.value, label) for mode, label in REWIND_MODE_LABELS.items()],
        )
        return None if chosen is None else RewindMode(chosen)

    def _restore_files(self, turn: int) -> bool:
        """Ramène les fichiers à la fin du tour `turn` ; False si `/rewind` doit s'arrêter
        sans rien changer (impossible ou refusé)."""
        presenter = self._presenter
        journal = self._journal
        if journal is None:
            presenter.show_notice(
                "rewind> restauration des fichiers indisponible dans ce mode"
            )
            return False
        if not journal.can_restore(turn):
            presenter.show_error(
                f"Pas de point de restauration des fichiers pour le tour {turn} "
                "(session reprise ou capture en échec) : utilisez /rewind --mode chat."
            )
            return False
        try:
            plan, diff = journal.plan(turn)
            if not plan.targets:
                self._show_conflicts(plan)
                presenter.show_notice("rewind> aucun fichier à restaurer")
                return True
            if not presenter.confirm_rewind(_restore_summary(plan), diff):
                presenter.show_notice("rewind> annulé, rien n'a été modifié")
                return False
            if journal.plan(turn)[0] != plan:
                presenter.show_error(
                    "Des fichiers ont changé pendant la confirmation : relancez /rewind."
                )
                return False
        except CheckpointError as error:
            presenter.show_error(str(error))
            return False
        failed = journal.restore(turn, plan)
        if failed:
            presenter.show_error(f"Fichiers non restaurés : {', '.join(failed)}")
            return False
        presenter.show_notice(f"rewind> {len(plan.targets)} fichier(s) restauré(s)")
        return True

    def _show_conflicts(self, plan: RestorePlan) -> None:
        for line in _conflict_lines(plan):
            self._presenter.show_notice(line)

    def _reset_journal(self, floor: int = 0) -> None:
        if self._journal is not None:
            self._journal.reset(floor)

    def _truncate_history(self, end: int) -> None:
        self._messages = self._messages[:end]
        self._last_context_tokens = None
        self._presenter.clear_context_usage()
        if len(self._messages) > len(self._initial_messages):
            self._unsaved = True
            self._save()
        else:
            self._forget_saved_session()

    def _forget_saved_session(self) -> None:
        """Un historique vide ne s'enregistre pas : sans suppression, `/resume` ferait
        revenir les tours retirés."""
        self._unsaved = False
        if self._session_store is None:
            return
        try:
            self._session_store.delete(self._session_id)
        except (OSError, SessionError) as error:
            self._presenter.show_error(f"session non supprimée : {error}")

    def _show_diff(self, argument: str) -> None:
        presenter = self._presenter
        if argument not in ("", "--stat"):
            presenter.show_error(f"Argument inconnu : {argument}. {_DIFF_USAGE}")
            return
        if self._workspace_diff is None:
            presenter.show_notice(_DIFF_UNAVAILABLE)
            return
        if self._diff_error is not None:
            presenter.show_error(self._diff_error)
            return
        stat = argument == "--stat"
        try:
            diff = self._workspace_diff.diff(stat=stat)
        except WorkspaceDiffError as error:
            presenter.show_error(str(error))
            return
        if not diff:
            presenter.show_notice(
                "diff> aucune modification depuis le début de la session"
            )
            return
        shown, hidden = limit_diff_lines(diff)
        presenter.show_diff(shown, stat=stat)
        if hidden:
            presenter.show_notice(
                f"diff> {hidden} lignes de plus non affichées : lancez git diff pour tout voir"
            )

    def _new_session(self) -> None:
        self._usage = SessionUsage()
        now = datetime.now()
        self._session_id = f"{now:%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"
        self._created_at = now.isoformat(timespec="seconds")
        self._unsaved = False

    def _save(self) -> None:
        """Enregistre l'historique s'il a changé ; un échec est dit sans fermer la session."""
        if self._session_store is None or not self._unsaved:
            return
        messages = self._messages[len(self._initial_messages) :]
        if not messages:
            return
        saved = SavedSession(
            self._session_id,
            str(self._workspace),
            self._model_name,
            self._created_at,
            datetime.now().isoformat(timespec="seconds"),
            messages,
        )
        try:
            self._session_store.save(saved)
        except (OSError, TypeError, ValueError, SessionError) as error:
            self._presenter.show_error(f"session non enregistrée : {error}")
            return
        self._unsaved = False

    def _resume(self, session_id: str) -> None:
        presenter = self._presenter
        store = self._session_store
        if store is None:
            presenter.show_notice(_SESSIONS_DISABLED)
            return
        if not session_id:
            self._list_sessions(store)
            return
        self._save()
        try:
            saved = store.load(session_id)
        except SessionError as error:
            presenter.show_error(str(error))
            return
        # L'historique parle des fichiers de son projet : ailleurs, il tromperait le modèle.
        if Path(saved.workspace) != self._workspace:
            presenter.show_error(
                f"La session {session_id} appartient au projet {saved.workspace} : "
                "lancez iacli dans ce dossier pour la reprendre."
            )
            return
        self._messages = [*self._initial_messages, *saved.messages]
        self._usage = SessionUsage()
        self._session_id = saved.session_id
        self._created_at = saved.created_at
        self._unsaved = False
        self._reset_journal(floor=len(self._turn_starts()))
        self._last_context_tokens = None
        presenter.clear_context_usage()
        for message in saved.messages:
            _replay_message(message, presenter)
        presenter.show_notice(f"Session {session_id} reprise")
        if saved.model != self._model_name:
            presenter.show_notice(
                f"Elle utilisait le modèle {saved.model} ; la suite utilise "
                f"{self._model_name}."
            )

    def _list_sessions(self, store: SessionStore) -> None:
        summaries = [
            summary
            for summary in store.summaries()
            if Path(summary.workspace) == self._workspace
        ]
        if not summaries:
            self._presenter.show_notice("Aucune session enregistrée pour ce projet.")
            return
        chosen = self._presenter.choose_session(summaries[:_LISTED_SESSIONS])
        if chosen is not None:
            self._resume(chosen)

    def _run_turn(self, user_input: str) -> None:
        presenter = self._presenter
        presenter.start_progress()
        turn_start = len(self._messages)
        if self._journal is not None:
            self._journal.begin_turn(len(self._turn_starts()) + 1)
        outcome = _run_turn(
            self._graph,
            self._messages,
            user_input,
            presenter,
            perf_counter(),
            self._cancel_requested,
            self._usage,
        )
        overflow = outcome.error is not None and _CONTEXT_OVERFLOW in str(outcome.error)
        self._messages = (
            _without_tool_outputs(outcome.messages, turn_start)
            if overflow
            else outcome.messages
        )
        self._unsaved = True
        self._save()
        if self._journal is not None:
            try:
                self._journal.end_turn()
            except CheckpointError as error:
                presenter.show_error(f"point de restauration impossible : {error}")
        # Un tour annulé ne rapporte aucune mesure : elle vient d'un appel interrompu. Son
        # historique garde les outils déjà exécutés (le modèle doit savoir qu'un fichier a été
        # écrit) mais pas l'appel interrompu. Un tour en erreur garde la
        # sienne : elle dit ce que le dernier appel a consommé (et déclenche l'alerte de
        # contexte, utile quand l'erreur vient d'un dépassement de `num_ctx`).
        measure = None if outcome.cancelled else outcome.context_tokens
        if measure is not None:
            self._last_context_tokens = measure
        elif not outcome.cancelled and outcome.error is None:
            # Le tour a réussi mais Ollama n'a rien mesuré : l'historique a grandi, l'ancien
            # chiffre sous-estimerait le contexte.
            self._last_context_tokens = None
            presenter.clear_context_usage()
        if outcome.cancelled:
            presenter.show_cancelled()
        elif overflow:
            presenter.show_error(_overflow_message(self._context_limit))
        elif outcome.error is not None:
            presenter.show_error(str(outcome.error) or type(outcome.error).__name__)
        else:
            presenter.show_response(outcome.response)
        limit = self._context_limit
        if limit is not None and measure is not None:
            presenter.show_context_usage(measure, limit)
            if measure >= limit * CONTEXT_WARNING_RATIO:
                presenter.show_context_warning(measure, limit)


def run_chat(
    model: object,
    workspace: Path,
    instructions: str,
    model_name: str,
    *,
    presenter: ConsolePresenter,
    tools_factory: ToolsFactory,
    context_limit: int | None = None,
    mode: ExecutionMode = ExecutionMode.INTERACTIVE,
    shell_denylist: Sequence[str] = (),
    session_store: SessionStore | None = None,
    workspace_diff: WorkspaceDiff | None = None,
    workspace_checkpoints: WorkspaceCheckpoints | None = None,
) -> None:
    """Boucle de conversation console : une saisie lue sur le presenter, un tour par message.

    La boucle s'arrête sur `/exit`, `/quit`, une fin de fichier ou Ctrl+C à l'invite ;
    une erreur pendant un tour est affichée sans fermer la session.
    """
    session = ChatSession(
        model,
        workspace,
        instructions,
        model_name,
        presenter=presenter,
        tools_factory=tools_factory,
        context_limit=context_limit,
        mode=mode,
        shell_denylist=shell_denylist,
        session_store=session_store,
        workspace_diff=workspace_diff,
        workspace_checkpoints=workspace_checkpoints,
    )
    presenter.bind_mode_control(session)
    session.start()
    while True:
        try:
            user_input = presenter.prompt()
        except (EOFError, KeyboardInterrupt):
            return
        if not session.handle(user_input):
            return


def _conflict_lines(plan: RestorePlan) -> list[str]:
    return [
        f"rewind> conflit, fichier modifié par ailleurs et laissé tel quel : {path}"
        for path in plan.conflicts
    ]


def _restore_summary(plan: RestorePlan) -> list[str]:
    return [
        *(
            f"{'supprimé' if state is None else 'rétabli'} : {path}"
            for path, state in sorted(plan.targets.items())
        ),
        *_conflict_lines(plan),
    ]


def _is_complete_answer(state: AgentState) -> bool:
    """True quand le modèle vient de produire sa réponse finale : plus d'appel d'outil à
    exécuter, aucun appel illisible à corriger. Annuler à ce stade jetterait un travail
    terminé, alors qu'il ne reste qu'à vérifier la réponse."""
    if state.get("error") or state.get("malformed_streak"):
        return False
    last_message = state["messages"][-1]
    return isinstance(last_message, AIMessage) and not last_message.tool_calls


def _clean_message(text: str) -> str:
    """Retire les lignes vides du début et les blancs de la fin d'un message, sans toucher à
    l'indentation de sa première ligne (un bloc de code ou du YAML collé doit rester aligné)."""
    lines = text.splitlines(keepends=True)
    while lines and not lines[0].strip():
        lines.pop(0)
    return "".join(lines).rstrip()


class _TurnCancelled(Exception):
    """Annulation demandée par `ChatSession.cancel` (équivalent d'un Ctrl+C)."""


@dataclass
class _TurnOutcome:
    """Résultat d'un tour : l'historique à conserver et, selon le cas, la réponse ou l'erreur."""

    messages: list[BaseMessage]
    response: str = ""
    error: Exception | None = None
    cancelled: bool = False
    context_tokens: int | None = None


def _run_turn(
    graph: Any,
    messages: list[BaseMessage],
    user_input: str,
    chat_presenter: ChatPresenter,
    request_started: float,
    cancel_requested: Event,
    usage: SessionUsage,
) -> _TurnOutcome:
    """Exécute un tour (une demande de l'utilisateur) et en renvoie le résultat.

    Les messages produits sont présentés au fil de l'eau. Toute erreur ou fermeture de
    l'entrée est capturée dans `_TurnOutcome.error`, et Ctrl+C dans `_TurnOutcome.cancelled`,
    pour que la session continue.
    """
    turn_input = [*messages, HumanMessage(content=user_input)]
    last_messages = turn_input
    produced_state = False
    seen_messages = len(messages) + 1
    failure: Exception | None = None
    cancelled = False
    try:
        try:
            for state in graph.stream(
                {"messages": turn_input},
                config={"max_concurrency": 1, "callbacks": [usage]},
                stream_mode="values",
            ):
                produced_state = True
                last_messages = state["messages"]
                _present_messages(
                    last_messages[seen_messages:],
                    chat_presenter,
                    will_retry=not state.get("error"),
                )
                seen_messages = max(seen_messages, len(last_messages))
                if cancel_requested.is_set() and not _is_complete_answer(state):
                    raise _TurnCancelled
        finally:
            chat_presenter.stop_progress()
            chat_presenter.show_total_duration(perf_counter() - request_started)

        if not produced_state:
            raise RuntimeError("Le graphe agent n'a produit aucun état.")
        content = last_messages[-1].content
        if not isinstance(content, str):
            raise TypeError("Le contenu de la réponse du modèle n'est pas du texte.")
        response = content
    except (KeyboardInterrupt, _TurnCancelled):
        cancelled = True
    except EOFError:
        failure = RuntimeError("L'entrée standard a été fermée pendant le tour.")
    except Exception as error:
        failure = error

    context_tokens = _context_tokens(last_messages, len(messages) + 1)
    if cancelled or failure is not None:
        return _TurnOutcome(
            _without_incomplete_tail(last_messages, turn_start=len(messages)),
            error=failure,
            cancelled=cancelled,
            context_tokens=context_tokens,
        )
    return _TurnOutcome(
        _without_tool_call_feedback(last_messages, start=len(messages) + 1),
        response,
        context_tokens=context_tokens,
    )


def _overflow_message(limit: int | None) -> str:
    size = f" (num_ctx = {format_tokens(limit)})" if limit is not None else ""
    return (
        f"La demande dépasse la fenêtre de contexte du modèle{size}. Demandez une partie "
        "du fichier ou une recherche, tapez /clear pour repartir d'un historique vide, "
        "ou augmentez num_ctx dans config.toml."
    )


def _without_tool_outputs(messages: list[BaseMessage], start: int) -> list[BaseMessage]:
    """Remplace les sorties d'outils du tour (à partir de `start`) : gardées, elles feraient
    échouer aussi tous les tours suivants. Les appels restent : le modèle sait ce qu'il a
    fait, y compris les fichiers écrits."""
    return [
        message.model_copy(update={"content": _REMOVED_OUTPUT})
        if index >= start
        and isinstance(message, ToolMessage)
        and len(str(message.content)) > len(_REMOVED_OUTPUT)
        else message
        for index, message in enumerate(messages)
    ]


def _context_tokens(messages: list[BaseMessage], start: int) -> int | None:
    """Tokens occupés après le dernier appel au modèle du tour (messages[start:]),
    ou None si Ollama n'a rien renvoyé : la sortie sera rejouée au tour suivant."""
    for message in reversed(messages[start:]):
        if isinstance(message, AIMessage) and message.usage_metadata:
            return message.usage_metadata["total_tokens"]
    return None


def _without_tool_call_feedback(
    messages: list[BaseMessage], start: int
) -> list[BaseMessage]:
    """Retire, à partir de `start`, les appels d'outil illisibles du modèle et les
    corrections qui leur répondaient : le modèle les a vus pendant le tour, mais les
    rejouer aux tours suivants gaspille du contexte et l'incite à copier le format raté."""
    kept = list(messages[:start])
    for message in messages[start:]:
        if (
            is_tool_call_feedback(message)
            and len(kept) > start
            and isinstance(kept[-1], AIMessage)
        ):
            kept.pop()
        else:
            kept.append(message)
    return kept


def _without_incomplete_tail(
    messages: list[BaseMessage], turn_start: int
) -> list[BaseMessage]:
    """Retire la fin d'un tour en échec qui laisserait un historique invalide :
    un appel d'outil sans résultat ou une réponse vide du modèle, après avoir retiré
    les échanges d'appels d'outil illisibles. Si le tour n'a rien produit de plus que
    la demande (index turn_start), celle-ci est retirée aussi : elle resterait sans
    réponse et précéderait la demande suivante."""
    kept = _without_tool_call_feedback(messages, start=turn_start + 1)
    while (
        kept
        and isinstance(kept[-1], AIMessage)
        and (kept[-1].tool_calls or not kept[-1].content)
    ):
        kept.pop()
    if len(kept) == turn_start + 1:
        kept.pop()
    return kept


def _present_messages(
    messages: list[BaseMessage],
    chat_presenter: ChatPresenter,
    *,
    will_retry: bool = True,
) -> None:
    """Présente les nouveaux messages du graphe, dans l'ordre.

    Un appel d'outil illisible n'est pas annoncé comme une réponse : seule la
    correction qui le suit informe l'utilisateur que l'agent réessaie. Quand le tour
    est déjà en erreur (`will_retry` faux), il n'y aura pas de réessai : on ne l'annonce pas."""
    for index, message in enumerate(messages):
        has_next = index + 1 < len(messages)
        if has_next and is_tool_call_feedback(messages[index + 1]):
            continue  # appel raté : annoncé par sa correction, pas comme une réponse
        if not will_retry and is_tool_call_feedback(message):
            continue
        _present_message(message, chat_presenter)


def _replay_message(message: BaseMessage, chat_presenter: ChatPresenter) -> None:
    """Réaffiche un message d'une session reprise : demande, réponse ou appel d'outil."""
    if isinstance(message, HumanMessage):
        chat_presenter.show_user_message(str(message.content))
    elif isinstance(message, AIMessage):
        if message.content:
            chat_presenter.show_response(str(message.content))
        for tool_call in message.tool_calls:
            chat_presenter.show_tool_call(tool_call["name"], tool_call["args"])


def _present_message(message: BaseMessage, chat_presenter: ChatPresenter) -> None:
    """Traduit un message du graphe en mise à jour de progression et en lignes d'outils."""
    if isinstance(message, AIMessage) and message.tool_calls:
        tool_names = ", ".join(tool_call["name"] for tool_call in message.tool_calls)
        chat_presenter.update_progress(f"Appel des outils : {tool_names}")
        for tool_call in message.tool_calls:
            chat_presenter.show_tool_call(tool_call["name"], tool_call["args"])
    elif isinstance(message, ToolMessage):
        chat_presenter.update_progress(
            f"Résultat de {message.name} reçu; l'agent poursuit"
        )
        chat_presenter.show_tool_result(message.name or "")
    elif is_tool_call_feedback(message):
        chat_presenter.update_progress("Appel d'outil illisible ; l'agent réessaie")
    elif isinstance(message, AIMessage):
        chat_presenter.update_progress("Préparation de la réponse")
