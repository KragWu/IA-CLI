"""Estimation du coût d'un texte dans la fenêtre de contexte (logique pure, ADR 0021).

Mesuré avec trois modèles : un journal ou du JSON, riches en chiffres, coûtent un jeton pour
1,6 à 2 caractères ; du code, un jeton pour 4,5 ; de la prose, pour 3,5. Compter un jeton par
chiffre et un pour trois autres caractères approche ces cas sans tokenizer : large pour le
code et la prose, un peu juste (environ 12 %) pour un journal."""

import math

_CHARS_PER_TOKEN = 3


def estimate_tokens(text: str) -> int:
    digits = sum(character.isdigit() for character in text)
    return math.ceil(digits + (len(text) - digits) / _CHARS_PER_TOKEN)


def fitting_length(text: str, *, max_tokens: int | None, max_chars: int) -> int:
    """Longueur du plus long début de `text` tenant dans les deux limites
    (`max_tokens` None : seulement les caractères)."""
    length = min(len(text), max_chars)
    if max_tokens is None:
        return length
    # En tiers de jeton, pour rester en nombres entiers.
    remaining = max_tokens * _CHARS_PER_TOKEN
    for index in range(length):
        remaining -= _CHARS_PER_TOKEN if text[index].isdigit() else 1
        if remaining < 0:
            return index
    return length
