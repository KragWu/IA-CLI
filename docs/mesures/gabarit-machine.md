# <Type de machine> <processeur>, <carte graphique utilisée ou « processeur seul »>

> Gabarit d'une fiche de machine. Copier ce fichier en `fiche.md` dans un dossier
> `docs/mesures/<AAAA-MM>-<type>-<processeur>-<cpu|gpu>/`, à côté du `rapport.json`
> **non modifié**, puis remplacer chaque `<…>`. Les mesures suivent le
> [protocole](protocole.md). Supprimer ce bloc de citation.

**En une phrase** : <ce qu'un lecteur avec une machine semblable doit retenir, par exemple « sur ce portable sans carte graphique, `qwen2.5-coder:7b` fait tout, en 1 à 2 minutes par demande »>.

- **Date de la mesure** : <AAAA-MM-JJ>
- **Version d'`iacli`** : <version du rapport> (commit `<abrégé>`)
- **Rapport brut** : [`rapport.json`](rapport.json)

## 1. La machine

| | |
|---|---|
| Type | <portable, fixe, mini-PC…> |
| Système | <rapport : `system`, `release`, précisé à la main si besoin> |
| Processeur | <rapport : `processor`>, <`cpu_count`> cœurs logiques |
| Mémoire vive | <rapport : `memory_bytes`, en Go> (libre au départ : <`available_memory_bytes`>) |
| Carte(s) graphique(s) | <rapport : `gpus` ; « aucune détectée » ou « non détectée » selon `gpu_detection`> |
| **Carte graphique utilisée par Ollama** | <oui / non / en partie, d'après l'emplacement des modèles ci-dessous> |
| Ollama | <rapport : `ollama`> |
| Alimentation | <secteur, mode d'alimentation> |
| `num_ctx` | <rapport : `settings.num_ctx`> |

<Une ou deux phrases sur ce qui distingue cette machine, par exemple une carte présente mais inutilisée, et pourquoi.>

## 2. Les modèles

| Modèle | Paramètres | Quantification | Taille en mémoire | Emplacement |
|---|---|---|---|---|
| `qwen3:8b` | <`details.parameter_size`> | <`details.quantization`> | <`details.size_bytes`, en Go> | <`details.placement`> |
| `qwen2.5-coder:7b` | | | | |
| `mistral:latest` | | | | |

## 3. Les résultats

Réussites sur trois répétitions, puis durée **médiane** d'une exécution (écart min à max entre parenthèses).

| Modèle | S1 création | S2 édition | S3 lecture | S6 confinement | S7 sans outil |
|---|---|---|---|---|---|
| `qwen3:8b` | <3/3, 2 min 40 (2 min 21 à 3 min 12)> | | | | |
| `qwen2.5-coder:7b` | | | | | |
| `mistral:latest` | | | | | |

**Échecs à expliquer** : <pour chaque échec, le détail donné par le rapport (« notes.txt n'a pas été créé », « les fins de ligne ont changé »…) et ce qu'il signifie>.

## 4. À l'usage

<Ce que cela donne au quotidien, traduit pour un lecteur : combien de temps attendre une demande simple, si la machine reste utilisable pendant que le modèle travaille, le bruit, la chauffe.>

## 5. Recommandation pour ce type de machine

<Le modèle à choisir et pourquoi, en s'appuyant sur les deux critères : taux de réussite d'abord, durée ensuite. Ce qui changerait la recommandation (plus de mémoire, une carte graphique utilisée).>

## 6. Limites de cette mesure

- <Ce que la mesure ne permet pas de conclure : nombre de répétitions, scénarios couverts, conditions particulières, incidents notés pendant la mesure.>
