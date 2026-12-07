# Protocole de mesure d'une machine

Ce protocole sert à produire une [fiche de machine](gabarit-machine.md) **comparable** aux autres. Une mesure qui ne le suit pas reste utile, mais elle ne doit pas entrer dans le [tableau comparatif](README.md) sans le signaler.

Pour comprendre *ce que* mesure le benchmark et *pourquoi* il est construit ainsi, lire d'abord le [guide du benchmark](../guides/benchmarker-iacli.md). Ce protocole ne traite que d'une question : **comment obtenir des chiffres qu'on peut comparer d'une machine à l'autre ?**

## Pourquoi un protocole

Une durée dépend de beaucoup plus que du modèle. Chaque règle ci-dessous neutralise une cause d'écart qui n'a rien à voir avec la machine elle-même :

| Cause d'écart | Effet | Règle |
|---|---|---|
| Ordinateur portable sur batterie | le système bride le processeur : durées allongées, batterie vide avant la fin | secteur branché |
| Autres applications lourdes | elles prennent du processeur et de la mémoire au modèle | les fermer, ne pas utiliser la machine pendant la mesure |
| Mise en veille | la mesure s'arrête | désactiver la veille pendant la durée de la mesure |
| `num_ctx` différent | un contexte plus grand ralentit le modèle et prend plus de mémoire | `num_ctx = 8000` pour tous |
| `IACLI.md` personnel | change les réponses | déjà neutralisé par `iacli bench` (fichier vide) |
| Deux modèles en mémoire à la fois | la mémoire manque, Windows ou Linux se rabat sur le disque, le benchmark peut être tué | `iacli bench` décharge chaque modèle avant de passer au suivant |
| Chargement du modèle en mémoire | la première exécution d'un modèle est plus lente | `--repeat 3` et la **médiane** |
| Un succès ou un échec accidentel | un modèle n'est pas parfaitement déterministe | `--repeat 3` |

Sur le dernier point : Ollama garde un modèle chargé quelques minutes après usage. Seule la **première** exécution de chaque modèle paie le chargement (plusieurs secondes à plusieurs dizaines de secondes sur disque lent). Avec trois répétitions, la médiane écarte cette valeur ; avec une seule, elle la compterait.

## 1. Préparer

1. **Installer** `iacli` à jour (`python -m pip install .` à la racine du dépôt) et noter le commit : `git rev-parse --short HEAD`.
2. **Télécharger les trois modèles de référence**, toujours les mêmes pour que les fiches se comparent :

   ```bash
   ollama pull qwen3:8b
   ollama pull qwen2.5-coder:7b
   ollama pull mistral:latest
   ```

   `mistral` ne réussit presque rien avec `iacli` (il n'appelle aucun outil) : il sert de **témoin**. S'il réussit soudain les scénarios d'écriture, c'est `iacli` ou Ollama qui a changé, pas la machine.

3. **Créer une configuration dédiée**, pour ne pas toucher à la vôtre et figer `num_ctx` :

   ```bash
   mkdir bench-config
   ```

   puis le fichier `bench-config/config.toml` :

   ```toml
   [ollama]
   base_url = "http://localhost:11434"
   model = "qwen3:8b"
   num_ctx = 8000
   ```

4. **Vérifier qu'aucun modèle n'est chargé** : `ollama ps` doit afficher une liste vide (sinon `ollama stop <modèle>`).

## 2. Mettre la machine dans les conditions

- **Secteur branché** pour un portable. Noter le mode d'alimentation (Windows : `powercfg /getactivescheme` ; il n'est pas nécessaire de le changer, mais il faut le noter).
- **Veille désactivée** pour environ deux heures (sur processeur seul ; bien moins avec une carte graphique).
- **Applications lourdes fermées** : navigateur avec beaucoup d'onglets, éditeur de code, compilation, machine virtuelle ou conteneurs, jeu.
- **Lancer depuis un terminal indépendant**, pas depuis un éditeur ni un assistant de code : ils consomment de la mémoire et peuvent interrompre la commande quand elle manque.
- **Assez de mémoire libre.** `iacli bench` l'affiche au départ et avertit quand un modèle risque de ne pas tenir (environ 1,3 fois la taille de son fichier). Sur processeur seul, ne pas lancer tant que cet avertissement apparaît.
- **Ne pas utiliser la machine** pendant la mesure.

