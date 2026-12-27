"""Adapter du mode non interactif (`iacli -p "…"`) : un tour, sans interface (ADR 0018).

La **réponse seule** va sur la sortie standard (un tube ou une redirection ne reçoit rien
d'autre) ; tout le reste (appels d'outils, durées, contexte, avertissements, erreurs) va sur
la sortie d'erreur. Aucun indicateur animé, aucun rendu markdown, aucune couleur.

Avec `output_format="json"`, la sortie standard reçoit à la place **un seul objet JSON**
(réponse, durées, appels d'outils, refus, contexte, erreur, code de sortie), écrit par
`finish` : c'est ce que lit le benchmark (ADR 0017). La sortie d'erreur ne change pas."""

import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal

from iacli import __version__
from iacli.domain.commands import SlashCommand
from iacli.domain.session import SessionSummary, session_list_lines
from iacli.domain.status import context_percent, format_duration, format_tokens
from iacli.domain.text import neutralize_control_characters as safe

# Messages renvoyés au modèle quand une action est refusée faute d'option : sans cause, il
# invente une explication (essai réel : « le fichier existe déjà »).
WRITE_REFUSAL = (
    "Modification refusée (mode non interactif, sans --allow-write ; "
    "l'utilisateur doit relancer avec cette option)"
)
SHELL_REFUSAL = (
    "Exécution de la commande refusée (mode non interactif, sans --allow-shell ; "
    "l'utilisateur doit relancer avec cette option)."
)
# En mode Auto, seule une commande de la liste noire demande une confirmation.
DENYLIST_REFUSAL = (
    "Exécution de la commande refusée (commande de la liste noire du mode Auto, et "
    "personne ne peut la confirmer en mode non interactif)."
)

EXIT_SUCCESS = 0
EXIT_ERROR = 1
EXIT_INTERRUPTED = 130

OutputFormat = Literal["text", "json"]

# Une valeur d'argument (le `content` d'un `write_file`) peut peser des mégaoctets : le
# rapport JSON n'en garde que le début.
MAX_ARGUMENT_LENGTH = 200
# Réflexion gardée dans le rapport JSON : sa fin, là où le modèle conclut.
MAX_THINKING_LENGTH = 4_000
MODEL_ACTION = "modèle"
EMPTY_RESPONSE = "réponse vide du modèle."


def _truncate_arguments(arguments: dict[str, object]) -> dict[str, object]:
    truncated: dict[str, object] = {}
    for key, value in arguments.items():
        if isinstance(value, str) and len(value) > MAX_ARGUMENT_LENGTH:
            value = (
                value[:MAX_ARGUMENT_LENGTH] + f"… [tronqué, {len(value)} caractères]"
            )
        truncated[key] = value
    return truncated


