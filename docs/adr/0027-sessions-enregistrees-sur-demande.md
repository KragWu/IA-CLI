# 0027. Sessions enregistrées sur demande et reprises avec `/resume`

- **Statut** : accepté
- **Date** : 2026-12-17
- **Sources** : issue #3, `services/chat.py`, `infrastructure/session_store.py`, ADR 0015

## Contexte

L'issue #3 demande d'enregistrer chaque session (messages, métadonnées, checkpoint LangGraph) sous `~/.claude_ollama/sessions/`, puis de la reprendre avec `/resume`. Or l'ADR 0015 n'écrit la saisie que sur demande, et une session contient bien plus : les réponses et les sorties d'outils, donc le contenu des fichiers lus (un `.env`, par exemple).

## Décision

- **Désactivé par défaut** : `[chat] save_sessions = false`.
- Un fichier versionné par session dans `sessions/`, à côté de `config.toml` (et non `~/.claude_ollama`), sans sous-dossier par projet : une ligne JSON d'en-tête (projet, dates, première demande), puis une ligne JSON de messages. `/resume` ne lit que les en-têtes : charger les sessions entières prenait 1,6 s pour 200 sessions de 1,2 Mo.
- Enregistrement **après chaque tour**, pas seulement à `/exit` : une fenêtre fermée ne perd que le tour en cours.
- **Aucun checkpointer LangGraph.** D'un tour à l'autre, seul l'historique des messages persiste ; les compteurs du graphe repartent de zéro. Restaurer les messages restaure donc tout l'état.
- L'invite système n'est pas enregistrée : elle est reconstruite avec le modèle et l'`IACLI.md` actuels. Un fichier qui en contient une est refusé.
- Le mode d'exécution n'est pas restauré : un fichier ne peut pas réactiver le mode Auto.
- Une session ne se reprend que depuis son projet. L'identifiant est validé avant de devenir un nom de fichier.
- `/resume` sans identifiant fait choisir la session dans une liste interactive (port `ChatPresenter.choose_session` : `prompt_toolkit.choice` en console, une liste au-dessus de la saisie avec Textual) et la reprend aussitôt. Sans terminal interactif ou avec `-p`, la liste est affichée en texte. `prompt-toolkit` passe à `>=3.0.52` pour `choice`.
- `/clear` ouvre une nouvelle session sans écraser l'ancienne.
- `-p` et `bench` n'enregistrent rien.
- **Purge au lancement du chat** : les fichiers non modifiés depuis `session_retention_days` jours (30 par défaut, 0 : jamais) sont supprimés, même si l'enregistrement est désactivé. Cela limite la durée d'exposition des secrets.

## Alternatives écartées

- Activé par défaut, comme le demande l'issue : écrit des secrets potentiels sans que l'utilisateur l'ait demandé.
- `MemorySaver` : il reste en mémoire et ne persiste rien.
- `SqliteSaver` : une dépendance de plus, et un second propriétaire de l'historique à côté de `ChatSession`.

## Conséquences

- Positives : cohérent avec l'ADR 0015 ; format lisible ; aucun nouveau paquet.
- Négatives / dette : contenu en clair, sans filtre des secrets ; sous Windows, pas de droits restreints au-delà de ceux du profil ; la purge est définitive et n'a lieu qu'au lancement du chat ; deux fenêtres sur la même session : la dernière écriture l'emporte.
