# 0005. Confiner les outils au projet et confirmer les actions dangereuses

- **Statut** : accepté (mode Plan : voir [0025](0025-modes-d-execution.md) ; mode Auto : voir [0026](0026-mode-auto-et-liste-noire.md))
- **Date** : 2026-11-23 (décision antérieure, formalisée ici)
- **Sources** : tickets #8, #11, #12, `src/iacli/infrastructure/workspace_tools.py`, `CLAUDE.md` (« Comportements à connaître »)

## Contexte

Un modèle local peut se tromper ou être manipulé par le contenu d'un dépôt. Il reçoit pourtant des outils d'écriture et un shell.

## Décision

- Les chemins des outils de fichiers sont confinés à `Path.cwd()`.
- Toute écriture (`write_file`, `edit_file`) et toute commande `run_shell` demandent une **confirmation** avec affichage du diff ou de la commande ; **refus par défaut**.
- Avant d'écrire, une empreinte SHA-256 est comparée : si le fichier a changé pendant la confirmation, rien n'est écrit.
- Limites : fichiers > 1 000 000 octets ignorés, sortie d'outil tronquée à 30 000 caractères, 100 correspondances de recherche, délai shell max 600 s.

## Alternatives écartées

- Mode « auto » sans confirmation : d'abord non implémenté, ajouté depuis (ADR [0026](0026-mode-auto-et-liste-noire.md)).
- `interrupt()` de LangGraph pour les confirmations (ticket #8) : non retenu à ce jour. **À confirmer** : pourquoi la confirmation est faite dans les outils.

## Conséquences

- Positives : un modèle ne peut ni sortir du projet par un chemin, ni écrire à l'insu de l'utilisateur.
- Négatives : **`run_shell` n'est pas isolé** : seul son dossier de départ est le projet ; une commande peut toucher le reste du système. La confirmation est la seule barrière.
- Écart avec le ticket #11 : le shell n'est pas persistant (pas de `cd` conservé entre deux commandes). **À confirmer.**
