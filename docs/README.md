# Documentation pédagogique d'IA-CLI

Ce dossier raconte **comment et pourquoi** `iacli` est construit, en plus du *quoi* décrit par le [README](../README.md) et par [CLAUDE.md](../CLAUDE.md).

| Dossier | Contenu |
|---|---|
| [`adr/`](adr/) | Décisions d'architecture (ADR) : contexte, décision, alternatives, conséquences |
| [`analyses/`](analyses/) | Analyses : état du tableau de suivi, écarts, priorités |
| [`revues/`](revues/) | Revues statiques datées du code |
| [`guides/`](guides/) | Guides pratiques : comment faire, et pourquoi ainsi |
| [`mesures/`](mesures/) | Mesures réelles par machine : protocole, fiches, tableau comparatif |

## Parcours de lecture conseillé

L'ordre suit celui dans lequel les questions se posent quand on construit une CLI d'agent local.

1. **Fondations** : [0016 langage Python et conditions d'une migration](adr/0016-choix-du-langage-python.md), [0001 TDD](adr/0001-developper-en-tdd.md) puis [0002 architecture hexagonale](adr/0002-architecture-hexagonale-et-import-linter.md).
2. **Le cœur de l'agent** : [0003 graphe LangGraph](adr/0003-graphe-agent-langgraph-borne.md), puis [0004 appels d'outils dans le texte](adr/0004-appels-d-outils-json-dans-le-texte.md).
3. **Agir sur le disque sans danger** : [0005 confinement et confirmation](adr/0005-confinement-et-confirmation-des-outils.md), [0006 `edit_file` par bloc exact](adr/0006-edit-file-par-bloc-exact.md), [0007 fins de ligne](adr/0007-fins-de-ligne-configurables.md), [0008 neutralisation des caractères de contrôle](adr/0008-neutraliser-les-caracteres-de-controle.md), [0025 modes d'exécution](adr/0025-modes-d-execution.md), [0026 mode Auto et liste noire](adr/0026-mode-auto-et-liste-noire.md).
4. **L'interface** : [0014 console `rich` + `prompt_toolkit`](adr/0014-saisie-console-rich-et-prompt-toolkit.md), [0015 historique désactivé par défaut](adr/0015-historique-de-saisie-desactive-par-defaut.md), [0009 Textual en option](adr/0009-interface-textual-optionnelle.md), [0010 annulation d'un tour](adr/0010-annulation-cooperative-d-un-tour.md), [0027 sessions enregistrées sur demande](adr/0027-sessions-enregistrees-sur-demande.md), [0028 `/diff` par Git](adr/0028-diff-de-session-par-git.md), [0029 `/rewind` et dépôt Git fantôme](adr/0029-rewind-par-depot-git-fantome.md).
5. **Les limites d'un modèle local** : [0013 fenêtre de contexte](adr/0013-fenetre-de-contexte-num-ctx.md), l'[analyse des modèles locaux](analyses/2026-11-23-modeles-locaux-et-outils.md), puis [0018 mode non interactif](adr/0018-mode-non-interactif.md) (prérequis du benchmark) et [0020 réflexion en direct](adr/0020-reflexion-des-modeles-en-direct.md), [0021 sorties d'outils et contexte](adr/0021-sorties-d-outils-bornees-par-le-contexte.md), [0022 confirmation non annoncée au modèle, rejeté après mesure](adr/0022-ne-pas-annoncer-la-confirmation-au-modele.md), [0023 pseudo-code Python pour `mistral` seulement](adr/0023-appels-en-pseudo-code-pour-mistral.md), [0024 complément d'invite pour `ministral-3`, gain non démontré](adr/0024-invite-propre-a-ministral-3.md), [0017 benchmark](adr/0017-benchmark-de-modeles.md) (et [0019 scénarios qui exécutent du code](adr/0019-scenarios-qui-executent-du-code.md)) avec son [analyse](analyses/2026-11-23-benchmark-de-modeles.md) ; la fin de l'ADR 0017 montre pourquoi une mesure automatisée vaut mieux qu'un tableau figé (`qwen2.5-coder:7b`, en échec le 7 novembre, réussit tout le 26 grâce à l'ADR 0004).
6. **Outillage et livraison** : [0011 qualité locale et CI manuelle](adr/0011-qualite-locale-et-ci-manuelle.md), [0012 vérification sous Linux via WSL](adr/0012-verification-linux-via-wsl.md).

Pour la suite : les [modèles candidats et moteurs d'inférence](analyses/2026-12-05-modeles-candidats-et-moteurs.md), dont la cible d'un `iacli init` qui aide à choisir moteur et modèle.

Un exemple de diagnostic pas à pas : l'[analyse du test Textual instable](analyses/2026-11-23-test-textual-instable.md).

Pour mesurer un modèle avec `iacli` : le [guide du benchmark](guides/benchmarker-iacli.md) (principes, chemin dans le code, lecture des résultats, ajout d'un scénario en TDD, et l'histoire d'un scénario qui réussissait pour une mauvaise raison). Pour accélérer un modèle local (variables d'environnement d'Ollama : flash attention, cache de contexte quantifié, maintien en mémoire) : [Régler Ollama](guides/regler-ollama.md). Pour savoir ce qu'`iacli` donne sur une machine précise : les [mesures par machine](mesures/README.md) et leur [protocole](mesures/protocole.md).

Puis, pour le recul : la [méthode de travail](analyses/2026-11-23-methode-de-travail.md) (la boucle revue → plan → TDD → commit), l'[état du tableau de suivi](analyses/2026-11-23-etat-du-tableau-github.md) et la [revue statique](revues/2026-11-23-revue-statique.md).

## Conventions

- Les ADR suivent un format MADR court et sont numérotés ; un ADR accepté n'est pas réécrit, il est remplacé par un nouvel ADR qui le référence.
- Chaque ADR cite ses sources (ticket, PR, code, sessions de travail). Quand une raison est déduite du code et non d'une trace écrite, elle est marquée **« à confirmer »**.
- Les ADR de 0001 à 0016 ont été **écrits après coup**, le 23 novembre 2026, à partir du dépôt, du tableau et de l'historique des sessions. À partir de maintenant, l'idéal est d'écrire l'ADR le jour de la décision : c'est ce qui a été fait pour 0017 et 0018, proposés puis acceptés une fois réalisés.
- Gabarit : [`adr/0000-gabarit.md`](adr/0000-gabarit.md).
