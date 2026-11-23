# Analyse : la méthode de travail, vue depuis l'historique des sessions

Source : les 14 sessions de Claude Code du 6 au 23 novembre 2026 (environ 410 messages du développeur). Il s'agit d'un récit reconstruit, pas d'une mesure rigoureuse.

## La boucle qui a produit le code

Presque toute l'évolution du dépôt suit le même cycle :

1. **Revue** de la branche (« peux-tu me faire une review de cette branche ? ») : environ **42 demandes** en deux semaines.
2. **Tri** : l'assistant sépare les points « à corriger » de ceux « à laisser ». Le développeur valide (« je suis d'accord avec ton tri »).
3. **Plan** : ordre des correctifs, un commit par point.
4. **Exécution en TDD** : test rouge, code minimal, contrôle `scripts/check.sh`, puis contrôle Linux via WSL.
5. Retour à l'étape 1 jusqu'à ce que la revue ne remonte plus que des points déjà tranchés.

Ce cycle est la méthode que ce dépôt illustre le mieux. Les décisions humaines (historique désactivé par défaut, `--tui`, mode en ligne, Ctrl+C qui quitte) sont prises aux points 2 et 3, jamais déléguées.

## Ce que le cycle a bien fait

- **Un commit par point** : le développeur relisait entre deux commits (« je relirai après chaque commit avant de continuer »), ce qui garde l'historique lisible et traçable. Il a même demandé de **supprimer** un commit inutile plutôt que de le revert.
- **Les points déjà tranchés sont mémorisés** : la revue répète « à laisser (8ᵉ fois) » pour `\` en fin de ligne, au lieu de le re-débattre. C'est un signal d'arrêt clair : après huit revues, l'assistant a conclu que « la branche est prête pour la PR ».
- **Les faux positifs sont attrapés par le TDD.** Une revue prétendait que l'historique pouvait planter sur une erreur d'encodage. En écrivant d'abord le test, il passait sans changement de code : `prompt_toolkit` lit et écrit avec `errors="replace"`. Le défaut n'existait pas, les deux tests ont été retirés.
- **Une revue peut forcer une règle plus générale** : trois revues de suite ont élargi la neutralisation des caractères Unicode, jusqu'à passer d'une liste à une catégorie (ADR [0008](../adr/0008-neutraliser-les-caracteres-de-controle.md)).

## Ce qui s'est mal passé, ou aurait pu

- **Travail perdu par un changement de branche extérieur** (10 novembre) : les modifications non commitées des étapes 1 et 2 ont disparu après un `checkout` que l'assistant n'avait pas lancé. Il s'est arrêté pour demander plutôt que de refaire à l'aveugle, puis a tout refait. Leçon : **commiter souvent**, surtout avec plusieurs terminaux ou outils ouverts sur le même dépôt.
- **Les tests de prompt ne prouvent pas le comportement du modèle** (voir l'[analyse sur les modèles](2026-11-23-modeles-locaux-et-outils.md)).
- **La traçabilité ticket → PR est faible** : les décisions sont dans les sessions et les messages de commit, pas dans le tableau (voir l'[analyse du tableau](2026-11-23-etat-du-tableau-github.md)). Ces ADR comblent le manque, mais l'idéal est d'écrire l'ADR **au moment** de la décision.
- **Assistants IA et vérité** : l'assistant précise souvent « de mémoire, non vérifié dans ce dépôt » (par exemple pour Ink dans Claude Code). Les ADR conservent cette prudence.

## Pistes

| Idée | Pourquoi |
|---|---|
| Écrire un ADR à chaque décision tranchée à l'étape 2 ou 3 de la boucle | Évite une reconstruction a posteriori |
| Lier chaque PR à un ticket (`Closes #n`) | Traçabilité dans le tableau |
| Garder le registre des « points à laisser » dans le dépôt | Évite de les redébattre à chaque revue et aide les nouveaux venus |
| Conserver une trace des essais manuels de modèles | Voir l'analyse sur les modèles locaux |
