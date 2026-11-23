# 0012. Vérifier la portabilité Linux via WSL plutôt que par la CI

- **Statut** : accepté
- **Date** : 2026-11-23 (décision antérieure, formalisée ici)
- **Sources** : `CLAUDE.md` (« Vérification sous Linux (WSL) »), `scripts/check.sh`, [0011](0011-qualite-locale-et-ci-manuelle.md)

## Contexte

Le développement a lieu sous Windows, mais `run_shell` (`killpg`), les chemins et les fins de ligne ont un comportement propre à chaque plateforme. La CI étant manuelle (ADR 0011), il faut un autre moyen de vérifier Linux.

Le premier run de CI a révélé l'écart Windows/Linux sur mypy ; la parade (`--platform linux` puis `win32`, plus des `# type: ignore[attr-defined]` ciblés) a été trouvée à partir des journaux collés par le développeur. Il a ensuite demandé que la procédure WSL détaillée soit écrite dans `CLAUDE.md`.

## Décision

Lancer la suite dans une distro WSL à partir d'un `git archive HEAD` (état commité uniquement), avec un venv jetable. Un heredoc entre quotes évite que `$PATH` soit développé côté Windows. mypy est exécuté pour les deux plateformes, et les `# type: ignore[attr-defined]` de `workspace_tools.py` couvrent les API propres à chaque plateforme.

## Alternatives écartées

- Conteneur Docker/Podman complet : plus lourd qu'une distro WSL déjà présente. **À confirmer.**
- CI Linux à chaque push : coût (ADR 0011).

## Conséquences

- Positives : détecte les écarts de plateforme sans CI.
- Négatives : procédure manuelle, spécifique à une machine (`podman-machine-default`) ; un test reste ignoré sous Linux ou Windows selon la page de code.
