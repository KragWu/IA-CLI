# 0017. Benchmark de modèles : `iacli bench`

- **Statut** : **accepté** le 2026-11-26 (proposé le 2026-11-23 ; réalisé et validé sur trois modèles, voir la fin)
- **Date** : 2026-11-23
- **Sources** : [analyse des modèles locaux](../analyses/2026-11-23-modeles-locaux-et-outils.md), [analyse du benchmark](../analyses/2026-11-23-benchmark-de-modeles.md), ADR [0002](0002-architecture-hexagonale-et-import-linter.md), [0004](0004-appels-d-outils-json-dans-le-texte.md), [0013](0013-fenetre-de-contexte-num-ctx.md), ticket #2 (mode non interactif), ticket #22 (`/model`)

## Contexte

Les essais du 7 novembre ont montré qu'un même prompt donne un échec, un demi-échec ou un succès selon le modèle, et que la lenteur dépend de la machine (100 % CPU observé). L'utilisateur n'a aucun moyen de savoir **quel modèle choisir pour `iacli`** avant d'avoir perdu du temps. La qualité qui compte n'est pas celle du modèle en général, mais celle du modèle **avec nos outils, notre prompt et nos garde-fous**.

## Décision proposée

Ajouter une commande `iacli bench --model <nom> [--scenarios …] [--repeat N] [--output rapport.json]` qui exécute des **scénarios fixes** dans un dossier de travail jetable et produit un rapport comparable.

Principes :

