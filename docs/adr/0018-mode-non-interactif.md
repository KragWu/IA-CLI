# 0018. Mode non interactif : `iacli -p "…"`

- **Statut** : **accepté** le 2026-11-24 (implémentation en cours, voir le plan)
- **Date** : 2026-11-23, décisions du 2026-11-24
- **Sources** : ticket #2 (parser d'arguments et mode non interactif), ticket #8 (modes Plan / Interactive / Auto), ADR [0002](0002-architecture-hexagonale-et-import-linter.md), [0005](0005-confinement-et-confirmation-des-outils.md), [0010](0010-annulation-cooperative-d-un-tour.md), [0017](0017-benchmark-de-modeles.md), `services/ports.py` (`ChatPresenter`, `ToolsFactory`), `services/chat.py` (`ChatSession.handle`), `cli.py`

## Contexte

Aujourd'hui `iacli` n'a qu'un mode : la conversation interactive (console ou `--tui`). Le ticket #2 demande un mode « sans interface » : `iacli -p "Explique ce fichier" --model qwen2.5-coder` traite la demande, écrit le résultat sur la sortie standard et quitte avec un code de sortie.

Ce mode est utile à des scripts, à des tâches planifiées, à la CI, et il sert de **test de bout en bout** de la CLI (ADR [0017](0017-benchmark-de-modeles.md)).

Ce que le code fait déjà et qui contraint le choix :

- `ChatSession.handle(texte)` traite une saisie sans jamais lire l'entrée (ADR 0002 et 0010) : un tour unique est donc possible sans la boucle de `run_chat`.
- Un tour qui échoue **ne lève pas d'exception** : `ChatSession` appelle `presenter.show_error(...)`. Le code de sortie ne peut donc pas venir de l'exception, mais de l'adaptateur de sortie.
- Les confirmations d'écriture et de commande shell passent par le port `ChatPresenter` (`confirm_file_write`, `confirm_shell_command`), avec **refus par défaut** (ADR 0005). Il n'y a personne pour répondre en mode non interactif : il faut une politique explicite.
- `main()` renvoie déjà 0 (succès), 1 (erreur) et 130 (interruption) ; `argparse` renvoie 2 pour des arguments invalides.

## Décision proposée

### 1. Interface en ligne de commande

```
iacli -p "texte"            # un seul tour, puis quitte
iacli chat -p "texte"       # équivalent
iacli -p - < demande.txt    # le texte est lu sur l'entrée standard (« - »)
iacli -p "texte" --model X  # modèle de ce lancement, sans modifier config.toml
```

