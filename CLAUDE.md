# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Projet

IA-CLI (`iacli`) est une CLI Python (>= 3.11) pour discuter avec un modèle open source local via Ollama. Le README et les messages utilisateur sont en français ; garder le français pour les textes affichés et la documentation.

## Méthode de travail

- **TDD (Test Driven Development)** : le projet est développé en TDD. Écrire d'abord un test qui échoue, puis le code minimal pour le faire passer, puis refactorer. Toute nouvelle fonctionnalité ou correction de bug commence par un test.
- **Architecture hexagonale** : le projet vise à appliquer strictement ce style (ports et adaptateurs). Le domaine et les services ne dépendent jamais de l'infrastructure ni des adapters ; ils ne connaissent que les ports (`Protocol` dans `services/ports.py`). Les dépendances pointent toujours vers l'intérieur, et le câblage ne se fait que dans `cli.py`.

## Commandes

```bash
python -m pip install .            # installe la commande `iacli` (pas de mode editable documenté)
python -m pip install ".[dev]"     # pytest, pytest-cov, ruff, mypy, import-linter, pre-commit
scripts/check.sh                   # TOUTES les vérifications locales (ruff, format, mypy, lint-imports, pytest --cov)
scripts/check.sh --audit           # idem + audit des vulnérabilités des dépendances (réseau requis)
scripts/audit.sh                   # audit seul : venv jetable, pip-audit sur les seules dépendances du projet
python -m ruff check .             # lint (ajouter --fix pour les corrections sûres)
python -m ruff format .            # formatage
python -m mypy                     # typage (src) ; check.sh le lance aussi avec --platform linux et win32
lint-imports                       # contrats d'architecture hexagonale (import-linter)
python -m pytest --cov             # couverture (seuil 80 %)
pre-commit install --install-hooks && pre-commit install --hook-type pre-push   # hooks git (ruff + mypy au commit, pytest au push)
python -m pytest                   # toute la suite (pythonpath = src via pyproject.toml)
python -m pytest tests/test_chat.py::nom_du_test   # un seul test
iacli init                         # wizard : crée ~/.config/iacli/{config.toml,IACLI.md}, télécharge le modèle
iacli / iacli chat                 # conversation (chat est la commande par défaut)
iacli -p "texte" [--model M]        # un seul tour sans interface (réponse sur stdout, le reste sur stderr)
iacli bench [--quick] [--model M]… # benchmark de modèles sur scénarios fixes (ADR 0017), 30 s à 3 min par exécution sur CPU
```

Ruff (lint + format), mypy, import-linter et coverage sont configurés dans `pyproject.toml` ; il n'y a pas de build configuré. Les scripts `scripts/*.sh` se lancent avec Bash (Git Bash sous Windows). **Lancer `scripts/check.sh` avant de commiter.** `scripts/audit.sh` installe le projet dans un venv jetable pour auditer uniquement ses dépendances (auditer le Python global remonterait des paquets sans rapport). La CI GitHub (`.github/workflows/ci.yml`) est volontairement en déclenchement manuel (`workflow_dispatch`) car les minutes sont facturées ; Dependabot reste actif. Prérequis runtime : Git, ripgrep (`rg`) et Ollama sur `http://localhost:11434`.

## Vérification sous Linux (WSL)

Le projet est développé sous Windows mais doit rester portable (`killpg`, chemins, processus de `run_shell`). Pour lancer la suite sous Linux sans CI, utiliser une distro WSL (`wsl -l -q` pour les lister ; sur cette machine : `podman-machine-default`, Fedora 40 avec Python 3.12, sans pip ni git, utilisateur non root). Depuis Git Bash, à la racine du dépôt :

