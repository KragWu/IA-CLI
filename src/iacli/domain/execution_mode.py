"""Modes d'exécution de l'agent (ADR 0025)."""

from enum import StrEnum

# Liste d'autorisation : un outil ajouté plus tard est refusé en mode Plan tant qu'il n'est
# pas déclaré ici.
READ_ONLY_TOOLS = frozenset({"read_file", "list_files", "search_files"})


class ExecutionMode(StrEnum):
    """Ce que l'agent a le droit de faire avec ses outils."""

    INTERACTIVE = "interactive"  # écritures et commandes après confirmation
    PLAN = "plan"  # lecture seule


MODE_DESCRIPTIONS = {
    ExecutionMode.INTERACTIVE: "confirmation avant chaque écriture ou commande",
    ExecutionMode.PLAN: "lecture seule, aucune écriture ni commande shell",
}


def tool_refusal(mode: ExecutionMode, tool_name: str) -> str | None:
    """Message renvoyé au modèle si `mode` interdit `tool_name`, sinon None."""
    if mode is ExecutionMode.PLAN and tool_name not in READ_ONLY_TOOLS:
        return (
            f"Action refusée : mode Plan actif, {tool_name} n'est pas exécutable. "
            "N'essayez pas un autre moyen : décrivez les modifications prévues."
        )
    return None