- `-p/--prompt` et `--model` sont des options de `iacli` et de `iacli chat`, comme `--config-dir` et `--tui`.
- `--model` remplace `default_model` pour ce lancement. Il est vérifié comme aujourd'hui (installé, gère les outils) et peut aussi servir en mode interactif.
- `-p` est **incompatible** avec `--tui` et avec `init` (erreur d'arguments, code 2), comme `--tui` l'est déjà avec `init`.
- Sans `-p`, rien ne change.

### 2. Flux de sortie

| Flux | Contenu |
|---|---|
| **sortie standard** | uniquement la réponse finale du modèle, en texte brut, sans couleur ni markdown rendu |
| **sortie d'erreur** | tout le reste : chargement, appels d'outils, durées, avertissements de contexte, erreurs |

Ainsi `iacli -p "…" > resultat.txt` ou `| autre-commande` ne reçoit que la réponse. Aucun indicateur animé, aucune séquence ANSI, quelle que soit la sortie. Le texte reste neutralisé par `neutralize_control_characters` (ADR 0008).

### 3. Codes de sortie

| Code | Signification |
|---|---|
| 0 | le tour s'est terminé avec une réponse |
| 1 | erreur : configuration illisible, modèle absent, échec du tour (`show_error`), appels d'outil malformés répétés |
| 2 | arguments invalides (comportement d'`argparse`, déjà en place) |
| 130 | interruption (Ctrl+C) |

### 4. Politique de confirmation (la décision de sécurité)

Par défaut, en mode non interactif, **toute écriture et toute commande shell sont refusées**. La lecture, la liste et la recherche restent permises (confinement au projet inchangé). Le refus est renvoyé au modèle comme aujourd'hui, et noté sur la sortie d'erreur.

Pour autoriser, deux options **explicites et séparées** :

| Option | Effet |
|---|---|
| `--allow-write` | accepte `write_file` et `edit_file` |
| `--allow-shell` | accepte `run_shell` |

Les actions acceptées sont journalisées sur la sortie d'erreur (diff ou commande), pour garder une trace de ce qui a été fait sans personne devant l'écran.

Cette politique est le **premier jalon** du ticket #8 : le mode par défaut de `-p` correspond au mode « Plan » (lecture seule) et les deux options à un début de mode « Auto ». Le ticket #8 pourra les regrouper plus tard en modes nommés sans casser cette interface.

### 5. Architecture (ADR 0002)

- Un adaptateur `adapters/headless_chat.py` qui implémente `ChatPresenter` (pas `ConsolePresenter` : il ne lit pas la saisie). Il écrit la réponse sur la sortie standard, le reste sur la sortie d'erreur, applique la politique de confirmation et **mémorise** s'il a reçu une erreur ou une annulation.
- Aucun nouveau port. `ChatSession` n'est pas modifiée : `cli.py` crée la session avec ce presenter, appelle `handle(prompt)` une fois, puis traduit l'état de l'adaptateur en code de sortie.
- Le câblage reste dans `cli.py`. Les imports lourds restent différés (ADR 0016 et `tests/test_startup_imports.py`).

## Alternatives écartées

- **Sous-commande `iacli run "…"` ou `iacli ask`** : plus lisible, mais le ticket demande `-p`, et `-p` est l'usage établi des CLI d'agents. Une sous-commande pourra s'ajouter plus tard comme alias.
- **Une seule option `--yes` qui accepte tout** : trop large. Accepter une écriture ne devrait pas accepter une commande shell, qui n'est pas isolée (ADR 0005).
- **Demander les confirmations quand même, via le terminal (`/dev/tty`, `CONIN$`)** : se bloque en CI et en tâche planifiée, et c'est précisément ce qu'un mode non interactif doit éviter.
- **Tout accepter par défaut** : inacceptable avec un modèle qui peut se tromper ou être manipulé par le contenu d'un dépôt (ADR 0005, 0008).
- **Sortie JSON dès la première version** : utile pour le benchmark, mais pas nécessaire pour tenir la spécification. Voir les questions ouvertes.

## Conséquences

- Positives :
  - la CLI devient scriptable et testable de bout en bout ;
  - le benchmark (ADR 0017) peut piloter un vrai processus `iacli` en boîte noire, en plus de `ChatSession` ;
  - la sécurité par défaut est préservée (lecture seule).
- Négatives et risques :
  - **`--allow-shell` retire le dernier garde-fou** : `run_shell` n'est pas isolé, et un texte injecté dans un fichier du dépôt peut pousser le modèle à exécuter une commande sans qu'aucun humain la voie. À documenter clairement dans le README, avec la recommandation de l'utiliser dans un dossier ou un conteneur jetable.
  - **`--allow-write` a un risque voisin** : l'écriture est confinée au projet mais peut y détruire du travail non versionné.
  - le code de sortie dépend de l'état d'un adaptateur, ce qui est un peu moins direct qu'une exception : il faut le tester explicitement.
  - un tour non interactif sur CPU peut durer plusieurs minutes : pas de délai maximal global dans cette première version.

## Décisions du 2026-11-24

| # | Question | Décision |
|---|---|---|
| 1 | Slash-commands avec `-p` | **On garde l'analyse actuelle** (`parse_input`) : un seul traitement pour tous les modes, pas de chemin spécial à maintenir. Conséquence assumée : `-p "/clear"` est valide mais sans intérêt, et un texte commençant par `/` peut donner « commande inconnue ». |
| 2 | Action refusée | **Code 0** et une ligne sur la sortie d'erreur. |
| 3 | `--output-format json` | **Accepté si utile au benchmark** : à concevoir avec l'ADR 0017, en dernière étape (voir le plan). |
| 4 | Lecture de l'entrée standard (`-p -`) | **Dans la première version.** |
| 5 | `--timeout` | **À reporter** (voir ci-dessous) : à décider avec le benchmark. |

### Pourquoi reporter `--timeout`

L'annulation est **coopérative** (ADR 0010) : elle n'est vérifiée qu'entre deux étapes du graphe. Un appel au modèle ou une commande shell en cours n'est pas coupé de force. Un `--timeout` interne ne pourrait donc pas tenir sa promesse : sur un modèle lent (5 min par tour sur CPU), il ne s'appliquerait qu'après la fin de l'appel. Pour un script, la bonne limite est celle de l'extérieur (`timeout 300 iacli -p …`), qui tue le processus. Le benchmark fera de même avec son propre processus fils.

## Précisions validées le 2026-11-24

| # | Sujet | Décision |
|---|---|---|
| 1 | `IACLI.md` global | **Aucune option ajoutée.** Chargé comme en mode interactif ; le benchmark isolera ses mesures avec un `--config-dir` jetable (voir ci-dessous). |
| 2 | Texte vide (`-p ""`, `-p -` avec entrée vide) | Erreur d'arguments, **code 2**, message clair. |
| 3 | `-p -` sur un terminal sans redirection | **Erreur immédiate**, pas d'attente silencieuse. |
| 4 | Sortie des slash-commands | `/help` sur la **sortie standard** (c'est son résultat) ; notices sur la **sortie d'erreur**. |
| 5 | Réponse vide du modèle | **Code 1**, avec « réponse vide » sur la sortie d'erreur. |
| 6 | `--quiet` | **Reporté** tant qu'aucun besoin réel n'apparaît. |

### `IACLI.md` global : pourquoi il n'y a pas d'option

`handle_chat` lit `~/.config/iacli/IACLI.md` et l'**injecte dans le contexte** de chaque session. Ce fichier est personnel et modifiable. Deux conséquences quand on compare des exécutions :

- **Comportement différent** : deux personnes (ou deux machines) avec des `IACLI.md` différents donnent au même modèle des consignes différentes, donc des résultats différents pour la même demande. La même personne qui modifie son fichier entre deux essais change aussi l'expérience sans le savoir.
- **Contexte consommé** : le fichier occupe des tokens de `num_ctx` avant même le premier message. Le pourcentage de contexte affiché, et le moment où l'avertissement de 80 % se déclenche, dépendent de sa taille.

Pour un usage normal de `-p`, charger ce fichier est **voulu** : l'utilisateur veut que ses consignes s'appliquent. Le problème ne concerne que les **mesures comparables** (le benchmark).

Il n'y a pas besoin d'une nouvelle option : `--config-dir` existe déjà et `IACLI.md` est lu dans ce dossier. Le benchmark peut donc lancer chaque exécution avec un `--config-dir` jetable contenant un `IACLI.md` connu (ou vide), et l'indiquer dans le rapport. **Proposition : ne rien ajouter pour l'instant**, et traiter ce point dans l'ADR du benchmark.

## Plan de réalisation (TDD, un commit par étape)

| # | Étape | État |
|---|---|---|
| 1 | `--model` sur `iacli` et `chat` | fait (`8763aca`) |
| 2 | `-p` et ses validations (incompatibilités, texte vide, `-p -`) | fait (`9a0beae`) |
| 3 | `HeadlessPresenter` et câblage (flux standard / erreur, aucun ANSI) | fait (`e23396c`) |
| 3 bis | UTF-8 forcé sur les sorties redirigées (cp1252 sous Windows) | fait (`194debc`) |
| 4 | `--allow-write` et `--allow-shell`, actions acceptées journalisées sur la sortie d'erreur | fait |
| 5 | Codes de sortie (0, 1, 130, réponse vide) depuis l'état de l'adaptateur | fait avec l'étape 3 : sans eux, `-p` aurait répondu « succès » à tort |
| 6 | README et `CLAUDE.md` : section dédiée, avec l'avertissement de sécurité | fait |
| 7 | (avec le benchmark) `--output-format json` : réponse, appels d'outils, durées, tokens | fait le 2026-11-26 : schéma de l'ADR [0017](0017-benchmark-de-modeles.md), produit par `HeadlessPresenter.finish` ; pas de tokens par seconde (non exposés par le port) |

## Observations des essais réels (2026-11-24, `qwen3:8b`)

Demande : « Crée le fichier `notes.txt` contenant exactement le mot bonjour. », dans un dossier jetable.

| Essai | Résultat |
|---|---|
| Sans option | `write_file` appelé puis **refusé** (journal sur la sortie d'erreur), aucun fichier créé, code 0, durée totale 3 min 15 s |
| Avec `--allow-write` | fichier créé avec exactement `bonjour` (7 octets), diff journalisé en entier sur la sortie d'erreur, code 0, 1 min 15 s |

**Point faible constaté.** Les outils renvoient au modèle « Modification refusée par l'utilisateur : notes.txt », sans en donner la cause. Dans l'essai sans option, le modèle a répondu sur la sortie standard que « le fichier `notes.txt` existe déjà », ce qui est **faux**, et le code de sortie est 0 (décision du 2026-11-24). Un script qui ne lit que la sortie standard est donc trompé ; seule la sortie d'erreur dit la vérité (« Écriture refusée … --allow-write pour l'autoriser »).

Pistes, à trancher (non faites) :
1. **Message d'outil explicite** en mode non interactif : « refusée : aucune autorisation (mode non interactif) ». Le modèle sait alors pourquoi ; cela demande que le refus transporte une cause (le port `confirm_*` renvoie aujourd'hui un simple booléen).
2. **Code de sortie dédié** quand une action a été refusée faute d'option, pour qu'un script le détecte. Cela reviendrait sur la décision n° 2 (code 0).
3. **Ne rien changer** et documenter le risque.

Je recommande la piste 1 : elle corrige la cause (le modèle ne sait pas pourquoi) sans changer l'interface publique.

### Piste 1 réalisée (2026-11-24)

`create_workspace_tools` accepte `write_refusal` et `shell_refusal` (par défaut : « refusée par l'utilisateur », donc **aucun changement en mode interactif**, garanti par un test). Le mode `-p` fournit, via `partial`, des messages qui disent la cause : « mode non interactif, sans `--allow-write` ; l'utilisateur doit relancer avec cette option ». Aucun changement de port : le câblage reste dans `cli.py`.

Même essai réel, même modèle, sans option :

> Le fichier `notes.txt` ne peut pas être créé dans le mode actif. Pour écrire des fichiers, vous devez relancer la commande avec l'option `--allow-write`.

La réponse sur la sortie standard est maintenant **vraie et exploitable** (elle nomme l'option à ajouter). Le code de sortie reste 0, comme décidé : le modèle a répondu, et l'action refusée est tracée sur la sortie d'erreur.
