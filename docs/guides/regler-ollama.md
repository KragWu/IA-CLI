# Régler Ollama pour un modèle local plus rapide

Ce guide explique les **variables d'environnement d'Ollama** qui comptent pour `iacli` : ce qu'elles font, pourquoi elles jouent sur la vitesse ou la mémoire, et comment les régler sous Windows, Linux et macOS. Elles se règlent **côté serveur Ollama**, pas dans `config.toml` : `iacli` ne fait que lui envoyer des requêtes.

État au 7 décembre 2026, d'après la documentation d'Ollama (FAQ et `ollama serve --help`). Les valeurs par défaut changent d'une version à l'autre : vérifier avec la version installée (`ollama --version`). **Aucun de ces réglages n'a encore été mesuré avec `iacli bench`** sur la machine de référence : les gains annoncés ici sont attendus, pas mesurés.

## D'où vient la lenteur

Sur un processeur seul (cas du [portable de référence](../mesures/2026-12-portable-ryzen7-4750u-cpu/fiche.md)), le modèle entier est relu en mémoire pour chaque jeton produit. La vitesse dépend donc surtout de la **bande passante mémoire**, peu du nombre de cœurs. Trois postes coûtent du temps :

1. **Charger le modèle** (plusieurs secondes) : chaque fois qu'Ollama l'a déchargé.
2. **Lire la demande** (*prompt processing*) : invite système, descriptions des outils, historique, sorties d'outils. Avec `iacli`, c'est souvent le plus long, car les sorties d'outils peuvent être grandes.
3. **Écrire la réponse** : proportionnel au nombre de jetons produits.

Et un poste coûte de la mémoire : le **cache de contexte** (*KV cache*), qui grandit avec `num_ctx`.

## Les variables utiles

