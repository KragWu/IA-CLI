# 0014. Console : `rich` pour l'affichage, `prompt_toolkit` pour la saisie

- **Statut** : accepté
- **Date** : 2026-11-10 (PR #32 fusionnée le 2026-11-20)
- **Sources** : ticket #1, PR #32, `adapters/terminal_render.py`, `adapters/terminal_input.py`, `tests/test_architecture.py`

## Contexte

Le ticket #1 demande un REPL interactif : multiligne, complétion Tab des slash-commands, historique, Ctrl+C/Ctrl+D. L'assistant avait d'abord jugé `rich` « peu utile ». Le développeur a demandé pourquoi, en rappelant que l'objectif est de **se rapprocher de Claude Code**.

## Décision

L'assistant a révisé son avis : il avait mélangé deux bibliothèques de rôles différents.

- **`rich`** : affichage seul (markdown des réponses, diffs colorés). Gain visible maximal pour un effort faible.
- **`prompt_toolkit`** : saisie (Entrée envoie, `\`+Entrée / Ctrl+J / Alt+Entrée passent à la ligne, Tab complète, historique, barre d'état). Plus risqué sous Windows (console, Ctrl+C).

Ordre retenu, un commit par étape : annulation propre (« Génération annulée »), markdown, diffs colorés, slash-commands (`/help`, `/clear`, `/context`), puis saisie avancée. Les deux bibliothèques ne sont importées que dans `adapters/` : `test_architecture.py` l'impose.

Garde-fous ajoutés par les revues suivantes :
- repli sur `input()` si `PromptSession` ne peut pas démarrer (console sans tampon d'écran) : commit `4ffc62b` ;
- le rendu markdown n'est actif que sur un terminal ;
- `\` en fin de ligne continue la saisie : limite connue et acceptée (un chemin Windows terminé par `\` ne peut pas être envoyé tel quel).

## Alternatives écartées

- Ne rien ajouter (CLI minimale) : éloigne du but poursuivi.
- Remplacer le spinner maison par `rich.status` : n'apporterait rien de visible, et le spinner maison était déjà testé.
- Textual d'emblée : changement d'architecture (voir [0009](0009-interface-textual-optionnelle.md)).

## Conséquences

- Positives : l'expérience se rapproche de Claude Code sans toucher aux services.
- Négatives : un test de complétion dépend d'un petit délai (0,5 s) et pourrait être instable sur une machine lente ; `_TextMarkdown` s'appuie sur des attributs internes de `rich` (repli et test de comportement en place).
