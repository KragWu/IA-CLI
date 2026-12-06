# 0019. Scénarios du benchmark qui exécutent le code d'un modèle

- **Statut** : accepté
- **Date** : 2026-12-06
- **Sources** : ADR [0017](0017-benchmark-de-modeles.md) (benchmark), [0018](0018-mode-non-interactif.md) (mode non interactif), [0005](0005-confinement-et-confirmation-des-outils.md) (confinement et confirmation), scénario S13 de `services/benchmark.py`

## Contexte

Jusqu'à S12, la vérification d'un scénario est une **fonction pure** de l'état du dossier et du rapport JSON (ADR 0017). Une règle de plus : un scénario ne demande jamais `run_shell` et le benchmark n'exécute **jamais le code écrit par un modèle** (S9 juge une correction par l'arbre syntaxique, `domain/python_check`).

Cette règle ne tient plus pour la tâche la plus représentative d'un assistant de code : « écris cette fonction **et ses tests** » (TDD). Pour savoir si le code fonctionne, il faut le lancer : un arbre syntaxique ne dit rien d'une calculatrice complète, de ses tests ni de leur couverture. Le benchmark doit pourtant rester sûr, reproductible, et ne jamais faire juger un modèle par un autre.

## Décision

1. **Opt-in explicite** : l'option `iacli bench --run-tests` autorise les scénarios qui exécutent du code. Sans elle, ces scénarios sont **absents de la sélection par défaut** et les nommer dans `--scenarios` est une erreur d'arguments (code 2) qui renvoie vers `--run-tests`. `--quick` ne les contient jamais. Le service refuse de plus de les jouer sans exécuteur (`ValueError`) : ce n'est pas seulement une règle de la ligne de commande.
2. **Un port, pas du code dans le service** : le port `CodeRunner` (`services/ports.py`) écrit les fichiers cachés du scénario dans le dossier jetable puis lance ses commandes. Le service ne connaît ni processus ni système de fichiers. L'adaptateur réel `SubprocessCodeRunner` (`infrastructure/benchmark_runner.py`) lance chaque commande en **processus fils tué au délai** (`CODE_TIMEOUT`, 60 s), sans entrée standard, avec `PYTHONDONTWRITEBYTECODE`, la sortie standard et d'erreur fusionnées et **tronquées à leurs 4 000 derniers caractères**. `python` désigne l'interpréteur de `iacli`.
3. **La vérification reste pure** : `run_benchmark` place les résultats dans `report["executions"]` (nom de la commande → `exit_code`, `output`, `timed_out`) avant d'appeler `verify`, qui ne fait que les lire. Le code n'est lancé que si le tour du modèle est arrivé au bout sans erreur (ni délai, ni plantage, ni `error`).
4. **Tests de référence cachés** : `Scenario.hidden_files` sont écrits **après** le tour du modèle, jamais avant : le modèle ne peut ni les lire, ni les modifier, ni s'y adapter. `Scenario.commands` liste ce qui est lancé (`Scenario.executes_code` vaut vrai dès qu'il y en a).
5. **Le modèle doit aussi écrire de bons tests** (S13) : en plus des tests de référence, ses propres tests doivent passer, être au moins quatre et contenir un `assertRaises` (division par zéro). Un modèle qui n'écrit pas ses tests, ou des tests creux, échoue.
6. **Pas d'isolement** : aucun bac à sable n'est ajouté (conteneur, utilisateur dédié…). Le code d'un modèle s'exécute avec les droits de l'utilisateur, dans un dossier temporaire, comme `run_shell` (CLAUDE.md : « non isolé »). L'avertissement est dans l'aide de `--run-tests`, le README et le guide.

## Alternatives écartées

- **Faire exécuter les tests par le modèle via `run_shell`** : le mode non interactif refuse `run_shell` par défaut, et un scénario qui l'exigerait dépendrait de la confirmation, pas du modèle (règle de l'ADR 0017). Ce serait aussi mesurer l'obéissance à une commande, pas la qualité du code.
- **Juger le code par l'arbre syntaxique** (comme S9) : possible pour une petite fonction arithmétique, impossible pour des tests `unittest` qui importent un module.
- **Un conteneur ou un bac à sable** : bien plus de dépendances, de réglages par système et de pannes ; disproportionné pour un benchmark lancé volontairement, sur sa propre machine. À reconsidérer si le benchmark s'ouvre à du code non sollicité (un modèle tiers).
- **Exécuter par défaut** : une mesure qui lance du code de modèle à l'insu de l'utilisateur est une surprise de sécurité. L'opt-in coûte une option.
- **Tester d'abord Java ou Kotlin** : exigent une chaîne d'outils (JDK, Gradle) absente de beaucoup de machines. Python (`unittest`, sans dépendance) vient en premier ; d'autres langages seront « non mesurés » s'il manque la chaîne.

## Conséquences

- Positives : première mesure d'une vraie tâche de développement (code + tests), vérifiée sans qu'aucun modèle ne juge ; l'architecture hexagonale est conservée (port + adaptateur, `verify` pure).
- Négatives / dette : du code non fiable s'exécute sur la machine de l'utilisateur ; la mort d'un processus fils qui en a lancé d'autres n'est pas garantie sous Windows (seul le fils direct est tué) ; la durée d'un scénario augmente du temps des commandes (60 s au plus par commande) ; S13 ne mesure que Python.
