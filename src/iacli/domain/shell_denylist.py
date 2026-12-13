"""Liste noire des commandes shell du mode Auto (ADR 0026).

Un garde-fou contre les erreurs grossières d'un modèle, **pas** une barrière de sécurité :
un filtre sur le texte d'une commande se contourne (variable, script, autre programme).
Une commande reconnue n'est pas interdite, elle redemande une confirmation."""

import re
from collections.abc import Sequence

# Reste d'une commande simple : on ne franchit ni `;`, ni `|`, ni `&`, ni une fin de ligne.
_ARGS = r"[^;|&\n]*?"
_GIT = rf"\bgit\b{_ARGS}\s"

_BUILT_IN: tuple[tuple[str, str], ...] = (
    (
        "suppression récursive ou forcée",
        rf"\brm\b{_ARGS}\s(-[a-z]*[rf]|--recursive|--force)"
        rf"|\b(rmdir|rd|del|erase)\b{_ARGS}\s/[sqf]\b"
        rf"|\bremove-item\b{_ARGS}\s-(recurse|force)"
        rf"|\bfind\b{_ARGS}\s-delete\b",
    ),
    (
        "formatage ou écriture sur un disque",
        r"\bformat(\.com)?\s+[a-z]:|\bmkfs\b|\bdiskpart\b"
        rf"|\bdd\b{_ARGS}\sof=|>\s*/dev/(sd|nvme|hd)",
    ),
    (
        "arrêt ou redémarrage de la machine",
        r"\b(shutdown|reboot|poweroff|halt|stop-computer|restart-computer)\b",
    ),
    ("élévation de privilèges", r"\b(sudo|doas|runas)\b"),
    (
        "réécriture ou perte de l'historique git",
        rf"{_GIT}push\b{_ARGS}\s(--force|-f\b|\+\S)"
        rf"|{_GIT}reset\b{_ARGS}\s--hard\b"
        rf"|{_GIT}clean\b{_ARGS}\s(-[a-z]*f|--force)",
    ),
    (
        "exécution d'un script téléchargé",
        r"\b(curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod)\b[^;&\n]*\|\s*"
        r"(sh|bash|zsh|iex|invoke-expression|powershell|pwsh|python3?)\b",
    ),
    ("droits modifiés récursivement", rf"\b(chmod|chown)\b{_ARGS}\s(-R|--recursive)\b"),
    ("suppression dans le registre", r"\breg(\.exe)?\s+delete\b"),
)

_RULES = tuple(
    (label, re.compile(pattern, re.IGNORECASE)) for label, pattern in _BUILT_IN
)


def denied_command(command: str, extra: Sequence[str] = ()) -> str | None:
    """Règle de la liste noire qui reconnaît `command`, ou None.

    `extra` : entrées de l'utilisateur, du texte (pas des expressions régulières) cherché en
    mots entiers, sans tenir compte de la casse ni du nombre d'espaces."""
    for label, rule in _RULES:
        if rule.search(command):
            return label
    for entry in extra:
        words = r"\s+".join(re.escape(word) for word in entry.split())
        if words and re.search(rf"(?<![\w-]){words}(?![\w-])", command, re.IGNORECASE):
            return entry
    return None
