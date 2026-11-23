# Analyse : les modèles locaux et l'appel d'outils

Source : session du 7 novembre 2026 (essais réels du développeur sur sa machine), ADR [0004](../adr/0004-appels-d-outils-json-dans-le-texte.md) et [0013](../adr/0013-fenetre-de-contexte-num-ctx.md).

## Question

Pourquoi `iacli` répondait-il en texte au lieu d'écrire le fichier demandé ?

## Observations

Demande : « écris le code d'une calculatrice dans `calculatrice.java` ».

| Essai | Modèle | Résultat |
|---|---|---|
| 1 | `qwen2.5-coder:7b` | Réponse courte, refus honnête pour la météo ; pour le fichier : « je ne peux pas créer de fichiers » (**fausse limite inventée**) |
| 2 | idem, prompt corrigé | Code Java dans le chat, puis l'appel `write_file` en JSON dans un bloc ```` ```json ```` : 5 min 47 s |
| 3 | idem, parseur de blocs ajouté | Réponse en texte, aucun appel d'outil, 1 min 49 s |
| 4 | `mistral:latest` | Décrit les outils au lieu de les appeler ; 5 min 16 s |
| 5 | `qwen3:8b` | **Fonctionne** |

## Causes

1. **Le prompt système ne mentionnait pas l'écriture.** Il disait « utilise les outils pour lire et rechercher » : le modèle en déduisait qu'il n'avait pas le droit d'écrire. *Correctif* : lister les cinq outils, préciser les confirmations, interdire de nier ses capacités (test dédié).
2. **Appel d'outil dans le texte.** Le modèle écrit un JSON valide dans un bloc de code entouré de prose. *Correctif* : le parseur accepte désormais ces blocs (voir ADR 0004).
3. **Le modèle lui-même.** Avec `temperature 0`, `qwen2.5-coder:7b` choisit de façon **répétable** de répondre en texte. Ajouter des phrases au prompt a des rendements décroissants. Le problème n'est pas propre à un modèle : les 7B de cette génération sont peu fiables en appel d'outils.
4. **La lenteur est un problème de machine, pas de code.** `ollama ps` a montré `mistral` à **100 % CPU** avec 18 000 tokens de contexte (7,1 Go). À environ 5 tokens/s, un tour de 400 tokens prend plus d'une minute.

## Décisions et leçons

- **Choisir le modèle est une décision produit.** Le plan B « relancer automatiquement quand une réponse contient du code sans appel d'outil » a été écarté : heuristique fragile, et un tour de plus à 5 minutes sur CPU.
- **Un test de prompt ne prouve pas le comportement du modèle.** Le test vérifie le texte du prompt, pas que le modèle appellera l'outil : seul l'essai réel le dit. D'où l'intérêt de garder des essais manuels documentés.
- **Les correctifs restent utiles quelle que soit le modèle** : ils ont été commités ensemble (`d789b5e`) une fois `qwen3:8b` validé.
- **Pistes ouvertes** : choix et recommandation de modèle dans `iacli init` (le défaut actuel du wizard est à revoir au vu de ces essais, **à vérifier**), `/model` (ticket #22), baisse de `num_ctx` sur CPU.
