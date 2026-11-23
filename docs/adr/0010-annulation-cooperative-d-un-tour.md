# 0010. Annulation coopérative d'un tour (`cancel()`)

- **Statut** : accepté
- **Date** : 2026-11-23 (décision antérieure, formalisée ici)
- **Sources** : ticket #1 (scénario Ctrl+C), `src/iacli/services/chat.py` (`ChatSession.cancel`, `_is_complete_answer`), commits `20d5e2a`, `787d853`, `295a863`

## Contexte

L'utilisateur doit pouvoir interrompre un tour sans planter la session. Un appel au modèle ou une commande shell en cours ne peut pas être tué proprement.

`cancel()` a été écrit **avant** Textual, sans appelant en production, comme préparation demandée par le développeur (revue du 18 novembre, point 7 : « une annulation pendant la dernière étape jette une réponse déjà complète, à régler avant Textual »). C'est de là que vient la règle `_is_complete_answer`. Une question restée ouverte jusqu'au 20 novembre : Ctrl+C **à l'invite** quitte-t-il la session, ou vide-t-il d'abord la saisie comme Claude Code ? Le développeur a choisi de quitter immédiatement.

## Décision

`ChatSession.cancel()` est thread-safe, sans effet hors d'un `handle` en cours, mais **jamais perdu** une fois `handle` entamé. L'annulation est vérifiée **entre deux étapes du graphe**, sauf quand la réponse finale est déjà produite : elle est alors conservée. Un appel modèle ou shell en cours n'est pas coupé de force. Les outils déjà exécutés restent exécutés. La session ne lit jamais la saisie (`handle(saisie) -> bool`), ce qui permet à Textual de la piloter.

## Alternatives écartées

- Tuer le thread ou le processus : état incohérent, fichiers à moitié écrits.
- Annulation immédiate de l'appel modèle : non supportée de façon fiable par le client. **À confirmer.**

## Conséquences

- Positives : pas d'état corrompu ; mêmes règles pour la console et Textual.
- Négatives : « Génération annulée » peut arriver après la fin de l'étape en cours, donc pas « immédiatement » comme l'exigeait le ticket #1.
- Plusieurs correctifs Textual (`20d5e2a`, `787d853`, `295a863`) montrent que les courses entre Ctrl+C, Entrée et fermeture sont subtiles.
