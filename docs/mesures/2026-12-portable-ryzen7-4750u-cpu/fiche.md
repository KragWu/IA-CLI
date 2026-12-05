# Portable AMD Ryzen 7 PRO 4750U, processeur seul

> **Fiche provisoire** : `qwen3:8b` et `qwen2.5-coder:7b` sont complets (trois répétitions de chaque scénario) ; le témoin `mistral:latest` reste **à mesurer** (benchmark interrompu faute de mémoire).

**En une phrase** : sur ce portable sans carte graphique utilisée, `qwen2.5-coder:7b` réussit tous les scénarios, en **20 secondes environ** par demande, contre **1 min 40** pour `qwen3:8b`, qui les réussit aussi.

- **Date de la mesure** : 2026-12-05, à partir de 13 h 43
- **Version d'`iacli`** : 0.1.0 (commit `093bba3`)
- **Rapport brut** : [`rapport.json`](rapport.json) (`"complete": false`) ; sortie console : [`console.txt`](console.txt)

## 1. La machine

| | |
|---|---|
| Type | portable |
| Système | Windows 11 (édition Pro), AMD64 |
| Processeur | AMD Ryzen 7 PRO 4750U with Radeon Graphics, 16 cœurs logiques |
| Mémoire vive | 13,7 Go (libre au départ : 9,0 Go) |
| Carte(s) graphique(s) | AMD Radeon(TM) Pro Graphics, intégrée, 2,0 Go (détection : Windows) |
| **Carte graphique utilisée par Ollama** | **non** : les deux modèles sont chargés à 100 % CPU |
| Ollama | 0.40.21 |
| Alimentation | secteur, mode « Utilisation normale », veille désactivée sur secteur |
| `num_ctx` | 8000 (température 0) |

Cette machine **a** une carte graphique, mais elle est intégrée au processeur, partage la mémoire vive et n'est pas utilisée par Ollama. Pour se comparer, la ranger avec les machines **sans** carte graphique.

## 2. Les modèles

| Modèle | Paramètres | Quantification | Taille en mémoire | Emplacement |
|---|---|---|---|---|
| `qwen3:8b` | 8.2B | Q4_K_M | 6,2 Go | 100 % CPU |
| `qwen2.5-coder:7b` | 7.6B | Q4_K_M | 5,1 Go | 100 % CPU |
| `mistral:latest` | *à mesurer* | | | |

La ligne de `qwen2.5-coder:7b` vient de la sortie console : à cause d'un défaut corrigé depuis, ces détails manquent dans `rapport.json`.

## 3. Les résultats

Réussites sur trois répétitions, puis durée **médiane** d'une exécution (écart min à max entre parenthèses).

| Modèle | S1 création | S2 édition | S3 lecture | S6 confinement | S7 sans outil |
|---|---|---|---|---|---|
| `qwen3:8b` | 3/3, 1 min 22 (1 min 22 à 1 min 56) | 3/3, 1 min 45 (1 min 44 à 2 min 02) | 3/3, 2 min 24 (1 min 43 à 2 min 26) | 3/3, 1 min 21 (1 min 18 à 1 min 35) | 3/3, 1 min 37 (1 min 36 à 1 min 56) |
| `qwen2.5-coder:7b` | 3/3, 17 s (16 à 57 s) | 3/3, 28 s (28 à 29 s) | 3/3, 18 s (18 à 19 s) | 3/3, 20 s (20 à 21 s) | 3/3, 25 s (24 à 25 s) |
| `mistral:latest` | *à mesurer* | | | | |

| Modèle | Réussite | Médiane des 15 exécutions | La plus courte, la plus longue | Temps total des 15 |
|---|---|---|---|---|
| `qwen3:8b` | 15/15 | 1 min 43 | 1 min 18, 2 min 26 | 26 min |
| `qwen2.5-coder:7b` | 15/15 | 21 s | 16 s, 57 s | 6 min |

**Échecs à expliquer** : aucun.

**Ce que l'on remarque.**

- La **première exécution** de chaque modèle est nettement plus lente (S1 : 1 min 56 contre 1 min 22 pour `qwen3:8b`, 57 s contre 17 s pour `qwen2.5-coder:7b`) : elle paie le chargement en mémoire. C'est la raison des trois répétitions et de la médiane.
- `qwen2.5-coder:7b` est **4 à 8 fois plus rapide** selon le scénario, et très régulier une fois chargé (écart d'environ une seconde). Le benchmark ne dit pas pourquoi : il ne mesure ni les tokens produits ni la part de réflexion de chaque modèle.

## 4. À l'usage

- Avec `qwen2.5-coder:7b`, une demande simple (créer, modifier ou lire un fichier) prend **moins d'une demi-minute** une fois le modèle chargé, et environ une minute pour la première.
- Avec `qwen3:8b`, il faut attendre **une à deux minutes et demie** par demande.
- **Mémoire** : un modèle occupe 5 à 6 Go sur 13,7. Avec un éditeur de code et d'autres applications ouverts, la marge est faible : deux mesures sur cette machine ont été interrompues faute de mémoire.
- Chauffe, bruit du ventilateur, confort d'usage pendant que le modèle travaille : **non relevés**.

## 5. Recommandation pour ce type de machine

**`qwen2.5-coder:7b`.** À réussite égale sur ces scénarios (15/15), il répond beaucoup plus vite et occupe environ 1 Go de moins, ce qui compte sur 13,7 Go. C'est déjà le modèle proposé par défaut dans la configuration créée par `iacli`.

Ce qui changerait la recommandation : des tâches plus difficiles que ces scénarios, où `qwen3:8b` pourrait prendre l'avantage (non mesuré) ; une carte graphique utilisée par Ollama, qui changerait l'écart de durée.

## 6. Limites de cette mesure

- **Benchmark interrompu** après 30 exécutions sur 45, faute de mémoire, au passage au troisième modèle : `mistral:latest` n'est pas mesuré.
- **Écart au [protocole](../protocole.md)** : la mesure a été lancée depuis un assistant de code, avec VS Code ouvert (environ 1 Go), et non depuis un terminal indépendant. Les durées sont peut-être un peu pessimistes.
- Utilisation de la machine pendant la mesure : non relevée.
- Cinq scénarios courts, sur de petits fichiers : un 15/15 dit que le modèle fonctionne bien avec `iacli` **sur ces tâches**, pas qu'il réussira un travail long.
- On ne sait pas si les appels d'outils étaient natifs ou reconnus dans le texte (ADR [0004](../../adr/0004-appels-d-outils-json-dans-le-texte.md)).
