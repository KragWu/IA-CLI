# 0025. Modes d'exécution de l'agent

- **Statut** : accepté
- **Date** : 2026-12-13
- **Sources** : ticket #8, `domain/execution_mode.py`, `services/agent_graph.py`

## Contexte

La confirmation avant chaque écriture ou commande (ADR [0005](0005-confinement-et-confirmation-des-outils.md)) ne permet pas de demander au modèle d'étudier un projet en garantissant qu'il ne le modifiera pas. Le ticket #8 demande des modes distincts.

## Décision

- Le mode se choisit avec `--mode` au lancement (`interactive` par défaut) et se change avec `/mode`. Il n'est pas enregistré dans `config.toml`.
- **Plan** : seuls les outils d'une liste d'autorisation en lecture (`read_file`, `list_files`, `search_files`) s'exécutent. Un outil ajouté plus tard est donc refusé tant qu'il n'y est pas déclaré.
- **Maj+Tab** passe au mode suivant, à l'invite seulement (console et `--tui`) : `interactive`, `plan`, puis `auto` uniquement si la session a été lancée avec `--mode auto`. Deux appuis ne doivent pas supprimer toutes les confirmations, et un tour en cours garde son mode. La barre d'état affiche toujours le mode.
- La règle est dans le domaine (`tool_refusal`) et appliquée par le graphe (`wrap_tool_call` de `ToolNode`), **avant** l'outil : ni diff, ni confirmation, ni accès au disque. Les outils d'infrastructure ignorent les modes.
- Tous les outils restent présentés au modèle, et l'invite système ne change pas : le refus lui est expliqué. Le mode interactif est ainsi inchangé, et le mode peut changer en cours de session.

## Alternatives écartées

- Ne pas lier les outils d'écriture en mode Plan : un appel écrit en texte par le modèle ne serait plus reconnu, et `/mode` obligerait à reconstruire le graphe.
- Refuser dans les rappels `confirm_*` : le refus arriverait après la préparation du diff, avec le message « refusée par l'utilisateur », et un futur outil sans confirmation passerait.
- Annoncer le mode dans l'invite système : à mesurer au benchmark sur tous les scénarios avant de le faire (ADR [0022](0022-ne-pas-annoncer-la-confirmation-au-modele.md)).

## Conséquences

- Positives : garantie de lecture seule indépendante de l'obéissance du modèle.
- Négatives / dette : l'invite annonce toujours les outils d'écriture, le modèle peut donc les tenter avant d'être refusé. Son comportement en mode Plan n'est pas mesuré par le benchmark.
