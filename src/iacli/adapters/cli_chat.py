"""Adapter console du chat : invite, affichage, confirmations et indicateur animé."""

import json
import shutil
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from threading import Event, Lock, RLock, Thread
from time import perf_counter
from typing import TextIO

from iacli.domain.commands import SlashCommand
from iacli.domain.execution_mode import ExecutionMode
from iacli.domain.session import SessionSummary, session_list_lines
from iacli.domain.status import (
    PromptStatus,
    context_percent,
    format_duration,
    format_tokens,
)
from iacli.domain.terminal_style import (
    BLUE,
    CYAN,
    GREY,
    ORANGE,
    RED,
    YELLOW,
    progress_color,
    tint,
)
from iacli.domain.text import neutralize_control_characters as safe
from iacli.domain.workspace_diff import limit_diff_lines
from iacli.services.ports import ModeControl

# Préfixe des réponses de l'agent ; le rendu markdown en tient compte pour sa largeur.
RESPONSE_PREFIX = "iacli> "
# Colonnes réservées au rendu markdown : le préfixe, plus une colonne libre (écrire dans la
# dernière colonne provoque, dans certains terminaux, un retour à la ligne en trop).
RESPONSE_MARGIN = len(RESPONSE_PREFIX) + 1
# Préfixe de la réflexion d'un modèle « thinking » ; ses lignes suivantes s'alignent après.
THINKING_PREFIX = "réflexion> "


def _write_to_stdout(text: str) -> None:
    """Écrit sans saut de ligne et vide le tampon : le texte doit apparaître au fil de l'eau."""
    sys.stdout.write(text)
    sys.stdout.flush()


def _render_or_plain(render: Callable[[str], str], text: str) -> str:
    """Texte rendu ; en cas d'échec du rendu, le texte brut : une réponse n'est jamais perdue."""
    try:
        return render(text)
    except Exception:
        return text