```bash
DISTRO=podman-machine-default

# 1. Copie propre du dépôt (état du dernier commit) dans le /tmp de la distro
git archive HEAD | wsl -d $DISTRO -- sh -c 'rm -rf /tmp/iacli && mkdir /tmp/iacli && tar -x -C /tmp/iacli'

# 2. Venv + dépendances (le Python système suffit, aucun droit root requis)
wsl -d $DISTRO -- sh -c 'python3 -m venv /tmp/iacli-venv && cd /tmp/iacli && /tmp/iacli-venv/bin/pip install -q ".[dev]"'

# 3. Toutes les vérifications, via un script passé sur l'entrée standard
cat <<'EOF' | wsl -d $DISTRO -- bash -s
cd /tmp/iacli
export PATH=/tmp/iacli-venv/bin:/usr/bin:/bin
PYTHON=python bash scripts/check.sh
EOF

# 4. Nettoyage
wsl -d $DISTRO -- sh -c 'rm -rf /tmp/iacli /tmp/iacli-venv'
```

Points à connaître :

- `git archive HEAD` ne copie que ce qui est **commité** : commiter (ou stasher) avant de tester. Cela évite aussi de polluer l'arbre Windows (`__pycache__`, `.mypy_cache`) et les problèmes de fins de ligne CRLF.
- Ne jamais écrire `PATH=...:$PATH` dans une commande `wsl -- sh -c '...'` lancée depuis Git Bash : `$PATH` est développé côté Windows (avec des parenthèses qui cassent le shell). D'où le script passé en entrée standard avec un heredoc entre quotes (`<<'EOF'`).
- Résultat attendu : tout passe, avec 1 test ignoré (`tests/test_workspace_tools.py`, page de code OEM propre à Windows) et une couverture d'environ 90 % (91,6 % mesuré sous Windows, 89,7 % sous WSL).
- `scripts/check.sh` lance mypy avec `--platform linux` puis `--platform win32` : les `# type: ignore[attr-defined]` dans `workspace_tools.py` couvrent les API propres à une plateforme (`killpg`, `CREATE_NEW_PROCESS_GROUP`, `windll`).

## Documentation pédagogique

`docs/` explique le *pourquoi* : décisions d'architecture (`docs/adr/`, une par décision, à écrire le jour où elle est prise), analyses (`docs/analyses/`) et revues statiques datées (`docs/revues/`). Point d'entrée : `docs/README.md`. Toute décision structurante nouvelle (couche, dépendance, comportement de sécurité) doit produire un ADR à partir de `docs/adr/0000-gabarit.md`.

## Architecture

Architecture en couches (ports et adaptateurs) sous `src/iacli/` :

- `domain/` : dataclasses de configuration et événements (`InitializationEvent`, `DownloadProgress`…).
- `services/` : cas d'usage (`initialize.py`, `chat.py`), contrats `Protocol` dans `ports.py`, et le graphe d'agent (`agent_graph.py`). Les services ne dépendent que des ports.
- `infrastructure/` : implémentations concrètes (client HTTP Ollama, config TOML, vérifications système, `workspace_tools.py` pour les outils lecture/liste/recherche/écriture/édition ciblée/shell).
- `adapters/` : sortie console (`cli_presenter.py`) et interaction de chat (`cli_chat.py`, confirmations, indicateur animé, minuteurs).
- `cli.py` : racine de composition (LangChain, LangGraph, `rich`, `prompt_toolkit` et Textual y sont importés dans les fonctions, pas au chargement : `--help` et `init` restent rapides, vérifié par `tests/test_startup_imports.py`) ; seul endroit qui câble infrastructure, adapters et services (`OllamaClientFactory`, `handle_init`, `handle_chat`). `iacli/ollama.py` n'est qu'un shim de compatibilité vers `infrastructure/ollama.py`.

