# 0026. Mode Auto et liste noire de commandes

- **Statut** : accepté
- **Date** : 2026-12-13
- **Sources** : ticket #8, `domain/shell_denylist.py`, `services/chat.py`

## Contexte

Confirmer chaque action freine les tâches longues. Le ticket #8 demande un mode où « l'exécution est directe sauf si la commande correspond à une liste noire ».

## Décision

- `--mode auto` ou `/mode auto` : écritures et commandes s'exécutent sans question ; le diff ou la commande reste affiché (et écrit sur la sortie d'erreur avec `-p`).
- Une commande reconnue par la liste noire n'est pas interdite : elle **redemande une confirmation**. Avec `-p`, personne ne peut répondre, elle est refusée.
- La liste intégrée (domaine) peut être complétée, jamais réduite, par `[auto] shell_denylist` : du texte cherché en mots entiers, pas des expressions régulières.
- La politique est dans `ChatSession`, qui répond aux rappels de confirmation des outils ; l'infrastructure ne connaît pas les modes.
- `--allow-write` et `--allow-shell` sont refusés avec `--mode auto` : le second passerait outre la liste noire.
- Le mode n'est pas réglable dans `config.toml`, pour ne pas rester actif par oubli.

## Alternatives écartées

- Refuser toujours les commandes de la liste : un faux positif bloquerait sans recours.
- Liste entièrement configurable : sans réglage, le mode Auto n'aurait aucun garde-fou.
- Une liste d'autorisation de commandes : plus sûre, mais trop restrictive pour le besoin du ticket.

## Conséquences

- Positives : tâches longues sans surveillance de chaque action, erreurs grossières interceptées.
- Négatives / dette, **la liste noire n'est pas une barrière de sécurité** :
  - elle se contourne (variable, script écrit puis lancé, autre interpréteur, nouvelle syntaxe) ;
  - `run_shell` n'est pas isolé : un texte piégé dans le dépôt peut faire exécuter une commande sans relecture ;
  - les écritures ne sont pas filtrées, y compris sous `.git/` (un hook ou un réglage git peut lancer du code).
  Réserver ce mode à un dossier ou un conteneur jetable, ou à un dépôt de confiance versionné.
