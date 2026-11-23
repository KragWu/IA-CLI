# 0003. Boucle d'agent en graphe LangGraph, bornée

- **Statut** : accepté
- **Date** : 2026-11-23 (décision antérieure, formalisée ici)
- **Sources** : ticket #7, PR #26, `src/iacli/services/agent_graph.py`

## Contexte

L'agent doit alterner appels au modèle et exécutions d'outils, puis s'arrêter. Un modèle local peut boucler indéfiniment ou répondre sans fin.

## Décision

Un graphe LangGraph (`build_control_graph`) : le modèle route vers l'exécution des outils, les `ToolMessage` sont réinjectés, et une réponse sans outil passe par un **évaluateur** avant la fin. Deux garde-fous distincts :

- `max_iterations = 25` exécutions d'outils ;
- `max_malformed_retries = 3` réessais consécutifs pour un appel d'outil illisible (voir [0004](0004-appels-d-outils-json-dans-le-texte.md)), **hors** du compte précédent.

Le modèle est injecté (tout objet compatible `bind_tools`), température 0.

## Alternatives écartées

- Boucle `while` écrite à la main : plus simple au début, mais l'évaluateur et les arêtes conditionnelles deviennent vite illisibles. **À confirmer** : la raison exacte du choix de LangGraph n'est pas écrite ; le ticket #7 le prescrit.
- Agent prêt à l'emploi (`create_react_agent`) : moins de contrôle sur les erreurs d'appels malformés.

## Conséquences

- Positives : transitions testables avec un faux LLM ; limites explicites.
- Négatives : les services dépendent de LangChain/LangGraph (voir [0002](0002-architecture-hexagonale-et-import-linter.md)).
- Le ticket #8 prévoyait d'utiliser `interrupt()` pour les confirmations ; l'implémentation actuelle confirme dans les outils eux-mêmes (voir [0005](0005-confinement-et-confirmation-des-outils.md)).