Flux du chat : `handle_chat` vérifie la config et que le modèle est installé, lit `IACLI.md` (instructions globales injectées dans le contexte), crée un `ChatOllama` (temperature 0) puis appelle `run_chat`, boucle fine de lecture autour de `services.chat.ChatSession` : la session porte l'historique, le graphe et les slash-commands, ne lit jamais la saisie (`handle(saisie) -> bool`, `False` pour `/exit`) et s'interrompt via `cancel()` (thread-safe, sans effet hors d'un `handle` en cours, mais jamais perdu une fois `handle` entamé ; vérifié entre deux étapes du graphe, sauf quand la réponse finale est déjà produite (`_is_complete_answer`) : elle est alors conservée ; un appel modèle ou shell en cours n'est pas coupé de force). Le port `ChatPresenter` ne lit pas la saisie : la lecture bloquante est le port `ChatInput`, réuni avec lui dans `ConsolePresenter` que seule `run_chat` exige (une interface pilotée par événements comme Textual `--tui` appelle `handle` elle-même). Ctrl+C reste l'annulation de la boucle console. `services/agent_graph.build_control_graph` construit un graphe LangGraph : le modèle (injecté, compatible `bind_tools`) route vers l'exécution des outils, les `ToolMessage` sont réinjectés, et une réponse sans outil passe par un évaluateur avant la fin. Limite par défaut de 25 exécutions d'outils (`max_iterations`).

## Comportements à connaître

