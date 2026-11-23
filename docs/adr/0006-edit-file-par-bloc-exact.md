# 0006. Édition de fichier par remplacement d'un bloc exact

- **Statut** : accepté
- **Date** : 2026-11-10
- **Sources** : ticket #12, PR #30, `workspace_tools.py` (`_find_block`, `confirm_and_save`)

## Contexte

Réécrire un fichier entier avec `write_file` coûte des jetons, risque de tronquer ou d'altérer le reste du fichier, et noie le diff.

Le ticket #12 prévoyait quatre outils (`view_file`, `edit_file`, `create_file`, `directory_list`). Le développeur a relevé le 9 novembre que `create_file` était déjà couvert par `write_file`, et a décidé de **ne livrer que `edit_file`** : les autres outils existaient déjà et suffisaient.

## Décision

`edit_file(path, old_string, new_string)` remplace **une seule occurrence exacte** d'un bloc dans un fichier existant. Zéro occurrence, plusieurs, bloc vide ou identique : erreur, fichier intact. `old_string` est écrit en LF et cherché dans le texte brut (chaque `\n` vaut LF ou CRLF) : le reste du fichier est conservé octet pour octet. `write_file` et `edit_file` partagent `confirm_and_save`.

## Alternatives écartées

- Remplacement par numéros de ligne : fragile dès que le fichier change.
- Patch unifié : plus difficile à produire correctement pour un petit modèle.

## Conséquences

- Positives : diffs minimaux ; fichiers à fins de ligne mixtes préservés.
- Négatives : le modèle doit citer le bloc exactement ; une ambiguïté oblige à agrandir le contexte cité.