class CliChatPresenter:
    """Implémente le port `ChatPresenter` pour un terminal.

    Les lignes de résultat vont sur la sortie `output_fn` (stdout) ; l'indicateur
    animé s'écrit sur `progress_stream` (stderr) et seulement si c'est un terminal
    interactif. `input_fn`, `output_fn`, `render_markdown` et `render_diff` (rendu des
    réponses et des diffs, brut si absent) sont injectables pour les tests.
    """

    def __init__(
        self,
        input_fn: Callable[[str], str] = input,
        output_fn: Callable[[str], None] = print,
        progress_stream: TextIO = sys.stderr,
        render_markdown: Callable[[str], str] | None = None,
        render_diff: Callable[[str], str] | None = None,
        prompt_fn: Callable[[str], str] | None = None,
        write_fn: Callable[[str], None] = _write_to_stdout,
        colors: bool = False,
        choose_session_fn: Callable[[Sequence[SessionSummary]], str | None]
        | None = None,
        choose_option_fn: (
            Callable[[str, Sequence[tuple[str, str]]], str | None] | None
        ) = None,
        pager: Callable[[str], None] | None = None,
        page_height: Callable[[], int] = lambda: shutil.get_terminal_size().lines,
    ) -> None:
        self._choose_session = choose_session_fn
        self._choose_option = choose_option_fn
        self._pager = pager
        self._page_height = page_height
        self._write = write_fn
        self._colors = colors
        self._thinking = False
        self._progress_paused_for_thinking = False
        self._prompt_fn = prompt_fn or input_fn
        self._model = ""
        self._context: tuple[int, int] | None = None
        self._mode_control: ModeControl | None = None
        self._render_diff = render_diff
        self._render_markdown = render_markdown
        self._input = input_fn
        self._output = output_fn
        self._progress_stream = progress_stream
        self._progress_stop = Event()
        self._progress_lock = Lock()
        self._output_lock = RLock()
        # Sérialise démarrage et arrêt du thread d'animation : les confirmations
        # d'outils les appellent depuis le thread d'exécution des outils.
        self._thread_lock = RLock()
        self._progress_message = ""
        self._progress_color = GREY
        self._progress_started_at = 0.0
        self._progress_thread: Thread | None = None

    def _emit(self, line: str) -> None:
        """Affiche une ligne en effaçant d'abord l'indicateur animé pour ne pas le mélanger au texte."""
        with self._output_lock:
            if self._progress_thread is not None:
                self._progress_stream.write("\r\033[2K")
                self._progress_stream.flush()
            self._output(line)

    def start(self, workspace: Path, model: str) -> None:
        self._model = model
        self._emit(f"IA-CLI — modèle {model} — projet {workspace}")
        self._emit("Entrez /help pour les commandes, /exit ou /quit pour terminer.")

    def prompt(self) -> str:
        return self._prompt_fn("vous> ")

    def bind_mode_control(self, control: ModeControl) -> None:
        self._mode_control = control

    def cycle_mode(self) -> None:
        if self._mode_control is not None:
            self._mode_control.cycle_mode()

    def prompt_status(self) -> PromptStatus:
        used, limit = self._context or (None, None)
        control = self._mode_control
        mode = control.mode if control else ExecutionMode.INTERACTIVE
        return PromptStatus(self._model, used, limit, mode)

    def show_response(self, response: str) -> None:
        response = safe(response)
        if self._render_markdown is not None:
            # Les lignes suivantes s'alignent sous le texte, après le préfixe.
            indent = " " * len(RESPONSE_PREFIX)
            rendered = _render_or_plain(self._render_markdown, response)
            response = rendered.replace("\n", "\n" + indent)
        self._emit(f"\n{tint(RESPONSE_PREFIX, BLUE, self._colors)}{response}\n")

    def choose_session(self, summaries: Sequence[SessionSummary]) -> str | None:
        """Liste interactive dans un terminal ; en texte quand elle n'est pas disponible."""
        if self._choose_session is not None:
            return self._choose_session(summaries)
        for line in session_list_lines(summaries):
            self.show_notice(line)
        return None

    def choose_option(
        self, title: str, options: Sequence[tuple[str, str]]
    ) -> str | None:
        if self._choose_option is not None:
            return self._choose_option(title, options)
        self.show_notice(f"{title} Utilisez /rewind N, avec N le numéro moins 1.")
        for _, label in options:
            self.show_notice(f"  {label}")
        return None

    def show_user_message(self, text: str) -> None:
        self._emit(f"vous> {safe(text)}")

    def show_thinking(self, text: str) -> None:
        """Écrit la réflexion au fil de sa génération ; l'indicateur animé, qui effacerait
        la ligne en cours, est suspendu pendant ce temps."""
        if not self._thinking:
            self._thinking = True
            self._progress_paused_for_thinking = self._progress_thread is not None
            self.stop_progress()
            self._write(tint(THINKING_PREFIX, CYAN, self._colors))
        self._write(safe(text).replace("\n", "\n" + " " * len(THINKING_PREFIX)))

    def end_thinking(self) -> None:
        if not self._thinking:
            return
        self._thinking = False
        self._write("\n")
        if self._progress_paused_for_thinking:
            self.resume_progress()

    def show_error(self, message: str) -> None:
        self._emit(tint(f"erreur> {safe(message)}", RED, self._colors))

    def show_notice(self, message: str) -> None:
        self._emit(safe(message))

    def show_help(self, commands: Sequence[SlashCommand]) -> None:
        self._emit("Commandes disponibles :")
        for command in commands:
            self._emit(f"  {command.name:<10} {command.description}")

    def show_diff(self, diff: str, stat: bool = False) -> None:
        text = safe(diff)
        if self._render_diff is not None and not stat:
            text = _render_or_plain(self._render_diff, text)
        if self._pager is not None and text.count("\n") >= self._page_height():
            self.stop_progress()
            try:
                self._pager(text)
            except OSError:
                self._emit(text)  # pager introuvable ou fermé : le diff n'est pas perdu
            return
        self._emit(text)

    def show_cancelled(self) -> None:
        self._emit("Génération annulée")

    def show_tool_call(self, name: str, arguments: dict[str, object]) -> None:
        serialized_arguments = json.dumps(arguments, ensure_ascii=False)
        line = f"outil> {safe(name)}({safe(serialized_arguments)})"
        self._emit(tint(line, ORANGE, self._colors))

    def show_tool_refused(self, name: str, reason: str) -> None:
        self._emit(tint(f"refusé> {safe(name)} ({safe(reason)})", RED, self._colors))

    def show_tool_result(self, name: str) -> None:
        self._emit(tint(f"outil terminé> {safe(name)}", ORANGE, self._colors))

    def show_action_timing(self, action: str, seconds: float) -> None:
        line = f"temps action> {safe(action)} : {format_duration(seconds)}"
        self._emit(tint(line, GREY, self._colors))

    def show_total_duration(self, seconds: float) -> None:
        self._emit(
            tint(
                f"temps total> demande : {format_duration(seconds)}",
                GREY,
                self._colors,
            )
        )

    def show_context_usage(self, used: int, limit: int) -> None:
        self._context = (used, limit)
        self._emit(
            f"contexte> {format_tokens(used)} / {format_tokens(limit)} "
            f"tokens ({context_percent(used, limit)} %)"
        )

    def clear_context_usage(self) -> None:
        self._context = None

    def show_context_warning(self, used: int, limit: int) -> None:
        line = (
            f"attention> contexte utilisé à {context_percent(used, limit)} % : au-delà de "
            f"{format_tokens(limit)} tokens, Ollama peut tronquer les plus "
            "anciens messages de la conversation."
        )
        self._emit(tint(line, YELLOW, self._colors))

    def start_progress(self) -> None:
        """Démarre le chronomètre du tour et l'animation (terminal interactif uniquement)."""
        self._progress_message = "L'agent traite votre demande"
        self._progress_color = GREY
        self._progress_started_at = perf_counter()
        self._emit(tint(f"{self._progress_message}...", GREY, self._colors))
        self._resume_progress()

    def resume_progress(self) -> None:
        """Relance l'animation après une confirmation (le chronomètre n'est pas remis à zéro)."""
        self._resume_progress()

    def _resume_progress(self) -> None:
        if not self._progress_stream.isatty():
            return
        with self._thread_lock:
            if self._progress_thread is not None:
                return
            self._progress_stop.clear()
            thread = Thread(target=self._animate_progress, daemon=True)
            thread.start()
            self._progress_thread = thread

    def update_progress(self, message: str) -> None:
        """Change le message affiché à côté de l'animation."""
        with self._progress_lock:
            self._progress_message = safe(message)
            self._progress_color = progress_color(message)

    def stop_progress(self) -> None:
        """Arrête l'animation et efface sa ligne ; sans effet si elle n'est pas lancée."""
        with self._thread_lock:
            thread = self._progress_thread
            if thread is None:
                return
            self._progress_stop.set()
            thread.join()
            self._progress_thread = None
            with self._output_lock:
                self._progress_stream.write("\r\033[2K")
                self._progress_stream.flush()

    def _animate_progress(self) -> None:
        frames = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")
        frame = 0
        while not self._progress_stop.wait(0.1):
            with self._progress_lock:
                message = self._progress_message
                color = self._progress_color
            elapsed = perf_counter() - self._progress_started_at
            duration = format_duration(elapsed)
            with self._output_lock:
                if self._progress_stop.is_set():
                    break
                line = f"{frames[frame]} {message} ({duration})..."
                self._progress_stream.write(f"\r{tint(line, color, self._colors)}")
                self._progress_stream.flush()
            frame = (frame + 1) % len(frames)

    def show_auto_approved_write(self, path: str, diff: str) -> None:
        diff = safe(diff)
        self._emit(f"auto> écriture de {safe(path)}")
        self._emit(
            _render_or_plain(self._render_diff, diff) if self._render_diff else diff
        )

    def show_auto_approved_command(self, command: str, workspace: Path) -> None:
        self._emit(f"auto> commande dans {safe(str(workspace))} : {safe(command)}")

    def confirm_file_write(self, path: str, diff: str) -> bool:
        """Suspend l'animation, montre le diff et demande confirmation (refus par défaut)."""
        self.stop_progress()
        diff = safe(diff)
        self._emit(f"Modification proposée pour {safe(path)} :")
        self._emit(
            _render_or_plain(self._render_diff, diff) if self._render_diff else diff
        )
        try:
            return self._confirm("Appliquer cette modification ? [o/N] ")
        finally:
            self.resume_progress()

    def confirm_rewind(self, summary: Sequence[str], diff: str) -> bool:
        self.stop_progress()
        for line in summary:
            self._emit(safe(line))
        self.show_diff(limit_diff_lines(diff)[0])
        try:
            return self._confirm("Restaurer ces fichiers ? [o/N] ")
        finally:
            self.resume_progress()

    def confirm_shell_command(self, command: str, workspace: Path) -> bool:
        """Suspend l'animation, montre la commande et demande confirmation (refus par défaut)."""
        self.stop_progress()
        self._emit(f"Commande proposée dans {safe(str(workspace))} : {safe(command)}")
        try:
            return self._confirm("Exécuter cette commande ? [o/N] ")
        finally:
            self.resume_progress()

    def _confirm(self, prompt: str) -> bool:
        """True pour `o`, `oui`, `y` ou `yes` ; toute autre réponse, vide comprise, est un refus."""
        answer = self._input(prompt).strip().casefold()
        return answer in {"o", "oui", "y", "yes"}
