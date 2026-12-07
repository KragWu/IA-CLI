"""Particularités connues de certains modèles (règles pures, ADR 0023).

Une adaptation propre à un modèle ne doit pas changer le comportement des autres : elle
n'est activée que pour les modèles listés ici, après mesure au benchmark."""

# Modèles qui écrivent leurs appels d'outils en pseudo-code Python dans un bloc de code
# (`write_file("notes.txt", "bonjour")`) au lieu d'un appel natif. Nom de base, sans
# l'étiquette : `mistral` couvre `mistral:latest` et `mistral:7b`, pas `ministral-3`.
_PYTHON_TOOL_CALL_MODELS = frozenset({"mistral"})


def _base_name(model_name: str) -> str:
    return model_name.split(":", 1)[0].rsplit("/", 1)[-1].lower()


def writes_python_tool_calls(model_name: str) -> bool:
    """Vrai si `model_name` écrit ses appels d'outils en pseudo-code Python."""
    return _base_name(model_name) in _PYTHON_TOOL_CALL_MODELS
