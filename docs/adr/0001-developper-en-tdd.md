# 0001. Développer en TDD

- **Statut** : accepté
- **Date** : 2026-11-23 (décision antérieure, formalisée ici)
- **Sources** : `CLAUDE.md` (« Méthode de travail »), stratégie TDD de chaque ticket (#1, #2, #7, #8, #11, #12, #21, #24), `tests/`

## Contexte

La CLI pilote un modèle non déterministe qui peut écrire des fichiers et lancer des commandes. Les régressions sont coûteuses et difficiles à repérer à la main. Chaque ticket du tableau est écrit avec un critère d'acceptation Gherkin et une liste de tests à écrire (`test_…`).

## Décision

Toute fonctionnalité ou correction de bug commence par un test qui échoue, puis le code minimal, puis le refactoring. Les tests utilisent des **fakes** (`tests/fakes.py`, `fake_urlopen`) plutôt que Ollama ou la vraie CLI.

## Alternatives écartées

- Tests écrits après coup : le risque est de ne tester que ce qui marche déjà.
- Tests d'intégration contre un vrai Ollama : lents, non déterministes, impossibles en CI sans GPU.

## Conséquences

- Positives : 614 tests, couverture de 91,6 % (voir la [revue](../revues/2026-11-23-revue-statique.md)) ; les ports (`Protocol`) rendent les fakes triviaux.
- Négatives : les fakes peuvent diverger du vrai comportement d'Ollama ; le test de bout en bout reste manuel.
