"""Couleurs du chat partagées par la console et l'interface Textual (codes SGR).

Un seul endroit pour la palette : la console et Textual affichent les mêmes couleurs."""

import re

BLUE = "94"
CYAN = "96"
# L'orange n'a pas de code de base : c'est la couleur 208 de la palette 256 couleurs.
ORANGE = "38;5;208"
GREY = "90"
RED = "91"
YELLOW = "93"
# Message d'attente qui annonce un réessai : jaune, pour se distinguer de l'attente ordinaire.
RETRY_MARK = "réessaie"

_SGR = re.compile(r"\x1b\[[0-9;]*m")


def tint(text: str, code: str, enabled: bool = True) -> str:
    """`text` coloré par le code SGR `code`, ou tel quel si `enabled` est faux. Le texte
    visible ne change pas : les colonnes réservées au préfixe restent justes."""
    if not enabled:
        return text
    return f"\x1b[{code}m{text}\x1b[0m"


def progress_colour(message: str) -> str:
    """Couleur d'un message d'attente : jaune pour un réessai, gris sinon."""
    return YELLOW if RETRY_MARK in message else GREY


def strip_colours(text: str) -> str:
    """`text` sans ses codes couleur (pour garder une trace en texte brut)."""
    return _SGR.sub("", text)
