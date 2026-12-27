# 0029. `/rewind` : retour à un tour, fichiers restaurés par un dépôt Git fantôme

- **Statut** : accepté
- **Date** : 2026-12-27
- **Sources** : issue #4, `services/chat.py`, `services/rewind.py`, `infrastructure/git_checkpoints.py`, ADR 0027, ADR 0028

## Contexte

L'issue #4 demande de revenir au tour N : messages, fichiers, ou les deux, avec un instantané « commit ou stash » avant chaque outil modificateur. Le commit et le stash modifient l'historique ou la réserve de l'utilisateur. L'instantané de l'ADR 0028 (index temporaire dans le dépôt du projet) exige un dépôt et normalise les fins de ligne : un fichier CRLF y devient LF.

## Décision

- `/rewind [--mode chat|files|full] N` garde les tours 1 à N. Le mode par défaut, `chat`, ne touche pas au disque.
- Les captures vont dans un **dépôt Git fantôme** (`checkpoints/<aléa>/repo` à côté de `config.toml`), avec le projet comme `--work-tree`. Aucun dépôt n'est requis dans le projet. `info/attributes` désactive toute conversion : les octets sont conservés.
- Une capture est prise à la première écriture ou commande **acceptée** d'un tour, et une autre à la fin du tour : un tour en lecture seule ne coûte rien, et un tour annulé ou en erreur reste restaurable.
- Seuls les fichiers modifiés pendant les tours annulés sont restaurés. Un contenu changé entre deux tours ou depuis le dernier est un **conflit**, laissé tel quel (`domain/rewind.plan_restore`).
- Sans numéro, une liste fait choisir la demande à partir de laquelle annuler, puis le mode si des fichiers ont changé.
- Toute restauration est confirmée avec son diff, y compris en mode Auto ; l'état est relu après la confirmation.
- Les captures ne survivent pas à la session : supprimées en fin de chat, à `/clear` et à `/resume`. Un fichier verrouillé distingue une session en cours ; les dossiers non verrouillés sont purgés au lancement du chat.

## Alternatives écartées

- `git stash` ou commits automatiques dans le dépôt du projet : modifient ce que l'utilisateur gère lui-même.
- Restaurer tout l'arbre : écraserait le travail de l'utilisateur sur des fichiers que l'agent n'a pas touchés.
- Garder en mémoire le contenu avant `write_file` et `edit_file` : rien sur disque, mais `run_shell` ne serait plus annulable.
- Dossier temporaire du système : Windows ne le vide pas de façon fiable.
- Capture avant chaque outil : la granularité de `/rewind` est le tour.

## Conséquences

- Positives : fonctionne sans dépôt ; fins de ligne intactes ; index et historique de l'utilisateur intacts.
- Négatives / dette : copie en clair des fichiers non ignorés, qui reste après un arrêt brutal jusqu'au lancement suivant ; fichiers ignorés non restaurés ; un `.gitignore` situé au-dessus du projet n'est pas lu ; deux `git add -A` par tour qui écrit, lents au premier sur un gros projet ; une modification faite par l'utilisateur **pendant** un tour est attribuée à l'agent (le diff de confirmation la montre).
