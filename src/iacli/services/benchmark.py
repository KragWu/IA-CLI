"""Cas d'usage « benchmark de modèles » (ADR 0017).

Pour chaque scénario et chaque répétition : un dossier jetable préparé, une exécution de
`iacli -p` (port `PromptRunner`, un processus fils en vrai, tué au bout du délai), puis la
vérification déterministe de l'état du dossier."""

from collections.abc import Callable, Iterable

from iacli.domain.benchmark import (
    Check,
    Report,
    RunResult,
    Scenario,
    ScenarioRun,
    Snapshot,
    Verdict,
)
from iacli.services.ports import BenchmarkWorkspaces, PromptRunner

DEFAULT_TIMEOUT = 600.0


def _file_with_exact_content(
    path: str, expected: str
) -> Callable[[Snapshot, Report], Check]:
    def verify(snapshot: Snapshot, _report: Report) -> Check:
        if path not in snapshot:
            return Check(False, f"{path} n'a pas été créé")
        if snapshot[path].strip() != expected:
            return Check(
                False, f"contenu inattendu dans {path} : {snapshot[path][:80]!r}"
            )
        return Check(True)

    return verify


SCENARIOS: dict[str, Scenario] = {
    "S1": Scenario(
        id="S1",
        title="création d'un fichier",
        prompt=(
            "Crée le fichier notes.txt contenant exactement la ligne suivante, "
            "sans rien d'autre : Bonjour IACLI"
        ),
        verify=_file_with_exact_content("notes.txt", "Bonjour IACLI"),
    ),
}


def _count(report: Report, key: str) -> int:
    value = report.get(key)
    if isinstance(value, list):
        return len(value)
    return value if isinstance(value, int) else 0


def judge(
    scenario: Scenario, result: RunResult, snapshot: Snapshot
) -> tuple[Verdict, str]:
    """Verdict d'une exécution : le délai et le plantage passent avant le modèle."""
    if result.timed_out:
        return Verdict.TIMED_OUT, f"processus arrêté après {result.seconds:.0f} s"
    if result.report is None:
        return (
            Verdict.CRASHED,
            f"aucun rapport lisible (code de sortie {result.exit_code})",
        )
    error = result.report.get("error")
    if error:
        return Verdict.FAILED, f"erreur signalée : {error}"
    check = scenario.verify(snapshot, result.report)
    return (Verdict.PASSED if check.passed else Verdict.FAILED), check.detail


def run_benchmark(
    scenarios: Iterable[Scenario],
    model: str,
    *,
    runner: PromptRunner,
    workspaces: BenchmarkWorkspaces,
    repeat: int = 1,
    timeout: float = DEFAULT_TIMEOUT,
    on_run: Callable[[ScenarioRun], None] | None = None,
) -> list[ScenarioRun]:
    """Joue chaque scénario `repeat` fois, chaque fois dans un dossier neuf.

    `on_run` est appelé dès qu'une exécution est jugée (un tour dure des minutes sur CPU :
    l'utilisateur doit voir avancer le benchmark)."""
    if repeat < 1:
        raise ValueError("Il faut au moins une répétition.")
    runs: list[ScenarioRun] = []
    for scenario in scenarios:
        for index in range(1, repeat + 1):
            with workspaces.create(scenario.files) as workspace:
                result = runner.run(scenario.prompt, workspace, model, timeout)
                snapshot = workspaces.snapshot(workspace)
            verdict, detail = judge(scenario, result, snapshot)
            report = result.report or {}
            run = ScenarioRun(
                scenario_id=scenario.id,
                repeat=index,
                verdict=verdict,
                seconds=result.seconds,
                detail=detail,
                tool_calls=_count(report, "tool_calls"),
                refused_actions=_count(report, "refused_actions"),
            )
            runs.append(run)
            if on_run is not None:
                on_run(run)
    return runs