| Variable | Défaut | Conseil pour `iacli` | Effet |
|---|---|---|---|
| `OLLAMA_FLASH_ATTENTION` | désactivé (activé d'office pour certains modèles récents) | `1` | Calcul d'attention plus économe en mémoire. **Indispensable** pour quantifier le cache de contexte (ligne suivante). |
| `OLLAMA_KV_CACHE_TYPE` | `f16` | `q8_0` | Cache de contexte en 8 bits : environ **deux fois moins de mémoire**, perte de qualité minime. `q4_0` divise par quatre mais dégrade davantage : à mesurer avant de l'adopter. Sans effet si la flash attention est désactivée. |
| `OLLAMA_KEEP_ALIVE` | `5m` | `30m` en usage interactif | Durée pendant laquelle un modèle reste chargé après la dernière requête. Évite de recharger le modèle entre deux questions espacées. `-1` le garde indéfiniment (mémoire occupée en permanence). |
| `OLLAMA_MAX_LOADED_MODELS` | 3 sur processeur (3 par carte graphique) | `1` sur une machine juste en mémoire | Nombre de modèles chargés en même temps. Un second modèle peut pousser le premier hors de la mémoire, ou vers le disque d'échange (très lent). |
| `OLLAMA_NUM_PARALLEL` | 1 (auto selon les versions) | `1` | Requêtes servies en parallèle par modèle. Chaque requête parallèle **multiplie** la mémoire du cache de contexte. `iacli` n'envoie qu'une requête à la fois. |
| `OLLAMA_CONTEXT_LENGTH` | 4096 (selon les versions) | inutile pour `iacli` | Fenêtre de contexte quand le client n'en demande pas. `iacli` envoie toujours `num_ctx` de son `config.toml` ([ADR 0013](../adr/0013-fenetre-de-contexte-num-ctx.md)) ; utile en revanche pour d'autres clients, comme OpenCode, qui passent par l'API compatible OpenAI sans fixer la fenêtre. |
| `OLLAMA_MODELS` | `~/.ollama/models` | selon le disque | Emplacement des modèles. `iacli init` en tient compte pour vérifier l'espace disque. |
| `OLLAMA_HOST` | `127.0.0.1:11434` | ne pas changer | Adresse d'écoute. Doit rester cohérente avec `base_url` de `config.toml`. L'ouvrir sur `0.0.0.0` expose le modèle au réseau, sans authentification. |

### Carte graphique intégrée (AMD Radeon, Intel)

Ollama a un moteur **Vulkan** expérimental, activé par `OLLAMA_VULKAN=1` dans les versions récentes (**à vérifier** sur la version installée). Il peut faire travailler une carte graphique intégrée que les moteurs ROCm et CUDA ignorent. Le gain n'est **pas garanti** : une carte intégrée partage la mémoire du processeur, donc la même bande passante. Seule une mesure tranche (`iacli bench --quick`, voir plus bas). `ollama ps` indique où tourne le modèle (colonne `PROCESSOR`, par exemple `100% CPU` ou `100% GPU`).

### Ce qui n'aide pas

- **Régler le nombre de threads** (`num_thread`) : Ollama prend déjà le nombre de cœurs physiques. Ajouter les cœurs logiques (*hyperthreading*) ralentit souvent, car ils se disputent la même bande passante mémoire.
- **Augmenter `num_ctx` « pour être tranquille »** : le cache grandit et la lecture de la demande ralentit. 8 000 jetons suffisent aux scénarios du benchmark ; `iacli` borne déjà les sorties d'outils à la moitié de la fenêtre ([ADR 0021](../adr/0021-sorties-d-outils-bornees-par-le-contexte.md)).

## Régler les variables

Les variables sont lues **au démarrage du serveur** Ollama : il faut le redémarrer après chaque changement.

### Windows

1. Quitter Ollama (icône de la zone de notification, « Quit Ollama »).
2. Définir les variables pour l'utilisateur, par exemple dans PowerShell :

   ```powershell
   setx OLLAMA_FLASH_ATTENTION 1
   setx OLLAMA_KV_CACHE_TYPE q8_0
   setx OLLAMA_KEEP_ALIVE 30m
   setx OLLAMA_MAX_LOADED_MODELS 1
   ```

   (ou : Paramètres > Système > Informations système > Paramètres avancés du système > Variables d'environnement).
3. Relancer Ollama depuis le menu Démarrer. `setx` ne touche pas les terminaux déjà ouverts : en ouvrir un nouveau.

### Linux (service systemd)

```bash
sudo systemctl edit ollama.service
# Ajouter :
# [Service]
# Environment="OLLAMA_FLASH_ATTENTION=1"
# Environment="OLLAMA_KV_CACHE_TYPE=q8_0"
sudo systemctl daemon-reload && sudo systemctl restart ollama
```

### macOS (application)

```bash
launchctl setenv OLLAMA_FLASH_ATTENTION 1
launchctl setenv OLLAMA_KV_CACHE_TYPE q8_0
```

Puis quitter et relancer l'application Ollama.

### Vérifier que le réglage est pris en compte

- Le journal du serveur affiche sa configuration au démarrage : `%LOCALAPPDATA%\Ollama\server.log` sous Windows, `journalctl -u ollama` sous Linux, `~/.ollama/logs/server.log` sous macOS. Chercher `OLLAMA_FLASH_ATTENTION` et `OLLAMA_KV_CACHE_TYPE`.
- `ollama ps` pendant une conversation : la colonne `SIZE` doit baisser avec `q8_0` (à `num_ctx` égal).

## Mesurer plutôt que croire

Un réglage se juge comme un modèle : avec le [benchmark](benchmarker-iacli.md).

1. Mesure de départ : `iacli bench --quick --model <modèle> --output avant.json`.
2. Changer **une seule** variable, redémarrer Ollama.
3. Même commande avec `--output apres.json`, puis comparer réussites, durées et mémoire (`details` du rapport).

Le benchmark décharge lui-même chaque modèle après ses exécutions : `OLLAMA_KEEP_ALIVE` n'y change donc rien. En revanche, la flash attention, le type de cache et Vulkan changent les durées et peuvent changer les réponses. **Toute variable d'Ollama modifiée doit être notée dans la fiche de la machine** (voir le [protocole de mesure](../mesures/protocole.md)), sinon deux fiches ne sont plus comparables.
