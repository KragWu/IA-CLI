# 0002. Architecture hexagonale vérifiée par import-linter

- **Statut** : accepté
- **Date** : 2026-11-23 (décision antérieure, formalisée ici)
- **Sources** : `CLAUDE.md` (« Architecture »), `pyproject.toml` (`[tool.importlinter]`), `src/iacli/services/ports.py`, `tests/test_architecture.py`, PR #27 (linter), commit `98cec3d` (séparation `ChatInput`)

## Contexte

Le projet doit rester testable sans Ollama et pouvoir changer d'interface (console, puis Textual) sans toucher à la logique. Une règle d'architecture non vérifiée se dégrade avec le temps.

## Décision

Couches `domain/` → `services/` (ports `Protocol`) ← `infrastructure/` et `adapters/`, avec le câblage uniquement dans `cli.py`. Trois contrats import-linter sont exécutés par `scripts/check.sh` :

1. le domaine ne dépend d'aucune autre couche ;
2. les services ne dépendent ni de l'infrastructure, ni des adapters, ni de `cli` ;
3. infrastructure et adapters sont indépendants l'un de l'autre.

## Alternatives écartées

- Convention seule, sans outil : la règle serait vite violée.
- Module unique : plus simple, mais impose Ollama et la console dans chaque test.

## Conséquences

- Positives : l'ajout de Textual (ADR [0009](0009-interface-textual-optionnelle.md)) n'a demandé qu'un nouvel adapter et un découpage de port (`ChatInput` séparé de `ChatPresenter`).
- Négatives : les services importent `langchain_core` et `langgraph` (voir [0003](0003-graphe-agent-langgraph-borne.md)) ; le contrat n'interdit pas ces frameworks. C'est un compromis assumé, mais il n'est écrit nulle part ailleurs. **À confirmer.**
- Le confinement de `textual` à `adapters/textual_chat.py` est vérifié par un test (`test_textual_is_confined_to_its_own_adapter`), pas par un contrat import-linter.
