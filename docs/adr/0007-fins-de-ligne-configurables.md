# 0007. Fins de ligne : réglage `[files] end_of_line` et exceptions

- **Statut** : accepté
- **Date** : 2026-11-23 (décision antérieure, formalisée ici)
- **Sources** : PR #30, `resolve_newline` (domaine), `_default_newline_for` (`workspace_tools.py`), `tests/test_end_of_line.py`

## Contexte

Le projet est développé sous Windows et doit rester portable. Un outil qui écrit des fichiers peut convertir silencieusement CRLF en LF, ce qui pollue les diffs git.

La question est venue du développeur (9 novembre) : un fichier majoritairement LF ne doit pas être converti en CRLF, et inversement. Son objectif : « un programme utile à mes utilisateurs », donc qui s'adapte à l'OS, à la majorité du fichier et à un réglage par défaut. Le cas d'usage de validation était trois profils : un développeur sous Linux, une écrivaine sous macOS, un comptable sous Windows. Les exceptions par type de fichier ont été ajoutées ensuite, à sa demande, et amendées dans le même commit pour `.bat`/`.cmd`. La normalisation de `old_string` en LF pour `edit_file` a aussi été décidée à ce moment.

## Décision

- Un fichier existant garde sa fin de ligne **majoritaire** ; à égalité ou sans fin de ligne, la valeur par défaut s'applique.
- Le défaut vient de `[files] end_of_line` (`auto` = `os.linesep`, `lf`, `crlf`), résolu dans `cli.py` et injecté par `partial(create_workspace_tools, default_newline=…)` : le port `ToolsFactory` ne change pas.
- Exceptions : `.sh`, `.bash`, `.zsh`, `Makefile`, `GNUmakefile` → toujours LF ; `.bat`, `.cmd` → toujours CRLF.

## Alternatives écartées

- Toujours LF : casse les `.bat` et surprend sous Windows.
- Détection uniquement : n'indique rien pour un nouveau fichier.

## Conséquences

- Positives : pas de bruit dans les diffs ; scripts shell exécutables sous Linux.
- Négatives : règles à connaître ; réécrire un fichier mixte avec `write_file` le normalise (après confirmation).