- Réflexion en direct (ADR 0020) : `cli.py` ne crée `ChatOllama(reasoning=True)` que si `ModelInfo.supports_thinking` (sinon Ollama répond 400). Dans ce cas seulement, le nœud `agent` appelle `stream`, transmet les morceaux à `ChatPresenter.show_thinking`/`end_thinking`, puis retire `reasoning_content` du message (jamais rejoué au modèle). Réflexion sans réponse ni outil : `EmptyAnswerError`. En `-p`, elle va sur stderr et dans le champ `thinking` du JSON, jamais dans `response`.
- Toute retouche de l'invite système ou d'une description d'outil se mesure au benchmark sur **tous** les scénarios : ne plus annoncer la confirmation a été essayé et rejeté (ADR 0022). Un complément propre à un modèle passe par `domain/model_profiles.system_prompt_addendum` (inséré par `ChatSession` avant `IACLI.md`, vide pour les autres modèles) ; seul `ministral-3` en a un (ADR 0024) : son garde-fou contre les consignes trouvées dans les fichiers doit rester en tête, sinon S11 échoue.
- Les chemins des outils de fichiers sont confinés au projet courant (`Path.cwd()`) ; les écritures et commandes shell exigent une confirmation utilisateur avec affichage du diff/de la commande. `run_shell` n'est pas isolé : seul son dossier de départ est le projet (délai max 600 s).
- `iacli init` s'arrête avant de créer la configuration si Python/Git/ripgrep manque ; les autres problèmes (Ollama injoignable, modèle introuvable, disque insuffisant) sont des avertissements. `iacli chat` refuse au contraire un `config.toml` illisible.
- Modes d'exécution (ADR 0025 et 0026) : `--mode interactive|plan|auto` et `/mode` (`/mode` et `/resume` sont les seules slash-commands avec argument, `SlashCommand.accepts_arguments`). La règle est `domain/execution_mode.tool_refusal`, appliquée avant l'outil par `build_control_graph(tool_refusal=…)` ; le refus est annoncé par `ChatPresenter.show_tool_refused`. En mode Plan, seuls les outils de `READ_ONLY_TOOLS` s'exécutent : tout nouvel outil en lecture doit y être ajouté. Maj+Tab appelle `ChatSession.cycle_mode` (port `ModeControl`, règle `domain/execution_mode.next_mode`), sans effet pendant un tour et sans Auto hors d'un lancement `--mode auto`. L'invite système ne dépend pas du mode. En mode Auto, `ChatSession` répond elle-même aux confirmations (`show_auto_approved_*`), sauf pour une commande reconnue par `domain/shell_denylist.denied_command` (liste intégrée + `[auto] shell_denylist`), qui retourne au presenter ; ce garde-fou n'est pas une barrière de sécurité.
- Sessions (ADR 0027) : avec `[chat] save_sessions = true` (faux par défaut), `ChatSession` enregistre l'historique sans l'invite système après chaque tour par le port `SessionStore` (`infrastructure/session_store.py`, `sessions/<id>.json`). `/resume [id]` reprend une session du même projet ; sans id, `ChatPresenter.choose_session` fait choisir dans une liste (console : `terminal_input.create_session_chooser`, Textual : liste au-dessus de la saisie ; texte et `None` sans terminal ou en `-p`) ; le mode n'est pas restauré. Au lancement du chat (pas avec `-p`), les sessions plus vieilles que `session_retention_days` (30 par défaut, 0 : jamais) sont supprimées, même enregistrement désactivé. Pas de checkpointer LangGraph : l'historique est tout l'état.
- Mode non interactif (`iacli -p "texte"`, `-p -` lit l'entrée standard, ADR 0018) : `cli.run_headless` crée une `ChatSession` avec `adapters/headless_chat.HeadlessPresenter` (port `ChatPresenter` sans lecture) et appelle `handle` une fois. La **réponse seule** va sur stdout, tout le reste sur stderr, sans ANSI ni indicateur ; les sorties redirigées sont forcées en UTF-8 (`use_utf8_output`, cp1252 sinon sous Windows). Écritures et `run_shell` sont **refusés par défaut** (personne ne confirme) ; `--allow-write` (`write_file`, `edit_file`) et `--allow-shell` (`run_shell`) les acceptent séparément et journalisent diff ou commande sur stderr. Le refus est expliqué au modèle par `write_refusal`/`shell_refusal` de `create_workspace_tools` (injectés par `partial` dans `handle_chat`) : sans cause il invente une explication ; le mode interactif garde « refusée par l'utilisateur ». Codes de sortie : 0, 1 (erreur ou réponse vide, déduit de l'état du presenter car un tour en échec ne lève pas), 2 (arguments invalides : texte vide, `-p` avec `--tui` ou `init`, `--allow-*` sans `-p`), 130. `handle_*` peut renvoyer un code, `main` le transmet. `--model` remplace `default_model` pour un lancement. Pas de `--timeout` : l'annulation est coopérative, utiliser `timeout` de l'extérieur. `--output-format json` (exige `-p`) : `HeadlessPresenter(output_format="json")` n'écrit rien sur stdout avant `finish`, qui y écrit un seul objet JSON ASCII (réponse, `model_seconds` depuis `show_action_timing("modèle", …)`, `tool_calls` avec durée et `accepted` rattachés au premier appel en attente du même nom, `refused_actions`, `context`, `error`, `exit_code`) ; c'est l'entrée du benchmark (ADR 0017).
- Benchmark (`iacli bench`, ADR 0017) : `cli.handle_bench` joue les scénarios de `services/benchmark.SCENARIOS` (S1, S2, S3, S4, S5, S6, S7, S8, S9, S10, S11, S12, S13 ; `QUICK_SCENARIOS` = S1, S6) via `run_benchmark`, qui dépend des ports `PromptRunner` et `BenchmarkWorkspaces`. En vrai, `infrastructure/benchmark_runner.SubprocessPromptRunner` lance `python -m iacli -p - --output-format json --allow-write` (demande sur stdin) dans un dossier jetable (`TemporaryWorkspaces`, les fichiers `outside` sont écrits dans le dossier parent) et **tue** le processus au délai ou sur Ctrl+C ; `isolated_config_dir` copie `config.toml` avec un `IACLI.md` vide. Le rapport décrit l'environnement : `describe_machine` (processeur, mémoire, cartes graphiques via `infrastructure/hardware.py`, analyse pure des sorties de `nvidia-smi`/PowerShell/`lspci`/`system_profiler` ; `gpus` vide + `gpu_detection` = aucune carte, `gpu_detection` None = inconnu), version d'Ollama et, par modèle, `services.benchmark.model_details` (taille, quantification, emplacement CPU/GPU depuis `/api/ps`, relevé juste après ses exécutions ; une erreur d'Ollama donne None, jamais un rapport perdu). Mémoire : `release_model` décharge chaque modèle (s'il est listé par `/api/ps`) avant le départ et dans un `finally` après ses exécutions ; `models_short_of_memory` avertit (jamais ne refuse) si le besoin estimé dépasse `available_memory_bytes`. Avec `--output`, `write_report` remplace le rapport après chaque exécution (`complete: false` jusqu'à la fin), dès avant la première. La vérification est pure (`Scenario.verify(instantané, rapport)`, valeurs sentinelles) ; `domain/benchmark.summarize` calcule taux, médiane et min/max sur les exécutions arrivées au bout. Les scénarios ne doivent jamais exiger `run_shell`, ni exécuter le code d'un modèle sans `--run-tests` : S9 juge une correction par `domain/python_check` (arbre syntaxique, arithmétique seule, tout le reste refusé). Seul S13 exécute du code (ADR 0019) : `--run-tests`, port `CodeRunner`, adaptateur `SubprocessCodeRunner` (processus tué au délai, sans isolement), résultats dans `report["executions"]` lus par la vérification pure, tests de référence `hidden_files` écrits après le tour.
- `--config-dir` est accepté sur `iacli`, `iacli chat` et `iacli init` et `iacli bench` (défaut `~/.config/iacli`, y compris sous Windows).
- Le README est la documentation utilisateur de référence : le mettre à jour avec tout changement de comportement visible (outils, limites, messages, configuration).
- Un appel d'outil renvoyé en JSON dans le texte du modèle (`{"name":..., "arguments":...}`, éventuellement plusieurs objets, un tableau `[{…}]`, ou bloc ```json) est reconnu pour les outils connus et converti en vrai tool call par `services/tool_call_parser.py` (logique pure). La forme `nom_d_outil {arguments}` (message entier, outil connu) l'est aussi (`parse_named_tool_calls`, ADR 0004). Le format `<tool_call>{...}</tool_call>` est converti même pour un outil inconnu (`ToolNode` renvoie l'erreur) ; une balise n'est un appel que si du JSON (`{` ou `[`) la suit (sinon simple mention en prose) et qu'elle n'est pas citée dans du code markdown (bloc ``` ou extrait `...`, balayage séquentiel pour ne pas toucher au markdown des arguments) et le JSON est lu par `raw_decode`, pas par regex. Une balise illisible donne un `MalformedToolCall` : l'erreur est renvoyée au modèle (`HumanMessage` marqué par `make_tool_call_feedback`) au lieu d'être affichée comme réponse, avec son propre budget `max_malformed_retries` (3 réessais consécutifs : le 4e appel illisible lève `MalformedToolCallsError`) hors `max_iterations` ; `_without_tool_call_feedback` retire ces échanges de l'historique en fin de tour (réussi ou en échec). Le message final de troncature (`num_ctx`) n'est utilisé que si toutes les tentatives de la série étaient tronquées (`malformed_truncated`). Si `done_reason == "length"` coupe un appel, `MalformedToolCall.truncated` (aussi quand la coupure suit directement la balise ouvrante) donne un message dédié (appel plus court) et une erreur finale qui suggère `num_ctx`. `AgentState.error` porte l'exception à lever. `_present_messages` n'annonce pas l'appel raté comme une réponse : seule la correction affiche « l'agent réessaie ». Pour `mistral` seulement (profil `domain/model_profiles.writes_python_tool_calls`, nom de base `mistral`, pas `ministral-3`), `ChatSession` passe `python_tool_calls=True` au graphe : `parse_python_tool_calls` lit par `ast` (jamais exécuté) un appel en pseudo-code Python (`write_file("a", "b")`, arguments nommés, variables affectées à des littéraux) dans un bloc de code sans langage ou Python, même entouré de prose, en dernier recours après les formes JSON (ADR 0023). Un nom de fichier seul est résolu s'il est unique dans le projet, sinon erreur d'ambiguïté.
- `edit_file(path, old_string, new_string)` remplace un bloc exact (une seule occurrence exigée, sinon erreur) dans un fichier existant, avec diff et confirmation ; `old_string` (en LF) est cherché dans le texte brut par `_find_block` (chaque `\n` vaut LF ou CRLF), donc le reste du fichier, même à fins de ligne mixtes, est conservé octet pour octet et seul le bloc remplacé prend la fin de ligne majoritaire. `write_file` crée ou réécrit un fichier entier (sur un fichier mixte, réécrire le même texte le normalise vers la fin de ligne majoritaire après confirmation ; à égalité ou sans fin de ligne, valeur par défaut) ; les deux partagent `confirm_and_save`, qui n'écrit pas si le fichier a changé pendant la confirmation (empreinte SHA-256 comparée avant l'écriture).
- La fin de ligne par défaut (nouveaux fichiers, égalité, fichier sans fin de ligne) vient de `[files] end_of_line` de `config.toml` (`auto` = `os.linesep`, `lf`, `crlf`) : résolue par `resolve_newline` (domaine) dans `cli.py`, puis injectée via `partial(create_workspace_tools, default_newline=...)` ; le port `ToolsFactory` des services ne change pas. Exception, `_default_newline_for` : les scripts shell (`.sh`, `.bash`, `.zsh`) et les `Makefile`/`GNUmakefile` ont toujours LF pour défaut, et les `.bat`/`.cmd` toujours CRLF, quel que soit le réglage (un fichier existant garde sa fin de ligne majoritaire).
- Tout texte affiché par le presenter (réponse, erreur, diff, chemin, commande à confirmer) passe par `domain/text.neutralize_control_characters` : les caractères de contrôle (ESC, retour chariot, C1…) et les caractères invisibles ou d'inversion du sens d'écriture (catégorie Unicode « format » : U+202E, bloc « tag »…) deviennent des `\x1b` visibles, sauf saut de ligne et tabulation, pour qu'un texte venu du modèle ou d'un dépôt ne pilote pas le terminal.
- Interface Textual (`iacli --tui`, opt-in, mode en ligne, souris non capturée) : `adapters/textual_chat.py` est le seul module qui importe `textual` (`ChatApp`, `TextualPresenter`, `PromptArea`), câblé par `cli.create_tui_app`/`run_tui`. Chaque tour tourne dans un thread daemon (un worker Textual ferait attendre la fin de l'appel du modèle à la sortie) ; le presenter renvoie ses lignes par `call_from_thread` et pilote l'indicateur animé et la barre d'état via le protocole `ChatScreen`. Les confirmations sont une question posée au-dessus de la saisie (`o`/`y` accepte, `n`/Entrée/Échap refuse, les autres touches sont ignorées ; refus par défaut). Les règles partagées avec la console sont dans le domaine (`resolve_enter`, `matching_commands`, `context_level`, `format_duration`, `InputHistory`) ; l'historique passe par le port `HistoryStore` (`infrastructure/history.py`, même format de fichier que `prompt_toolkit`). Attention : `App` Textual a des attributs privés (`_context`, `_animate`…) ; ne pas les écraser.
- Lecture/recherche ignorent les fichiers > 1 000 000 octets ; sorties d'outils tronquées à 30 000 caractères **et à `num_ctx // 2` jetons estimés** (`domain/context.py`, `output_tokens` injecté par `cli.py`, ADR 0021), `read_file(start_line=…)` lit la suite ; un refus d'Ollama pour contexte dépassé est expliqué en français et les sorties d'outils du tour sont retirées de l'historique ; recherche limitée à 100 correspondances (troncature signalée, pas une erreur).
- Les durées (modèle, outils, total incluant le temps de confirmation) sont affichées après chaque tour.
- `OLLAMA_MODELS` définit l'emplacement des modèles pour le calcul d'espace disque.

## Tests

Les tests utilisent des fakes (`tests/fakes.py`, `tests/conftest.py` avec `fake_urlopen` pour le HTTP) plutôt que la vraie CLI ou Ollama. Pour tester un service, injecter des fakes de ports au lieu de patcher l'infrastructure.

## Conventions de commit

Les messages de commit commencent par un gitmoji (ex. `:bug: Fix timer display`, `:wheelchair: Add timers on processes`, `:tada:`).
