# 0009. Interface Textual en option (`--tui`), mode inline

- **Statut** : accepté
- **Date** : 2026-11-23 (PR #33 fusionnée)
- **Sources** : PR #33, ticket #1, mémoire projet « Migration Textual », `src/iacli/adapters/textual_chat.py`, commit `c5668e5`

## Contexte

La console `prompt_toolkit` + Rich (PR #32) fonctionne. Une interface Textual apporte une saisie multiligne plus riche et une barre d'état, mais change l'expérience de terminal.

### Comment la décision a été prise

Le 10 novembre, le développeur a précisé son objectif : **se rapprocher de l'expérience de Claude Code**. Claude Code est écrit en TypeScript avec Ink (React pour le terminal) ; l'équivalent Python le plus proche est Textual. L'ordre choisi : `rich` pour l'affichage, puis `prompt_toolkit` pour la saisie (voir [0014](0014-saisie-console-rich-et-prompt-toolkit.md)), puis Textual. Le « changement d'architecture » annoncé était un changement de **qui pilote la boucle** : avec Textual, c'est l'interface, pas `run_chat`. Le développeur a donc d'abord demandé de **préparer la découpe sans Textual** (`ChatSession.handle`, `cancel()`, port de lecture séparé), puis, le 20 novembre, a tranché trois points :

1. Textual en **option** `--tui` ;
2. **mode en ligne** (recommandation retenue) ;
3. Ctrl+C **quitte immédiatement**.

La souris non capturée et la confirmation au-dessus de la saisie viennent de ses essais du 20 novembre : il ne pouvait pas sélectionner du texte pour le copier-coller, et la première confirmation « écrivait par-dessus avant de disparaître ».

## Décision

- Textual est **opt-in** via `iacli --tui` ; la console reste le défaut.
- Mode **inline** (pas d'écran alternatif) et **souris non capturée**, pour garder la sélection de texte du terminal.
- `adapters/textual_chat.py` est le seul module qui importe `textual`.
- Chaque tour tourne dans un **thread daemon** (un worker Textual ferait attendre la fin de l'appel du modèle à la sortie).
- Confirmations posées au-dessus de la saisie : `o`/`y` accepte, tout le reste refuse.
- `--tui` est refusé hors terminal et avec `init`.
- **Ctrl+C quitte** l'application (décision notée en mémoire projet).

## Alternatives écartées

- Remplacer la console : perte d'un mode simple et scriptable.
- Écran alternatif (défaut de Textual) : la conversation disparaît du terminal à la fermeture et le copier-coller natif ne marche plus.

## Conséquences

- Positives : la logique de session (`ChatSession.handle`) est partagée ; des règles ont migré dans le domaine (`resolve_enter`, `context_level`, `format_duration`, `InputHistory`).
- Négatives : deux interfaces à maintenir ; `textual_chat.py` est le plus gros module (598 lignes) ; les attributs privés de `App` sont à ne pas écraser.
- Le ticket #1 reste « Todo » alors que son objet est livré (voir l'[analyse du tableau](../analyses/2026-11-23-etat-du-tableau-github.md)).
