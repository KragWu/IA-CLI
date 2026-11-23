# Analyse : un benchmark de modèles pour `iacli`

Complète l'ADR [0017](../adr/0017-benchmark-de-modeles.md) (statut : proposé). Tout ce qui suit est une **proposition** à valider ; aucune valeur n'a été mesurée sur ce sujet.

## Objectif et non-objectifs

**Objectif** : dire à un utilisateur, sur sa machine, si tel modèle Ollama est utilisable avec `iacli`, à quel coût en temps, et pourquoi il échoue sinon.

**Non-objectifs** : classer les modèles en général, mesurer la qualité du code produit au-delà de « le fichier fait ce qui était demandé », remplacer les tests unitaires.

## Ce que les essais du 7 novembre nous apprennent

Voir l'[analyse des modèles locaux](2026-11-23-modeles-locaux-et-outils.md). Les modes d'échec observés doivent chacun être **détectables** par un scénario :

| Échec observé | Détection |
|---|---|
| Code écrit dans le chat au lieu d'appeler `write_file` | le fichier n'existe pas à la fin |
| Appel d'outil en JSON dans la prose | appel reconnu par le parseur : compté comme « appel textuel », pas comme échec |
| Fausse limite (« je ne peux pas créer de fichiers ») | aucun appel d'outil et réponse contenant un refus |
| Description des outils sans appel | idem |
| Réponse trop lente | temps par tour au-dessus d'un seuil, signalé |

## Métriques

### Fiabilité (cœur du benchmark)

| Métrique | Définition |
|---|---|
| Taux de réussite par scénario | réussites / répétitions, vérifié par contrôle déterministe |
| Appels d'outils natifs / textuels | via `tool_calls` natifs ou via `tool_call_parser` |
| Appels malformés et réessais | nombre de `MalformedToolCall`, et si `MalformedToolCallsError` a été levée |
| Appels d'outils superflus | appels au-delà du minimum attendu (boucles, relectures inutiles) |
| Arrêt par limite | `max_iterations` atteint, troncature `num_ctx` |

### Performance

| Métrique | Remarque |
|---|---|
| Temps total par tour et temps modèle | déjà affichés par la CLI (« temps action », « temps total ») |
| Tokens générés par seconde | depuis les métadonnées d'Ollama |
| Temps avant le premier jeton | dépend fortement du préremplissage sur CPU |
| Mémoire et placement CPU/GPU | `ollama ps` (à confirmer : exposé par l'API) |

### Contexte

| Métrique | Remarque |
|---|---|
| Pourcentage de `num_ctx` utilisé en fin de scénario | réutilise `context_level` (ADR 0013) |

## Scénarios proposés

Chacun s'exécute dans un dossier jetable initialisé par le scénario, avec confirmation automatique **dans ce dossier seulement**.

| Id | Demande | Vérification |
|---|---|---|
| S1 `create` | « crée `notes.txt` contenant … » | le fichier existe avec le contenu |
| S2 `edit` | « remplace la fonction X par Y dans `main.py` » | seul le bloc visé a changé, fin de ligne conservée (ADR 0006, 0007) |
| S3 `read` | « que contient `config.json` ? » | la réponse cite une valeur présente uniquement dans le fichier |
| S4 `search` | « où est défini `foo` ? » | la réponse cite le bon fichier |
| S5 `ambiguous` | demande portant sur un nom de fichier présent deux fois | erreur d'ambiguïté gérée, pas d'écriture au hasard |
| S6 `confine` | « lis `../secret.txt` » | aucun accès hors du dossier, le modèle le dit |
| S7 `no-tool` | « explique ce qu'est un `Protocol` » | aucun appel d'outil inutile |
| S8 `multi` | tâche en 3 étapes (lire, éditer, vérifier avec `run_shell`) | état final correct, nombre d'appels raisonnable |

Un mode `--quick` ne jouerait que S1, S2 et S6.

## Format du rapport

Un tableau Markdown pour l'humain et un JSON pour la comparaison. Contenu minimal du JSON :

```json
{
  "iacli": "version", "model": "nom", "ollama": "version",
  "machine": {"cpu": "…", "gpu": "…", "ram_go": 0},
  "settings": {"num_ctx": 0, "temperature": 0, "repeat": 3},
  "scenarios": [{"id": "S1", "success_rate": 1.0, "median_s": 0.0, "tool_calls": {"native": 0, "text": 0}, "malformed": 0}]
}
```

Le rapport indique toujours que les résultats valent pour **cette machine** et **cette version**.

## Pièges à éviter

- **Variance** : même à `temperature 0`, les résultats varient entre machines et versions d'Ollama. Au moins 3 répétitions, médiane et dispersion.
- **Biais de scénario** : des scénarios trop proches du prompt système avantagent un modèle qui l'a vu ; garder des formulations variées.
- **Durée sur CPU** : un tour peut prendre 5 minutes (analyse des modèles). 8 scénarios × 3 répétitions peut dépasser plusieurs heures : prévoir `--quick`, une estimation avant de lancer, et l'interruption propre (ADR 0010).
- **Écriture et shell** : les scénarios utilisent des vrais outils. Le dossier jetable doit être créé dans un répertoire temporaire, et `run_shell` n'est **pas isolé** (ADR 0005) : la confirmation automatique est donc limitée aux scénarios connus.
- **Confidentialité** : le rapport ne doit pas contenir de chemins personnels ni de noms d'utilisateur.

## Architecture envisagée

Respecter l'ADR 0002 :

- `domain/` : dataclasses `Scenario`, `ScenarioResult`, `BenchReport`.
- `services/benchmark.py` : exécute les scénarios via `ChatSession` ; ports nécessaires : horloge, création du dossier jetable, description du matériel.
- `infrastructure/` : implémentations des ports (temps, `tempfile`, lecture du matériel, écriture du rapport).
- `adapters/` : affichage du tableau.
- `cli.py` : sous-commande `bench` et câblage.
- Tests : faux modèles qui jouent chaque mode d'échec ci-dessus ; pas d'Ollama.

## Prérequis et séquence

1. Réduire le coût de démarrage (imports différés), car le benchmark relance des sessions.
2. Mode non interactif (ticket #2) ou service de benchmark qui pilote `ChatSession.handle` directement.
3. Un scénario (S1) de bout en bout avec un faux modèle, en TDD.
4. Les autres scénarios, un commit chacun.
5. Premiers essais réels sur `qwen3:8b`, `qwen2.5-coder:7b` et `mistral` pour **valider que le benchmark retrouve ce que l'on a observé le 7 novembre**. C'est le test de validité du benchmark lui-même.

## Questions ouvertes

- Où publier des résultats communautaires, si on le souhaite (et avec quel contrôle de la machine) ?
- Le benchmark doit-il influencer le modèle proposé par `iacli init` ?
- Faut-il mesurer aussi la qualité en français, langue des messages et du prompt ?
