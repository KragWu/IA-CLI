# 0011. Qualité vérifiée en local, CI GitHub en déclenchement manuel

- **Statut** : accepté
- **Date** : 2026-11-23 (décision antérieure, formalisée ici)
- **Sources** : PR #27, PR #28, PR #29, `scripts/check.sh`, `scripts/audit.sh`, `.github/workflows/ci.yml`, `.pre-commit-config.yaml`

## Contexte

Le 7 novembre, le premier run de GitHub Actions a échoué sur `ubuntu-latest` (mypy : `CREATE_NEW_PROCESS_GROUP` et `killpg` n'existent que sur une plateforme). Le développeur a aussi constaté que les Actions « génèrent un coût que je n'avais pas prévu » et a décidé de **tout vérifier en local pour le moment**, avec un script bash. Le projet veut pourtant des vérifications strictes.

## Décision

- `scripts/check.sh` lance tout : ruff (lint + format), mypy (`--platform linux` puis `win32`), import-linter, pytest avec couverture (seuil 80 %).
- pre-commit : ruff + mypy au commit, pytest au push.
- `scripts/audit.sh` : `pip-audit` dans un venv jetable pour n'auditer que les dépendances du projet.
- La CI est en `workflow_dispatch` (manuel) ; Dependabot reste actif (PR #28, #29).

## Alternatives écartées

- CI à chaque push : coût.
- Audit du Python global : remonterait des paquets sans rapport.

## Conséquences

- Positives : retour rapide, coût nul.
- Négatives : rien n'empêche un push qui n'a pas passé `check.sh` (les hooks locaux sont contournables) ; la CI manuelle peut être oubliée.
