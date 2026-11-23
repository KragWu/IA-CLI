# 0016. Choix du langage : Python, et conditions d'une éventuelle migration

- **Statut** : accepté **rétroactivement** ; les raisons d'origine sont **à confirmer** par le développeur
- **Date** : 2026-11-23
- **Sources** : `pyproject.toml` (`requires-python >= 3.11`, dépendances), tickets #7 et #21, ADR [0002](0002-architecture-hexagonale-et-import-linter.md), [0003](0003-graphe-agent-langgraph-borne.md), [0013](0013-fenetre-de-contexte-num-ctx.md), [analyse des modèles locaux](../analyses/2026-11-23-modeles-locaux-et-outils.md)

## Contexte

Aucun document ni échange retrouvé ne justifie le choix de Python : il apparaît comme une évidence dans les tickets, qui prescrivent LangGraph (#7) et `ChatOllama` de LangChain (#21). Cet ADR **constate** le choix et ses conséquences, puis prépare une réponse à la question : *que ferait-on si ce choix se révélait mauvais à moyen ou long terme ?*

## Décision

Le projet est écrit en **Python ≥ 3.11**, avec LangChain/LangGraph pour l'agent, `rich`, `prompt_toolkit` et Textual pour le terminal.

Raisons qui tiennent d'après le dépôt (à valider) :

- l'écosystème de l'agent (LangGraph, `langchain-ollama`) est d'abord Python ;
- le goulot d'étranglement est le **modèle**, pas le langage : les essais montrent 1 à 5 min par tour sur CPU, et le temps de l'interpréteur est négligeable devant ;
- des bibliothèques de terminal mûres existent en Python (ADR [0014](0014-saisie-console-rich-et-prompt-toolkit.md)) ;
- `Protocol`, `dataclass`, mypy et import-linter permettent de tenir l'architecture hexagonale (ADR 0002).

## Ce qui pourrait faire douter (déclencheurs à surveiller)

| Signal | Pourquoi c'est un problème | Comment le constater |
|---|---|---|
| **Distribution** | `pip install` exige Python 3.11+ et un venv ; un utilisateur non développeur (le comptable ou l'écrivaine du cas d'usage de l'ADR 0007) n'a pas Python | retours d'installation, `iacli init` qui échoue sur les prérequis |
| **Temps de démarrage** | `iacli --help` importe LangChain, Rich, Textual | mesurer `iacli --help` ; seuil à fixer |
| **Fragilité du terminal Windows** | `prompt_toolkit` et `killpg` ont déjà demandé des replis et deux passes mypy (ADR 0011, 0014) | nombre de correctifs `:bug:` liés à la plateforme |
| **Dérive de LangChain/LangGraph** | dépendances très versionnées ; services couplés à leurs types | fréquence des mises à jour cassantes |
| **Concurrence** | tours dans un thread daemon, annulation coopérative (ADR 0009, 0010) | courses Ctrl+C déjà corrigées plusieurs fois |
| **Isolation de `run_shell`** | un langage compilé n'aiderait pas, mais un autre runtime pourrait faciliter un bac à sable | besoin de sécurité non couvert (ADR 0005) |

## Options si la décision devait changer

Ce sont des **hypothèses de réflexion**, sans mesure derrière.

1. **Rester en Python, changer la distribution** : binaire autonome (PyInstaller, Nuitka), `pipx`/`uv tool install`. Coût faible, aucun changement de code. Réponse la plus probable au problème de distribution.
2. **Migration progressive** (« étrangler ») : garder le cœur en Python et remplacer une couche à la fois, en s'appuyant sur les ports.
   - interface en autre langage parlant à un processus Python (protocole local) ;
   - ou, à l'inverse, outils (`run_shell`, recherche) en processus séparé.
3. **Réécriture complète** (TypeScript avec Ink, comme Claude Code, ou Go/Rust pour un binaire unique) : coût élevé, à justifier par un besoin non couvert par 1 et 2.

## Ce qui rend une migration moins risquée (acquis de l'architecture)

- `domain/` est du Python pur, sans dépendance : il se traduit tel quel (règles de saisie, neutralisation, formats de durée, fins de ligne).
- Les **ports** (`Protocol` dans `services/ports.py`) définissent le contrat de chaque adaptateur ; un nouvel adaptateur dans un autre langage reproduit ce contrat.
- La **suite de 614 tests** documente le comportement attendu ; elle servirait de spécification pour une réécriture.
- Le seul vrai couplage est l'écart noté en ADR 0002 : **les services importent les types LangChain/LangGraph** (`BaseMessage`, `BaseTool`, `StateGraph`). C'est le point à réduire en premier si l'on veut garder cette porte ouverte.

## Recommandation

Ne pas changer de langage aujourd'hui : rien de mesuré ne le justifie. En revanche, **préparer la réversibilité à faible coût** :

1. ~~Mesurer le démarrage de `iacli --help`~~ : fait, 5,3 s, causé par les imports de LangChain/LangGraph et non par le langage ([mesures](../revues/2026-11-23-demarrage-et-binaire.md)). Imports différés depuis : `--help` passe à environ 0,8 s.
2. ~~Tester une distribution en binaire autonome sur Windows~~ : fait pour `--help` seulement (PyInstaller, 45 Mo, démarrage inchangé). Reste à valider `chat` et `--tui`.
3. Décider si les types LangChain doivent rester dans les ports (ADR à écrire), faute de quoi la migration d'un composant coûtera plus.
4. Rouvrir cet ADR si **deux** déclencheurs du tableau se confirment sur plusieurs semaines.

## Alternatives écartées

Aucune n'a été comparée à l'époque (**à confirmer**). La comparaison ci-dessus est faite après coup et ne vaut pas décision d'origine.

## Conséquences

- Positives : démarrage rapide du projet, écosystème d'agents riche, architecture déjà isolée.
- Négatives : distribution plus lourde qu'un binaire unique ; dépendance forte à des bibliothèques qui évoluent vite.