def use_utf8_output() -> None:
    """Force l'UTF-8 sur les sorties **redirigées** (tube, fichier).

    Sous Windows, Python écrit alors en cp1252 : les accents seraient illisibles pour un
    lecteur UTF-8, et un caractère hors cp1252 (emoji, par exemple) ferait échouer l'écriture
    de la réponse. Un terminal garde son encodage."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None or stream.isatty():
            continue
        reconfigure(encoding="utf-8")


def _print_to_stderr(line: str) -> None:
    print(line, file=sys.stderr)


def _write_to_stderr(text: str) -> None:
    sys.stderr.write(text)
    sys.stderr.flush()


class HeadlessPresenter:
    """Implémente le port `ChatPresenter` sans lire la saisie.

    Les écritures et les commandes shell sont **refusées par défaut** : personne ne peut
    répondre à une confirmation. `allow_write` (`write_file`, `edit_file`) et `allow_shell`
    (`run_shell`) les acceptent, séparément ; chaque action acceptée est écrite en entier sur
    la sortie d'erreur (diff ou commande), pour garder une trace de ce qui a été fait sans
    personne devant l'écran. Le presenter mémorise ce qui s'est passé pour que `cli.py` en déduise le
    code de sortie (`finish`) : un tour en échec ne lève pas d'exception, il passe par
    `show_error`."""

    def __init__(
        self,
        output_fn: Callable[[str], None] = print,
        error_fn: Callable[[str], None] = _print_to_stderr,
        *,
        allow_write: bool = False,
        allow_shell: bool = False,
        output_format: OutputFormat = "text",
        write_fn: Callable[[str], None] = _write_to_stderr,
        auto_mode: bool = False,
    ) -> None:
        self._auto_mode = auto_mode
        self._write_error = write_fn
        self._thinking = False
        self._thoughts: list[str] = []
        self._output = output_fn
        self._error = error_fn
        self._allow_write = allow_write
        self._allow_shell = allow_shell
        self._failed = False
        self._cancelled = False
        self._turn_started = False
        self._responded = False
        # Mesures du rapport JSON (`output_format="json"`).
        self._json = output_format == "json"
        self._model: str | None = None
        self._response: str | None = None
        self._error_message: str | None = None
        self._model_seconds: list[float] = []
        self._total_seconds: float | None = None
        self._context: dict[str, int] | None = None
        self._tool_calls: list[dict[str, object]] = []
        self._refused_actions = 0

    # --- résultat : sortie standard -------------------------------------------------

    def show_response(self, response: str) -> None:
        if self._json:
            self._response = response
        else:
            self._output(safe(response))
        if response.strip():
            self._responded = True

    def show_help(self, commands: Sequence[SlashCommand]) -> None:
        lines = ["Commandes disponibles :"]
        lines += [f"  {command.name:<10} {command.description}" for command in commands]
        if self._json:
            self._response = chr(10).join(lines)
            return
        for line in lines:
            self._output(line)

    # --- tout le reste : sortie d'erreur --------------------------------------------

    def start(self, workspace: Path, model: str) -> None:
        self._model = model
        self._error(f"[iacli] modèle {safe(model)}, projet {safe(str(workspace))}")

    def show_thinking(self, text: str) -> None:
        if not self._thinking:
            self._thinking = True
            self._thoughts.append("")
            self._write_error("[iacli] réflexion> ")
        self._thoughts[-1] += text
        self._write_error(safe(text))

    def end_thinking(self) -> None:
        if self._thinking:
            self._thinking = False
            self._write_error("\n")

    def show_error(self, message: str) -> None:
        self._failed = True
        self._error_message = message
        self._error(f"[iacli] Erreur : {safe(message)}")

    def choose_session(self, summaries: Sequence[SessionSummary]) -> str | None:
        for line in session_list_lines(summaries):
            self.show_notice(line)
        return None

    def choose_option(
        self, title: str, options: Sequence[tuple[str, str]]
    ) -> str | None:
        self.show_notice(title)
        for _, label in options:
            self.show_notice(f"  {label}")
        return None

    def show_user_message(self, text: str) -> None:
        self._error(f"[iacli] vous> {safe(text)}")

    def show_diff(self, diff: str, stat: bool = False) -> None:
        self._error(safe(diff))

    def show_notice(self, message: str) -> None:
        self._error(f"[iacli] {safe(message)}")

    def show_cancelled(self) -> None:
        self._cancelled = True
        self._error("[iacli] Génération annulée")

    def show_tool_call(self, name: str, arguments: dict[str, object]) -> None:
        self._tool_calls.append(
            {
                "name": name,
                "arguments": _truncate_arguments(arguments),
                "seconds": None,
                "accepted": True,
            }
        )
        serialized_arguments = json.dumps(arguments, ensure_ascii=False)
        self._error(f"[iacli] outil> {safe(name)}({safe(serialized_arguments)})")

    def show_tool_refused(self, name: str, reason: str) -> None:
        call = self._refuse(lambda candidate: candidate == name)
        if call is not None:
            call["seconds"] = (
                0.0  # jamais exécuté : le refus suivant vise l'appel suivant
            )
        self._error(f"[iacli] refusé> {safe(name)} ({safe(reason)})")

    def show_tool_result(self, name: str) -> None:
        self._error(f"[iacli] outil terminé> {safe(name)}")

    def show_action_timing(self, action: str, seconds: float) -> None:
        if action == MODEL_ACTION:
            self._model_seconds.append(seconds)
        else:
            call = self._pending_call(lambda name: name == action)
            if call is not None:
                call["seconds"] = seconds
        self._error(
            f"[iacli] temps action> {safe(action)} : {format_duration(seconds)}"
        )

    def show_total_duration(self, seconds: float) -> None:
        self._total_seconds = seconds
        self._error(f"[iacli] temps total> demande : {format_duration(seconds)}")

    def show_context_usage(self, used: int, limit: int) -> None:
        self._context = {"used": used, "limit": limit}
        self._error(
            f"[iacli] contexte> {format_tokens(used)} / {format_tokens(limit)} "
            f"tokens ({context_percent(used, limit)} %)"
        )

    def show_context_warning(self, used: int, limit: int) -> None:
        self._error(
            f"[iacli] attention> contexte utilisé à {context_percent(used, limit)} % : "
            f"au-delà de {format_tokens(limit)} tokens, Ollama peut tronquer les plus "
            "anciens messages."
        )

    def clear_context_usage(self) -> None:
        return None

    # --- progression : rien à animer, le début d'un tour est seulement noté ---------

    def start_progress(self) -> None:
        self._turn_started = True

    def update_progress(self, message: str) -> None:
        return None

    def stop_progress(self) -> None:
        return None

    # --- mode Auto : trace de ce qui est fait sans confirmation ---------------------

    def show_auto_approved_write(self, path: str, diff: str) -> None:
        self._error(f"[iacli] Écriture acceptée (mode Auto) : {safe(path)}")
        self._error(safe(diff))

    def show_auto_approved_command(self, command: str, workspace: Path) -> None:
        self._error(
            f"[iacli] Commande acceptée (mode Auto) dans {safe(str(workspace))} : "
            f"{safe(command)}"
        )

    # --- confirmations : refus ------------------------------------------------------

    def confirm_file_write(self, path: str, diff: str) -> bool:
        if self._allow_write:
            self._error(f"[iacli] Écriture acceptée (--allow-write) : {safe(path)}")
            self._error(safe(diff))
            return True
        self._refuse(lambda name: name in ("write_file", "edit_file"))
        self._error(
            f"[iacli] Écriture refusée (mode non interactif, --allow-write pour "
            f"l'autoriser) : {safe(path)}"
        )
        return False

    def confirm_rewind(self, summary: Sequence[str], diff: str) -> bool:
        return False  # personne pour confirmer

    def confirm_shell_command(self, command: str, workspace: Path) -> bool:
        if self._allow_shell:
            self._error(
                f"[iacli] Commande acceptée (--allow-shell) dans {safe(str(workspace))} : "
                f"{safe(command)}"
            )
            return True
        self._refuse(lambda name: name == "run_shell")
        cause = (
            "liste noire du mode Auto, personne pour confirmer"
            if self._auto_mode
            else "mode non interactif, --allow-shell pour l'autoriser"
        )
        self._error(f"[iacli] Commande refusée ({cause}) : {safe(command)}")
        return False

    # --- appels d'outils du rapport JSON --------------------------------------------

    def _pending_call(self, matches: Callable[[str], bool]) -> dict[str, object] | None:
        """Premier appel annoncé, pas encore chronométré, dont le nom convient.

        Les appels sont annoncés avant d'être exécutés, un par un (`max_concurrency=1`)."""
        for call in self._tool_calls:
            if call["seconds"] is None and matches(str(call["name"])):
                return call
        return None

    def _refuse(self, matches: Callable[[str], bool]) -> dict[str, object] | None:
        self._refused_actions += 1
        call = self._pending_call(matches)
        if call is not None:
            call["accepted"] = False
        return call

    # --- code de sortie -------------------------------------------------------------

    def finish(self) -> int:
        """Code de sortie du tour : 130 si annulé, 1 si erreur ou réponse vide, sinon 0.

        Une saisie sans tour de modèle (une slash-command) réussit sans réponse. En JSON,
        écrit aussi le rapport sur la sortie standard."""
        code = self._exit_code()
        if self._json:
            self._output(json.dumps(self._report(code)))
        return code

    def _exit_code(self) -> int:
        if self._cancelled:
            return EXIT_INTERRUPTED
        if self._failed:
            return EXIT_ERROR
        if self._turn_started and not self._responded:
            self._error_message = EMPTY_RESPONSE
            self._error(f"[iacli] Erreur : {EMPTY_RESPONSE}")
            return EXIT_ERROR
        return EXIT_SUCCESS

    def _report(self, exit_code: int) -> dict[str, object]:
        """Rapport du tour ; `null` signifie « non mesuré ».

        `json.dumps` produit de l'ASCII seul : aucun souci d'encodage, et les caractères de
        contrôle sont échappés (sans effet sur un terminal) sans altérer la donnée."""
        return {
            "iacli": __version__,
            "model": self._model,
            "response": self._response,
            # Distincte de la réponse : le benchmark ne doit pas les confondre.
            "thinking": "\n".join(self._thoughts)[-MAX_THINKING_LENGTH:] or None,
            "exit_code": exit_code,
            "total_seconds": self._total_seconds,
            "model_seconds": self._model_seconds,
            "tool_calls": self._tool_calls,
            "refused_actions": self._refused_actions,
            "context": self._context,
            "error": self._error_message,
            "cancelled": self._cancelled,
        }
