# 0015. Historique de saisie enregistré sur disque seulement sur demande

- **Statut** : accepté
- **Date** : 2026-11-18
- **Sources** : revue du 18 novembre (point 1), `domain/config.py` (`save_history`), `infrastructure/history.py`, commit `1558b0f`, `README.md`

## Contexte

La saisie avancée (ADR [0014](0014-saisie-console-rich-et-prompt-toolkit.md)) enregistrait l'historique **en clair** dans `~/.config/iacli/history`. Un secret collé dans le chat y restait. La CLI promettait pourtant de ne rien écrire sur le disque, et le README disait « en mémoire uniquement » : la documentation contredisait le code.

## Décision

Le développeur a choisi l'option recommandée : **historique désactivé par défaut**. Le réglage `[chat] save_history = false` (défaut) garde l'historique en mémoire pour la session ; `true` l'écrit dans `history`. Quand il est écrit :

- sous Linux et macOS, le fichier est en mode `0600` (resserré aussi sur un fichier existant : `1558b0f`) ;
- sous Windows, les droits du profil utilisateur s'appliquent ;
- aucun filtre ne reconnaît les secrets : c'est dit dans le README ;
- le même format de fichier est partagé par la console et Textual (port `HistoryStore`) ;
- un dossier de configuration en lecture seule retombe sur une saisie sans historique au lieu de planter.

## Alternatives écartées

- Activé par défaut : confortable, mais écrit des secrets potentiels sans que l'utilisateur l'ait demandé.
- Filtrer les secrets : faux sentiment de sécurité.

## Conséquences

- Positives : cohérent avec la promesse de la CLI ; décision de l'utilisateur, pas de l'outil.
- Négatives : pas de rappel des messages d'une session à l'autre sans réglage explicite.
