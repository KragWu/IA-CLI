# 0017. Benchmark de modèles : `iacli bench`

- **Statut** : **proposé** (rien n'est implémenté)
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

## Conditions pour passer à « accepté »

1. Valider la liste de scénarios et de métriques de l'[analyse](../analyses/2026-11-23-benchmark-de-modeles.md).
2. Réaliser le ticket #2, décrit par l'ADR [0018](0018-mode-non-interactif.md) (ou décider que le benchmark pilote `ChatSession` directement).
3. Prototyper un seul scénario de bout en bout avec un faux modèle, en TDD.