## 3. Lancer

```bash
iacli bench --config-dir bench-config \
  --model qwen3:8b --model qwen2.5-coder:7b --model mistral:latest \
  --scenarios S1,S2,S3,S6,S7 --repeat 3 --output rapport.json
```

Cela fait 45 exécutions : 3 modèles, 5 scénarios, 3 répétitions. Ces cinq scénarios forment le **socle** commun à toutes les machines : sans `--scenarios`, `iacli bench` en jouerait douze. Les autres se mesurent à part, dans un second rapport. Durée constatée sur processeur seul : **environ 1 h 30 à 2 h**. Avec une carte graphique utilisée, beaucoup moins.

Au début, `iacli bench` affiche la machine telle qu'il l'a détectée (processeur, mémoire, **carte graphique**, version d'Ollama). Après chaque modèle, il affiche **où Ollama l'a chargé** : `100 % CPU`, `100 % GPU` ou un partage. **Vérifiez ces deux lignes** : une carte graphique présente n'est pas forcément utilisée (pilote manquant, carte intégrée non prise en charge, modèle trop gros pour sa mémoire).

Le rapport est **réécrit après chaque exécution**. S'il est interrompu (`Ctrl+C`, coupure, mémoire), il garde les exécutions terminées, avec `"complete": false`. Un rapport incomplet ne donne au mieux qu'une ligne marquée *provisoire* dans le tableau comparatif, et seulement pour les modèles qui ont **toutes** leurs exécutions ; sinon il sert à comprendre ce qui s'est passé. Relancer avec un autre nom de fichier pour ne pas l'écraser.

## 4. Noter ce que le rapport ne sait pas

Le rapport JSON est fait pour être publié : il ne contient ni nom de machine ni nom d'utilisateur. En contrepartie, certaines informations sont à noter à la main :

- **le type de machine** : portable, fixe, mini-PC, serveur ;
- **l'alimentation** : secteur ou batterie, et le mode d'alimentation ;
- **le système** si le rapport est imprécis (édition de Windows, distribution Linux) ;
- **la carte graphique** si le rapport indique « non détectée » (Linux sans `lspci`, par exemple) ;
- **le ressenti** : ventilateur bruyant, machine inutilisable pendant la mesure, chauffe ;
- **les incidents** : une exécution interrompue, une mise à jour d'Ollama pendant la mesure.
- **les variables d'Ollama** modifiées (`OLLAMA_FLASH_ATTENTION`, `OLLAMA_KV_CACHE_TYPE`, `OLLAMA_VULKAN`…), qui changent durées et mémoire : voir [Régler Ollama](../guides/regler-ollama.md).

## 5. Transmettre

Gardez le fichier `rapport.json` **tel quel**, sans le modifier : c'est la preuve de chaque chiffre de la fiche. La sortie console peut l'accompagner (`console.txt` ; l'extension `.log` est ignorée par Git). Joignez-y les notes de l'étape 4. La fiche se rédige à partir de ces deux éléments, selon le [gabarit](gabarit-machine.md), dans un dossier `docs/mesures/<AAAA-MM>-<type>-<processeur>-<cpu|gpu>/`, par exemple `2026-11-portable-ryzen7-4750u-cpu/`.

Le suffixe `cpu` ou `gpu` dit **où les modèles ont tourné**, pas ce que contient la machine : la machine de référence a une carte graphique intégrée, mais ses modèles tournent sur le processeur, donc `cpu`.
