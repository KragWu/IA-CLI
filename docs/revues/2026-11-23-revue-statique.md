# Revue statique du 2026-11-23

Branche `docs/adr-et-analyses`, issue de `dev/keber/add-textual`. Outillage : `scripts/check.sh` (Windows, Python 3.14.5).

## Résultats des vérifications

| Vérification | Résultat |
|---|---|
| ruff (lint + format), mypy (linux et win32), import-linter | passent (« Toutes les vérifications sont passées ») |
| pytest | 614 réussis, 3 ignorés |
| Couverture | **91,6 %** (seuil 80 %) |
| `pip-audit` | non lancé (réseau requis : `scripts/check.sh --audit`) |

Je n'ai relu que les sorties d'outils et quelques points ciblés du code. **Ce n'est pas une relecture ligne à ligne.**

## Taille du code

4 291 lignes de source. Les plus gros modules :

| Module | Lignes |
|---|---|
| `infrastructure/workspace_tools.py` | 644 |
| `adapters/textual_chat.py` | 598 |
| `services/chat.py` | 451 |
| `cli.py` | 292 |

## Constats

### À corriger

1. **Documentation périmée** : `CLAUDE.md` annonce « une couverture d'environ 84 % » ; la mesure actuelle est de 91,6 %.
2. **Zones peu testées** :
   - `adapters/cli_presenter.py` : 52 % ;
   - `infrastructure/system.py` : 28 % (vérifications des prérequis de `init`) ;
   - `iacli/ollama.py` (shim de compatibilité) : 0 %.
   Le seuil global masque ces trous. Un seuil par module ou un test dédié pour `system.py` serait cohérent avec le TDD (ADR [0001](../adr/0001-developper-en-tdd.md)).
3. **`services/initialize.py`** : 80 %, branches d'erreur de téléchargement non couvertes.

### À surveiller

4. **Les services importent LangChain et LangGraph** (`agent_graph.py`, `chat.py`, `ports.py`, `tool_call_parser.py`). Le contrat import-linter ne l'interdit pas, mais cela entame la pureté de l'hexagone : voir ADR [0002](../adr/0002-architecture-hexagonale-et-import-linter.md). Décision à écrire explicitement.
5. **Confinement de `textual`** : garanti par `tests/test_architecture.py::test_textual_is_confined_to_its_own_adapter`, mais pas par un contrat import-linter. Les deux mécanismes coexistent ; un contrat `forbidden` unifierait la règle avec les trois autres.
6. **Taille de `workspace_tools.py` et `textual_chat.py`** : plusieurs responsabilités par fichier (outils fichiers, recherche, shell ; application, presenter, saisie). Un découpage est envisageable sans changer le comportement.
7. **Version de Python** : le projet cible `>= 3.11` mais les vérifications locales tournent sous 3.14. Aucune vérification en 3.11 n'est tracée (CI manuelle, ADR [0011](../adr/0011-qualite-locale-et-ci-manuelle.md)).
8. **`run_shell` non isolé** : risque connu et documenté (ADR [0005](../adr/0005-confinement-et-confirmation-des-outils.md)). La confirmation est la seule barrière ; le mode Plan du ticket #8 la renforcerait.

### Points positifs

- Contrats d'architecture exécutés automatiquement et respectés.
- Parseur d'appels d'outils isolé et testé à 98 %.
- Sécurité d'affichage traitée au niveau du domaine, avec une série de correctifs ciblés dans l'historique.
- Ruff, mypy sur deux plateformes et couverture appliqués avant commit.

## Suites proposées

| Priorité | Action |
|---|---|
| 1 | Corriger la valeur de couverture dans `CLAUDE.md` |
| 2 | Tests pour `infrastructure/system.py` et `adapters/cli_presenter.py` |
| 3 | Contrat import-linter pour `textual` ; trancher et documenter la dépendance LangChain des services |
| 4 | Lancer `scripts/check.sh --audit` et une exécution sous Python 3.11 |
