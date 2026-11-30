"""Objets de valeur décrivant un modèle installé."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ModelInfo:
    """Informations annoncées par Ollama pour un modèle ; None signifie « inconnu »."""

    capabilities: frozenset[str] | None = None
    context_length: int | None = None
    # Taille (« 8.2B ») et quantification (« Q4_K_M ») : deux modèles de même nom peuvent
    # différer, et ces valeurs pèsent sur la vitesse comme sur la qualité.
    parameter_size: str | None = None
    quantization: str | None = None

    def limit_context(self, requested: int) -> int:
        """Fenêtre de contexte utilisable : celle demandée, plafonnée au maximum du modèle."""
        if self.context_length is None:
            return requested
        return min(requested, self.context_length)