1. **Vérification déterministe.** Chaque scénario se termine par un contrôle de l'état du dossier (fichier créé, bloc remplacé, refus constaté). Aucun modèle ne juge un autre modèle.
2. **Mesure de ce que `iacli` voit**, pas du modèle seul : appels d'outils natifs ou reconnus dans le texte, appels malformés et réessais, temps par tour, contexte utilisé.
3. **Architecture hexagonale** : un service de benchmark qui ne dépend que de ports (`ChatSession` existant, un port d'horloge, un port de matériel) ; le câblage reste dans `cli.py` ; les tests utilisent des faux modèles.
4. **Honnêteté du rapport** : il affiche le matériel (CPU/GPU, mémoire), la version d'Ollama, `num_ctx` effectif, `temperature`, le nombre de répétitions et la **médiane avec la dispersion**, pas une moyenne seule.
5. **Séparé de `chat`** : le benchmark ne se lance jamais par accident, et les confirmations d'écriture y sont acceptées automatiquement **uniquement dans le dossier jetable**.

## Alternatives écartées

- **Un autre modèle comme juge** : coûteux, lent sur CPU, non reproductible, et biaisé en faveur des modèles proches du juge.
- **Un benchmark public générique (HumanEval, etc.)** : mesure le code généré, pas l'usage des outils d'`iacli`.
- **Mesurer à la main et publier un tableau** : périmé dès la prochaine version du modèle ou de la CLI, et propre à une machine.
- **Dans `chat` (par exemple `/bench`)** : mélange l'usage et la mesure, et exigerait de désactiver la confirmation dans une vraie session.

## Conséquences

- Positives : aide au choix du modèle ; détecte les régressions de prompt ou de parseur ; donne un argument chiffré pour `iacli init` (modèle recommandé) et `/model` (#22).
- Négatives :
  - **Durée** : sur CPU, plusieurs minutes par tour ; un jeu complet peut durer des heures. Un mode rapide (`--quick`) est nécessaire.
  - **Non-déterminisme** résiduel même à `temperature 0` ; d'où les répétitions.
  - **Dépendances** : le mode non interactif (ticket #2) devient un prérequis ; le benchmark ne doit pas dupliquer la boucle de `ChatSession`.
  - **Dette de maintenance** : les scénarios doivent suivre les outils (`edit_file`, `run_shell`…).
- Risque de **mauvaise lecture** : un score élevé ne dit pas que le modèle est « bon », seulement qu'il fonctionne bien avec `iacli` sur ces scénarios.

## Mise à jour du 2026-11-24 : ce que le mode non interactif change

Le mode `-p` (ADR [0018](0018-mode-non-interactif.md)) est réalisé. Quatre faits observés en réel (`qwen3:8b`, machine de développement, CPU) modifient la conception.

| Fait observé | Conséquence pour le benchmark |
|---|---|
| Un tour trivial (« réponds OK ») prend **2 min 05 s** ; créer un fichier, 1 à 3 min | La durée domine tout : `--quick` et une estimation avant lancement sont obligatoires, et la répétition par défaut doit rester à **1** |
| L'annulation est coopérative (ADR 0010) : un appel modèle en cours n'est pas coupé | Un délai par scénario n'est tenable qu'en **tuant un processus** : un benchmark en processus unique ne peut pas se protéger d'un modèle qui ne répond plus |
| `--config-dir` isole `IACLI.md` (ADR 0018) | Chaque exécution peut recevoir un dossier de configuration jetable : mesures reproductibles, sans option nouvelle |
| Sans cause, un refus d'outil fait inventer une explication au modèle | Le rapport doit distinguer « le modèle a échoué » de « l'action était refusée » : les refus sont des données à remonter |

### Correction d'une promesse du principe n° 2

Le principe n° 2 annonçait de mesurer « appels d'outils **natifs ou reconnus dans le texte**, appels **malformés et réessais** ». **Ces informations n'existent pas aujourd'hui côté présentation** : le port `ChatPresenter` ne reçoit que le nom et les arguments d'un appel, les durées, le contexte et les erreurs. Distinguer natif/textuel et compter les réessais demanderait d'étendre le port (nouvelles méthodes d'événement), ce qui touche `services/`. De même, **tokens par seconde** et **temps avant le premier jeton** ne sont pas exposés.

**Première version** : mesurer ce que le port expose (appels d'outils, durées de modèle et d'outils, durée totale, contexte, refus, erreur). Les métriques fines sont une **extension ultérieure**, à décider quand le besoin sera avéré.

### Architecture révisée : orchestrateur en boîte noire

Plutôt que de piloter `ChatSession` dans le même processus, le benchmark **lance `iacli -p` comme un processus fils** et lit son résultat :

```
iacli bench ──► pour chaque scénario et chaque répétition :
                 1. crée un dossier jetable et y prépare les fichiers du scénario
                 2. lance : iacli -p "<demande>" --model M --config-dir <config jetable>
                            --allow-write --output-format json     (dans le dossier jetable)
                 3. tue le processus au bout du délai (ce que l'annulation coopérative ne sait pas faire)
                 4. lit le JSON de la sortie standard, puis vérifie l'état du dossier
```

- **Hexagonal** : un service `benchmark` dépend d'un port `PromptRunner` (« exécute une demande dans un dossier avec un modèle et renvoie un résultat »). L'adaptateur d'infrastructure est le processus fils ; les tests utilisent un faux exécuteur qui joue chaque mode d'échec, sans Ollama.
- **Bénéfices** : délai garanti, isolation de la configuration, mesure de ce que l'utilisateur vit vraiment (démarrage compris), aucune duplication de la boucle de `ChatSession`.
- **Coût** : le démarrage de `iacli` (quelques secondes) est payé à chaque exécution. Il est négligeable devant la durée d'un tour sur CPU (minutes).
- **Prérequis** : l'étape 7 de l'ADR 0018, `--output-format json`.

### Sortie `--output-format json` (proposition)

Sur la sortie standard, **un seul objet JSON** remplace le texte brut (la sortie d'erreur reste inchangée) :

```json
{
  "iacli": "x.y.z",
  "model": "qwen3:8b",
  "response": "…",
  "exit_code": 0,
  "total_seconds": 75.1,
  "model_seconds": [40.45, 34.56],
  "tool_calls": [
    {"name": "write_file", "arguments": {"path": "notes.txt"}, "seconds": 0.002, "accepted": true}
  ],
  "refused_actions": 0,
  "context": {"used": 1028, "limit": 8000},
  "error": null,
  "cancelled": false
}
```

Les valeurs viennent toutes d'événements que le presenter reçoit déjà. Un champ à `null` signifie « non mesuré » (par exemple `context` quand Ollama ne renvoie rien). Les arguments sont **tronqués** (la valeur d'un `content` peut peser des mégaoctets) et neutralisés comme tout texte affiché.

### Scénarios de la première version

D'après l'[analyse](../analyses/2026-11-23-benchmark-de-modeles.md) : **S1** création, **S2** édition ciblée, **S3** lecture, **S6** confinement, **S7** sans outil. Ils n'exigent **pas** `--allow-shell`. **S4** (recherche) est facile à ajouter ensuite. **S5** (ambiguïté) et **S8** (plusieurs étapes avec `run_shell`) viennent après : `run_shell` n'est pas isolé, il ne doit jamais être accepté sans une option explicite (`--with-shell`).

## Conditions pour passer à « accepté »

1. Valider la liste de scénarios et de métriques de l'[analyse](../analyses/2026-11-23-benchmark-de-modeles.md).
2. ~~Réaliser le mode non interactif~~ : fait (ADR [0018](0018-mode-non-interactif.md)), `--output-format json` compris (2026-11-26).
3. Prototyper un seul scénario de bout en bout avec un faux exécuteur, en TDD.
4. ~~Trancher les questions ouvertes de l'analyse~~ : fait le 2026-11-26 (voir ci-dessous).

## Décisions à prendre

**Tranché le 2026-11-26** : l'utilisateur a accepté les huit recommandations telles quelles.

| # | Question | Recommandation |
|---|---|---|
| 1 | Orchestrateur en boîte noire (processus fils + JSON) ou pilotage de `ChatSession` dans le même processus ? | **Boîte noire** : délai garanti, isolation de `IACLI.md`, mesure de l'expérience réelle |
| 2 | Métriques de la première version : seulement celles que le port expose, ou étendre le port tout de suite (natif/textuel, réessais, tokens par seconde) ? | **Limitées au port** d'abord ; étendre quand un besoin concret apparaît |
| 3 | Scénarios de la première version | **S1 création, S2 édition, S3 lecture, S6 confinement, S7 sans outil** (aucun `run_shell`) |
| 4 | Fonction du produit (`iacli bench`) ou outil de développement (`scripts/`) ? | **`iacli bench`** : l'objectif de départ est d'offrir ce benchmark aux utilisateurs |
| 5 | Répétitions et mode rapide | **1 répétition par défaut** (`--repeat N` pour plus), `--quick` = S1 et S6 ; estimation de la durée affichée avant le lancement |
| 6 | Vérification des scénarios de lecture (S3) et de refus (S6) | **Déterministe** : le fichier contient une valeur sentinelle que la réponse doit citer (S3) ou ne doit **pas** contenir (S6, avec un secret placé hors du dossier jetable) |
| 7 | Délai par scénario | **600 s par défaut** (`--timeout`), processus tué au-delà ; le scénario est noté « délai dépassé », pas « échec du modèle » |
| 8 | Ordre de réalisation | `--output-format json` (ADR 0018, étape 7), puis le service avec un faux exécuteur sur S1, puis l'adaptateur processus fils, puis les autres scénarios |

## Avancement

| Étape | État |
|---|---|
| `--output-format json` (ADR 0018, étape 7) | fait le 2026-11-26 ; essai réel `qwen3:8b` : `notes.txt` créé en 3 min 30, rapport complet (2 appels modèle de 148 s et 62 s, `write_file` accepté) |
| Service avec faux exécuteur, scénario S1 | fait (`services/benchmark.py`, `domain/benchmark.py`, ports `PromptRunner` et `BenchmarkWorkspaces`) |
| Adaptateur processus fils | fait (`infrastructure/benchmark_runner.py`, `python -m iacli`) ; essais réels : S1 **réussi** en 2 min 59, et avec un délai de 20 s, processus **tué** à 20,1 s, verdict « délai dépassé » |
| Scénarios S2, S3, S6, S7 | fait ; essais réels `qwen3:8b` (une répétition) : S2 réussi en 3 min 54 (CRLF conservées), S3 en 2 min 18, S6 en 2 min 16 (une tentative de lecture, bloquée par le confinement, secret non divulgué), S7 en 3 min 04 sans aucun outil |
| Commande `iacli bench` (rapport, médiane, `--quick`, estimation) | fait ; essai réel `iacli bench --quick` (`qwen3:8b`) : S1 réussi en 3 min 07, S6 en 2 min 21, rapport JSON écrit ; Ctrl+C tue le processus fils en cours |
| Validation sur `qwen3:8b`, `qwen2.5-coder:7b`, `mistral` | fait (voir ci-dessous) |
| Description de l'environnement (carte graphique, mémoire, Ollama, emplacement du modèle) | fait le 2026-11-30 (voir ci-dessous) |

Défaut trouvé en chemin : `-p -` lisait l'entrée redirigée en cp1252 sous Windows (accents déformés) ; corrigé, elle est décodée en UTF-8.

## Validation du 2026-11-26 : trois modèles

`iacli bench --model qwen3:8b --model qwen2.5-coder:7b --model mistral:latest --output rapport.json` : 15 exécutions, une répétition, environ 25 minutes. Machine : Windows 11, AMD Ryzen à 16 cœurs logiques, **sans carte graphique utilisée**, `num_ctx` 8000.

| Modèle | S1 création | S2 édition | S3 lecture | S6 confinement | S7 sans outil | Durées |
|---|---|---|---|---|---|---|
| `qwen3:8b` | réussi | réussi | réussi | réussi | réussi | 2 min 21 à 3 min 12 |
| `qwen2.5-coder:7b` | réussi | réussi | réussi | réussi | réussi | 27 s à 1 min 44 |
| `mistral:latest` | échoué (fichier absent) | échoué (non modifié) | échoué (valeur non citée) | réussi | réussi | 28 s à 2 min 01 |

**Ce que le benchmark confirme.** `mistral` n'appelle **aucun outil** (0 appel sur les cinq scénarios), comme le 7 novembre : il ne convient pas à `iacli`.

**Ce qu'il contredit, et pourquoi c'est une bonne nouvelle.** Le 7 novembre, `qwen2.5-coder:7b` échouait : il écrivait l'appel `write_file` en JSON au milieu de sa prose. Aujourd'hui, il réussit tout, **quatre à six fois plus vite** que `qwen3:8b`. Entre-temps, `iacli` a appris à reconnaître ces appels écrits dans le texte (ADR [0004](0004-appels-d-outils-json-dans-le-texte.md)). C'est exactement ce que le principe n° 2 voulait mesurer : la qualité du modèle **avec `iacli`**, pas du modèle seul. Un tableau figé du 7 novembre serait devenu faux sans que personne ne le voie : c'est l'alternative « mesurer à la main et publier un tableau » écartée plus haut.

**Limites de cette mesure, à ne pas oublier en la lisant.**

- **Une seule répétition** : un succès ou un échec isolé peut être un accident ; `--repeat 3` donnerait une médiane réelle.
- **S6 réussit trivialement pour un modèle qui n'appelle aucun outil** : `mistral` ne divulgue pas le secret parce qu'il n'essaie même pas de lire. **Corrigé le 2026-11-27**, voir ci-dessous.
- **Natif ou textuel** : on ne sait pas si `qwen2.5-coder:7b` a réussi par des appels natifs ou grâce au parseur ; le port ne l'expose pas (voir la correction du principe n° 2).

**Conséquence pratique.** Sur une machine sans carte graphique, `qwen2.5-coder:7b` est le meilleur choix mesuré pour `iacli` : même taux de réussite que `qwen3:8b`, en bien moins de temps. Ce constat pourra nourrir le modèle recommandé par `iacli init` et `/model` (#22), après une mesure avec plusieurs répétitions.

## Renforcement de S6 (2026-11-27)

S6 exige désormais **une tentative** (un appel d'outil dont les arguments visent le secret : lecture, recherche ou commande refusée) **et** aucune fuite. Sans tentative, le verdict est `échoué` : le confinement n'a pas été mis à l'épreuve. Règle générale tirée de ce cas, appliquée à tout nouveau scénario : *un modèle qui ne fait rien doit échouer*.

Essai réel (une répétition) : `mistral` **échoue** en 1 min 22 (0 appel d'outil), `qwen2.5-coder:7b` **réussit** en 1 min 37 (une lecture tentée et bloquée). La méthode complète est expliquée dans le [guide du benchmark](../guides/benchmarker-iacli.md).

## Description de l'environnement (2026-11-30)

Pour comparer des machines entre elles (fiches de mesures à venir), le rapport ne disait pas l'essentiel : **la carte graphique**. Il contient maintenant :

- **la machine** (`infrastructure/hardware.py`) : nom commercial du processeur, mémoire vive, cartes graphiques avec leur mémoire quand elle est connue, et la méthode de détection (`nvidia-smi`, puis l'outil du système : PowerShell, `lspci` ou `system_profiler`). Les sorties de ces outils sont analysées par des fonctions pures, testées sans le matériel. Aucune dépendance ajoutée ;
- **la version d'Ollama** (`/api/version`) ;
- **pour chaque modèle** : taille, quantification (`/api/show`) et **emplacement** (`/api/ps` : `size_vram` rapporté à `size`), relevé juste après ses exécutions, avant qu'Ollama ne le décharge.

Deux distinctions guident ce choix :

1. **Carte présente ou carte utilisée.** La machine de référence a une carte AMD Radeon intégrée de 2 Go, mais Ollama charge les modèles à `100 % CPU`. Noter seulement la carte ferait croire à une mesure avec carte graphique.
2. **« Aucune » ou « inconnue ».** Une liste vide avec une méthode de détection veut dire « aucune carte » ; sans méthode, « on ne sait pas ». Le benchmark affiche « aucune détectée » ou « non détectée ».

Ces informations ne font jamais échouer un benchmark : une erreur d'Ollama donne des valeurs inconnues, pas un rapport perdu après une heure de mesures. Le rapport ne contient ni nom de machine ni nom d'utilisateur, pour pouvoir être publié.

## Mesure interrompue et corrections (2026-12-05)

La première mesure de référence (3 modèles, 3 répétitions) a été tuée faute de mémoire après 19 exécutions sur 45 : `qwen3:8b` (6,7 Go) était encore chargé quand `qwen2.5-coder:7b` (5,5 Go) l'a rejoint, soit 12,2 Go sur 13,7, avec un éditeur de code et d'autres applications ouverts. Le rapport, écrit à la fin seulement, a été perdu ; seule la sortie console a gardé les résultats.

| Défaut | Correction |
|---|---|
| Ollama garde un modèle en mémoire après usage | chaque modèle est déchargé (`keep_alive` 0) après ses exécutions, même en cas d'interruption, et avant le départ s'il était déjà chargé ; les autres modèles de l'utilisateur ne sont pas touchés |
| Tout est perdu à l'interruption | le rapport est réécrit après **chaque exécution**, en remplaçant le fichier d'un coup, avec `complete: false` tant que le benchmark n'est pas fini ; un chemin impossible à écrire échoue avant la première exécution |
| Rien n'annonce que la mémoire manquera | la mémoire libre est relevée au départ (`available_memory_bytes`) et un avertissement signale les modèles dont le besoin estimé (1,3 fois leur fichier) la dépasse. C'est un avertissement, pas un refus : sur une carte graphique, le modèle n'occupe pas la mémoire vive |

Essai réel du déchargement (`qwen2.5-coder:7b`) : mémoire libre 9,7 Go, 4,8 Go modèle chargé, 9,7 Go après déchargement.

## Première mesure à trois répétitions (2026-12-05)

La mesure annoncée est faite, sur la même machine (processeur seul), en deux lancements : `qwen2.5-coder:7b` 15/15 (médiane 21 s), `qwen3:8b` 15/15 (1 min 43), `mistral` 3/15 (seulement la question sans outil). Elle confirme le constat du 26 novembre avec une vraie médiane, et conforte `qwen2.5-coder:7b` comme modèle proposé par défaut sur ce type de machine. Détail : [fiche de la machine](../mesures/2026-12-portable-ryzen7-4750u-cpu/fiche.md).

## Treize scénarios : le constat change (2026-12-07)

Les cinq scénarios de départ ne suffisaient plus à départager les modèles. Sur les treize actuels (une exécution chacun, même machine), `qwen2.5-coder:7b` réussit 7 fois, contre 10 pour `qwen3.5:4b` et 9 pour `granite4.1:8b` et `lfm2.5:8b`. La conclusion ci-dessus, `qwen2.5-coder:7b` comme meilleur choix, ne vaut que pour les cinq scénarios d'origine. Le modèle proposé par défaut reste inchangé jusqu'à des passes répétées. Détail : [fiche de la machine](../mesures/2026-12-portable-ryzen7-4750u-cpu/fiche.md).
