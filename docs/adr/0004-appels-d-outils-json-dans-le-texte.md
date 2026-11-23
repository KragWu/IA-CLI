# 0004. Reconnaître les appels d'outils écrits en JSON dans le texte du modèle

- **Statut** : accepté
- **Date** : 2026-11-23 (décision antérieure, formalisée ici)
- **Sources** : ticket #21, PR #31 (extraction du parser), `src/iacli/services/tool_call_parser.py`, `tests/test_tool_call_parser.py`

## Contexte

Les modèles locaux n'ont pas tous un *function calling* natif fiable. Ils écrivent alors l'appel dans leur réponse : `{"name": …, "arguments": …}`, plusieurs objets, un bloc ```` ```json ````, ou une balise `<tool_call>…</tool_call>`.

### Ce qui a été observé (7 novembre 2026)

Sur la machine de développement, trois modèles locaux ont été essayés avec la même demande (« écris une calculatrice dans `calculatrice.java` ») :

| Modèle | Comportement observé |
|---|---|
| `qwen2.5-coder:7b` (défaut d'alors) | Écrit le code dans le chat, ou l'appel `write_file` en JSON dans un bloc ```` ```json ```` au milieu de la prose ; affirme parfois ne pas pouvoir créer de fichiers |
| `mistral:latest` | Décrit les outils au lieu de les appeler ; propose une commande à copier à la main |
| `qwen3:8b` | **Fonctionne** (validé par le développeur) |

Deux correctifs ont suivi (commit `d789b5e`) : le prompt système liste les outils et interdit de nier ses capacités, et les blocs ```` ```json ```` entourés de prose sont convertis en appels d'outils. Un plan B (relancer le modèle quand une réponse contient du code sans appel d'outil) a été écarté : heuristique fragile et un tour de modèle de plus. Voir l'[analyse sur les modèles locaux](../analyses/2026-11-23-modeles-locaux-et-outils.md).

## Décision

Un parseur **pur** (sans entrée-sortie) convertit ces textes en vrais `tool_calls`. Règles retenues :

- le JSON est lu par `json.JSONDecoder.raw_decode`, pas par expression régulière ;
- une balise n'est un appel que si du JSON (`{` ou `[`) la suit et qu'elle n'est pas citée dans du code markdown ;
- une balise illisible donne un `MalformedToolCall` : l'erreur est **renvoyée au modèle** pour qu'il corrige, avec son propre budget de réessais ;
- si `done_reason == "length"` coupe l'appel, un message dédié suggère `num_ctx`.

Le parseur a été extrait du graphe dans la PR #31 pour être testé isolément.

## Alternatives écartées

- Expressions régulières : fragiles sur les JSON imbriqués et le markdown dans les arguments (le ticket #21 les évoquait ; l'implémentation a choisi `raw_decode`).
- Ne supporter que le function calling natif : exclut une partie des modèles locaux.

## Conséquences

- Positives : fonctionne avec des modèles hétérogènes ; logique testée à 98 %.
- Négatives : des heuristiques à maintenir (citations, balises mentionnées en prose) ; les faux positifs restent possibles.
