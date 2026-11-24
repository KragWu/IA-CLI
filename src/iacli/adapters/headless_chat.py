"""Adapter du mode non interactif (`iacli -p "…"`) : un tour, sans interface (ADR 0018).

La **réponse seule** va sur la sortie standard (un tube ou une redirection ne reçoit rien
d'autre) ; tout le reste (appels d'outils, durées, contexte, avertissements, erreurs) va sur
la sortie d'erreur. Aucun indicateur animé, aucun rendu markdown, aucune couleur."""

import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from iacli.domain.commands import SlashCommand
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

EXIT_SUCCESS = 0
EXIT_ERROR = 1
EXIT_INTERRUPTED = 130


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
    ) -> None:
        self._output = output_fn
        self._error = error_fn
        self._allow_write = allow_write
        self._allow_shell = allow_shell
        self._failed = False
        self._cancelled = False
        self._turn_started = False
        self._responded = False

    # --- résultat : sortie standard -------------------------------------------------

    def show_response(self, response: str) -> None:
        self._output(safe(response))
        if response.strip():
            self._responded = True

    def show_help(self, commands: Sequence[SlashCommand]) -> None:
        self._output("Commandes disponibles :")
        for command in commands:
            self._output(f"  {command.name:<10} {command.description}")

    # --- tout le reste : sortie d'erreur --------------------------------------------

    def start(self, workspace: Path, model: str) -> None:
        self._error(f"[iacli] modèle {safe(model)}, projet {safe(str(workspace))}")

    def show_error(self, message: str) -> None:
        self._failed = True
        self._error(f"[iacli] Erreur : {safe(message)}")

    def show_notice(self, message: str) -> None:
        self._error(f"[iacli] {safe(message)}")

    def show_cancelled(self) -> None:
        self._cancelled = True
        self._error("[iacli] Génération annulée")

    def show_tool_call(self, name: str, arguments: dict[str, object]) -> None:
        serialized_arguments = json.dumps(arguments, ensure_ascii=False)
        self._error(f"[iacli] outil> {safe(name)}({safe(serialized_arguments)})")

    def show_tool_result(self, name: str) -> None:
        self._error(f"[iacli] outil terminé> {safe(name)}")

    def show_action_timing(self, action: str, seconds: float) -> None:
        self._error(
            f"[iacli] temps action> {safe(action)} : {format_duration(seconds)}"
        )

    def show_total_duration(self, seconds: float) -> None:
        self._error(f"[iacli] temps total> demande : {format_duration(seconds)}")

    def show_context_usage(self, used: int, limit: int) -> None:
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

    # --- confirmations : refus ------------------------------------------------------

    def confirm_file_write(self, path: str, diff: str) -> bool:
        if self._allow_write:
            self._error(f"[iacli] Écriture acceptée (--allow-write) : {safe(path)}")
            self._error(safe(diff))
            return True
        self._error(
            f"[iacli] Écriture refusée (mode non interactif, --allow-write pour "
            f"l'autoriser) : {safe(path)}"
        )
        return False

    def confirm_shell_command(self, command: str, workspace: Path) -> bool:
        if self._allow_shell:
            self._error(
                f"[iacli] Commande acceptée (--allow-shell) dans {safe(str(workspace))} : "
                f"{safe(command)}"
            )
            return True
        self._error(
            f"[iacli] Commande refusée (mode non interactif, --allow-shell pour "
            f"l'autoriser) : {safe(command)}"
        )
        return False

    # --- code de sortie -------------------------------------------------------------

    def finish(self) -> int:
        """Code de sortie du tour : 130 si annulé, 1 si erreur ou réponse vide, sinon 0.

        Une saisie sans tour de modèle (une slash-command) réussit sans réponse."""
        if self._cancelled:
            return EXIT_INTERRUPTED
        if self._failed:
            return EXIT_ERROR
        if self._turn_started and not self._responded:
            self._error("[iacli] Erreur : réponse vide du modèle.")
            return EXIT_ERROR
        return EXIT_SUCCESS
