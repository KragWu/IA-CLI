# 0013. Fenêtre de contexte : `num_ctx` à 18 000, plafonné au modèle, avec alerte à 80 %

- **Statut** : accepté
- **Date** : 2026-11-06
- **Sources** : session de revue du 6 novembre, `domain/models.py` (`ModelInfo`), `domain/status.py` (`context_level`), `README.md` (section `num_ctx`), ticket #5 (compactage, backlog)

## Contexte

Ollama tronque silencieusement un prompt qui dépasse `num_ctx` : l'agent « oublie » le début de la conversation sans le dire. Un modèle local a un contexte limité et la mémoire d'une machine d'utilisateur est inconnue.

## Décision

1. `num_ctx` est configurable dans `config.toml`, **18 000 par défaut** (le développeur l'a proposé ; l'assistant a vérifié que c'était sous la limite de 32 768 du modèle par défaut d'alors et que rien n'imposait une puissance de 2).
2. `num_ctx` effectif = **min(valeur configurée, contexte maximal du modèle)**, avec un message au démarrage si plafonné. On ne prend pas le maximum du modèle comme défaut : certains annoncent 128 000 tokens, ce qui consommerait plusieurs gigaoctets de cache.
3. Le contexte maximal vient de `/api/show` (`model_info`). Le développeur a choisi **une seule méthode `model_info()`** qui renvoie capacités et contexte maximal (`ModelInfo`), plutôt que deux appels : un seul appel réseau et une évolution plus facile (taille, quantification…). Cela a coûté un refactor préalable sans changement de comportement (commit `:recycle:` séparé).
4. Une **métrique exacte** (tokens du prompt renvoyés par Ollama, pas une estimation en caractères) est affichée : `contexte> 14 400 / 18 000 tokens (80 %)`, avec alerte à 80 %. Le seuil est un pourcentage de `num_ctx`, donc il s'adapte seul au modèle.

## Alternatives écartées

- Élagage automatique des vieux tours : fait perdre de l'information à l'insu de l'utilisateur. Une alerte, puis un résumé déclenché par l'utilisateur (commande de récap, ticket #5), garde le contrôle côté utilisateur.
- Seuil propre à chaque modèle : de la configuration sans gain, vu le pourcentage.
- Deux méthodes de port (`model_capabilities` + `model_context_length`) : deux appels `/api/show`.

## Conséquences

- Positives : la perte de contexte devient visible ; la barre d'état de la console et de Textual réutilise `context_level`.
- Négatives : la mémoire grimpe avec `num_ctx` (7,1 Go observés pour `mistral` à 18 000 tokens, **100 % CPU** sur la machine de développement) ; à 18 000 tokens le préremplissage est lent sans GPU, ce qui a poussé à tester avec 8 000.
- Reste à faire : la commande de résumé/compactage (ticket #5).
