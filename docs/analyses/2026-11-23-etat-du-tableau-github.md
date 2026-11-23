# État du tableau GitHub Projects « IA-CLI » (2026-11-23)

Source : <https://github.com/users/KragWu/projects/11> (privé), lu avec `gh project item-list`. 33 éléments, 19 champs.

## Vue d'ensemble

| Statut | Nombre | Éléments |
|---|---|---|
| Done | 14 | tickets #7, #11, #12, #21, #24 ; PR #25 à #33 |
| Todo | 3 | #1, #2, #8 |
| Backlog | 16 | #3, #4, #5, #6, #9, #10, #13 à #20, #22, #23 |

(Done = 5 tickets + 9 PR ; total 33.)

## Écarts entre le tableau et le code

| Ticket | Statut | Réalité constatée | Action suggérée |
|---|---|---|---|
| #1 REPL & UI | Todo | Prompt interactif (PR #32), complétion, historique, multiligne, Ctrl+C, interface Textual (PR #33) | Passer en Done, ou scinder : l'annulation « immédiate » n'est pas tenue (voir [ADR 0010](../adr/0010-annulation-cooperative-d-un-tour.md)) |
| #2 Parser d'arguments, mode `-p` | Todo | Seuls `--config-dir` et `--tui` existent (vérifié dans `cli.py`) ; ni `-p/--prompt`, ni `--model`, ni `--safe-mode` | Garder en Todo en précisant le reste : mode headless, `--model`, codes de sortie |
| #8 Modes Plan/Interactive/Auto | Todo | Confirmations d'écriture et de shell livrées ; pas de mode Plan ni Auto ; pas d'`interrupt()` | Rester en Todo, réduire le périmètre à Plan et Auto |
| #11 Bash persistant | Done | `run_shell` : un sous-processus par commande, pas de `cd` conservé | Soit renommer le périmètre, soit rouvrir (voir [ADR 0005](../adr/0005-confinement-et-confirmation-des-outils.md)) |
| #12 Outils fichiers | Done | Livré ; noms réels `read_file`/`list_files`/`search_files`/`write_file`/`edit_file` au lieu de `view_file`/`create_file`/`directory_list` | Mettre le ticket à jour |
| #21 Adaptateur tool calling | Done | Livré par un parseur de texte (ADR 0004) | Rien |

## Problèmes de suivi

1. **Aucune PR n'est liée à un ticket** (pas de `Closes #n` dans les corps lus). La traçabilité ticket → code repose sur la mémoire de l'équipe.
2. **Étiquettes irrégulières** : 12 éléments sur 33 en ont une. La PR #31 (refactoring) est étiquetée `bug`.
3. **Corps de PR vides** pour #27, #31, #32, #33 : les raisons des changements ne sont que dans les commits. Les ADR comblent une partie de ce vide.
4. **Aucune priorité ni estimation** dans le backlog.
5. **PR #25 et #26 co-écrites avec des assistants IA** (mentions Copilot, Gemini, Claude) : à garder en tête pour la relecture, car ces PR sont les plus grosses.

## Priorisation proposée du backlog

Critère : ce qui débloque la qualité d'usage d'un modèle local à contexte limité, puis ce qui est indépendant.

| Ordre | Ticket | Raison |
|---|---|---|
| 1 | #2 Mode non interactif | Petit, indépendant, rend la CLI scriptable et facilite les tests de bout en bout |
| 2 | #5 Contexte et compactage | La troncature `num_ctx` est déjà un mode d'échec connu ; la barre d'état affiche déjà le niveau de contexte |
| 3 | #15 Hiérarchie `IACLI.md` / `SYSTEM.md` | Étend un mécanisme existant (`IACLI.md` global) |
| 4 | #3 Persistance des sessions | Dépend de la forme de l'historique, donc après #5 |
| 5 | #8 Modes Plan/Auto | Sécurité : à traiter avant tout ticket qui multiplie les outils (#9, #13) |
| 6 | #13 Git, #14 `/doctor`, #23 tokens | Utiles, sans dépendance forte |
| 7 | #9 sous-agents, #6 fork, #4 rewind, #16-#20, #22 | Dépendent de #3, #5 et #8 |

Chaque ticket ci-dessus devrait produire un ADR avant son implémentation, et une ligne « Closes #n » dans sa PR.

## Ce que je n'ai pas fait

Je n'ai modifié ni le tableau ni les tickets. Les changements de statut du tableau ci-dessus sont des suggestions à appliquer par vous.
