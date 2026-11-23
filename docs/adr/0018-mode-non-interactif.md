# 0018. Mode non interactif : `iacli -p "…"`

- **Statut** : **proposé** (rien n'est implémenté)
- **Date** : 2026-11-23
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

## Questions ouvertes

1. **Slash-commands avec `-p`** : `-p "/clear"` n'a pas de sens. Faut-il traiter le texte toujours comme un message, ou garder l'analyse actuelle (donc une erreur « commande inconnue » possible pour un texte commençant par `/`) ?
2. **Action refusée = succès ou échec ?** Proposition : code 0 avec une ligne sur la sortie d'erreur, car le modèle a pu répondre malgré tout. Un script qui veut être strict aurait besoin d'une option ou d'un code dédié.
3. **Format de sortie** : ajouter `--output-format json` (réponse, appels d'outils, durées, tokens) pour le benchmark et les scripts ? À décider avec l'ADR 0017.
4. **Lecture de l'entrée standard** (`-p -`) : à garder dans la première version ou à reporter ?
5. **Délai maximal** (`--timeout`) pour un script qui ne doit pas attendre indéfiniment un modèle lent.
6. **`IACLI.md` global** : chargé comme en mode interactif (proposition), mais faut-il un moyen de l'ignorer pour des mesures reproductibles ?

## Plan de réalisation (TDD, un commit par étape)

1. `--model` sur `iacli`/`chat` (test : le modèle demandé remplace le défaut, erreur si absent).
2. `-p` et ses incompatibilités (`--tui`, `init`), avec le texte brut sans appel au modèle (faux modèle).
3. `HeadlessPresenter` : flux standard/erreur, aucun ANSI, état d'erreur.
4. Politique de confirmation : refus par défaut, `--allow-write`, `--allow-shell`, journalisation.
5. Codes de sortie (0, 1, 130) depuis l'état de l'adaptateur.
6. README et `CLAUDE.md` : section dédiée, avec l'avertissement de sécurité.
