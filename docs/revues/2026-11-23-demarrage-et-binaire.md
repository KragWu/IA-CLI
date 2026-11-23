# Mesures du 2026-11-23 : temps de démarrage et binaire autonome

Réponse aux deux vérifications recommandées par l'ADR [0016](../adr/0016-choix-du-langage-python.md). Machine de développement Windows 11, Python 3.14.5, PyInstaller 6.22.3, venv jetable hors du dépôt. Mesures faites **une fois**, sur une seule machine : à reproduire avant d'en tirer des seuils.

## 1. Temps de démarrage

| Commande | Temps (s) |
|---|---|
| `python -c pass` (référence) | 0,16 à 0,18 |
| `iacli --help` (6 mesures) | 5,18 à 5,66 |
| `iacli --help`, tout premier appel | 76,6 (cache froid, cause non établie) |

`iacli --help` coûte environ **5,3 s**, soit 30 fois le démarrage de Python seul, pour n'afficher qu'une aide.

`python -X importtime -c "import iacli.cli"` donne environ 4,8 s pour `iacli.cli`, dont :

| Import | Cumul |
|---|---|
| `iacli.infrastructure.workspace_tools` (via `langchain_core.tools`) | 2,4 s |
| `iacli.services.chat` / `agent_graph` (via `langgraph`, `langchain_core.tracers`, `langsmith`) | 1,0 s chacun, en partie communs |

**Cause** : `cli.py` importe au chargement les modules qui tirent LangChain et LangGraph, même pour `--help` et `iacli init`, qui n'en ont pas besoin.

**Correction appliquée** (TDD, `tests/test_startup_imports.py`) : `cli.py` n'importe plus LangChain, LangGraph, `rich`, `prompt_toolkit` ni Textual au chargement ; `services/ports.py` n'importe `BaseTool` que pour le typage. Ces bibliothèques ne sont chargées que par `chat` et `--tui`.

| Commande (`python -m iacli.cli`) | Avant | Après |
|---|---|---|
| `--help` | 5,2 à 5,7 s | **0,73 à 0,83 s** |
| `init --help` | non mesuré | 0,74 à 0,82 s |

Ces « après » ont été mesurés sur le code source avec `PYTHONPATH=src`, pas sur la commande `iacli` installée, qui n'a pas été réinstallée. Le coût n'est pas supprimé, il est déplacé vers `chat` : les imports de `iacli chat` prennent **7,7 à 8,4 s** sur 4 mesures, plus que l'ancien `--help` car `langchain_ollama` n'était pas inclus dans celui-ci.

### Pistes pour `chat` (essayées le 2026-11-23)

Profil `-X importtime` des imports de `chat` (cumul, ordre de grandeur) :

| Bloc | Durée |
|---|---|
| paquet `ollama` (tiré par `langchain_ollama`) | ~2,0 s |
| `langchain_core` (tracers, messages, callbacks) | ~1,3 s et plus |
| `langgraph` | ~0,8 s |
| `prompt_toolkit` | ~0,5 s |
| `rich` + `markdown_it` | ~0,2 s |

| Piste | Résultat |
|---|---|
| **Différer `langsmith`** | Sans effet : il est importé par `langchain_core.tracers`, que `langchain_ollama` charge de toute façon. Aucun levier sans remplacer `ChatOllama`. |
| **Alléger `workspace_tools`** | Sans effet : son seul import lourd est `langchain_core.tools`, déjà payé par le reste du chat. |
| **Précharger en threads** pendant la configuration et les appels à Ollama | Gain mesuré : **0,3 s en moyenne, bruité** (de -0,3 à +0,7 s selon l'essai) avec 2 threads ; ~1 s avec 6 threads. Écarté : le GIL limite le gain, et les threads ajoutent un risque de verrous d'import pour un bénéfice faible. |
| **Message d'attente** | **Retenu** : `iacli chat` affiche `[iacli] Chargement des bibliothèques du chat…` sur la sortie d'erreur dès les premiers instants (~0,8 s) au lieu de 8 s de silence. Le coût réel reste. |

**Conclusion** : le plancher (~7 s sur cette machine) vient de `langchain_ollama`, `langchain_core` et `langgraph`, que le chat exige. Le réduire demanderait de ne plus dépendre de `ChatOllama` (client maison au-dessus de `OllamaClient`), ce qui est un choix d'architecture à discuter, pas une optimisation. À noter aussi : la machine de mesure a un contexte froid et un antivirus probable ; les valeurs sont à reproduire.

## 2. Binaire autonome (PyInstaller, mode dossier)

- Construction réussie avec `--collect-all iacli`, `--collect-submodules langchain_core` et `langgraph`, `--collect-data textual` et `rich` : environ 3 minutes.
- `iacli --help` et `iacli init --help` affichent la bonne aide. **Rien d'autre n'a été testé** : ni `iacli chat`, ni `--tui`, ni `init` complet (Ollama non sollicité).
- Taille : environ **45 Mo** (dossier).
- Démarrage : **5,3 à 6,3 s**, donc aucun gain par rapport à `pip install`.

**Conclusion** : un binaire règle le problème de **distribution** (pas besoin d'installer Python) mais **pas** celui du temps de démarrage, qui vient des imports. Les deux problèmes sont indépendants.

## Impact sur l'ADR 0016

- Le déclencheur « temps de démarrage » est **confirmé** (5,3 s) mais sa cause est le code, pas le langage.
- Le déclencheur « distribution » a une réponse partielle : le binaire fonctionne pour `--help`, reste à valider `chat` et `--tui`.
- Aucune de ces deux mesures ne justifie de changer de langage.

## Suites

| Priorité | Action |
|---|---|
| 1 | ~~Imports différés pour `--help` et `init`~~ : fait |
| 1 bis | ~~Réduire le démarrage de `chat`~~ : message d'attente seulement ; le reste exige un client Ollama maison (à débattre) |
| 2 | Tester `iacli chat` et `--tui` dans le binaire, avec Ollama |
| 3 | Refaire les mesures sur une autre machine et sous Linux |
