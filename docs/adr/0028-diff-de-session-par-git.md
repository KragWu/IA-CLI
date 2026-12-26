# 0028. `/diff` : modifications de la session par Git

- **Statut** : accepté
- **Date** : 2026-12-23
- **Sources** : issue #13, `services/chat.py`, `infrastructure/git_diff.py`, ADR 0002, ADR 0005

## Contexte

L'issue #13 demande une commande `/diff` qui montre, en diff coloré, les modifications faites depuis le début de la session. Le projet ne connaissait pas Git hors des outils shell : il n'avait ni instantané de départ ni commande de consultation. Une comparaison avec `HEAD` seul mélangerait les changements antérieurs à la session et ignorerait les nouveaux fichiers ; `git stash create` ignore eux aussi les fichiers non suivis.

## Décision

- Commande `/diff` et `/diff --stat` (résumé). `/diff` est la troisième commande à accepter un argument, avec `/mode` et `/resume`.
- Port `WorkspaceDiff` (`snapshot`, `diff(stat)`) dans `services/ports.py`, adaptateur `infrastructure/git_diff.GitWorkspaceDiff`. `ChatSession` prend l'instantané à sa création, pas à `/resume` ni `/clear` : le départ est le lancement du chat.
- **Pas de GitPython** : la commande `git` est déjà un prérequis, `subprocess` suffit.
- Un état du projet est un **arbre Git** construit avec un index temporaire (`GIT_INDEX_FILE`, `git add -A`, `git write-tree`) : fichiers suivis et non suivis, `.gitignore` respecté, index réel, stash et historique jamais modifiés. Le diff est `git diff <arbre de départ> <arbre actuel>`. Les arbres créés restent dans la base d'objets jusqu'au prochain `git gc`.
- Le diff inclut les modifications de l'utilisateur comme celles de l'agent : Git ne les distingue pas.
- Hors dépôt Git ou Git absent : `WorkspaceDiffError`, dite à l'utilisateur sans fermer la session.
- Affichage : `ChatPresenter.show_diff`, coloré par `render_diff`. En console hors Windows, un diff plus haut que le terminal passe par un pager (`pydoc.pager`, `LESS=-R`) ; `more` sous Windows ne lit pas l'ANSI, le diff y défile. Coupure à 2 000 lignes (`MAX_DIFF_LINES`) avec renvoi vers `git diff`. Le diff n'est jamais envoyé au modèle : les limites des sorties d'outils (ADR 0021) ne s'appliquent pas.
- Non câblé pour `-p` (aucune session interactive) : `/diff` y répond qu'il est indisponible.

## Alternatives écartées

- `git diff HEAD` : montre aussi ce qui précède la session, sans les nouveaux fichiers.
- `git stash create` au départ : ignore les fichiers non suivis.
- `git add -N` pour inclure les nouveaux fichiers : modifie l'index de l'utilisateur.
- GitPython : dépendance de plus pour trois appels de `git`.
- Un outil git donné au modèle : sujet distinct (issue #45), à mesurer au benchmark (ADR 0022).

## Conséquences

- Positives : l'index et l'historique de l'utilisateur restent intacts ; les nouveaux fichiers apparaissent ; l'architecture hexagonale est respectée (le service ne connaît que le port).
- Négatives / dette : deux `git add -A` par `/diff` sur un gros dépôt (lent, une seconde environ par 10 000 fichiers) ; un fichier modifié puis rétabli à l'identique n'apparaît pas, ce qui est voulu ; pas de pager sous Windows ; les arbres temporaires encombrent la base d'objets jusqu'au prochain `git gc`.
