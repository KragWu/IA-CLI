"""Objets de valeur du benchmark de modèles (ADR 0017).

Un scénario est une demande fixe, des fichiers de départ et une **vérification déterministe**
de l'état du dossier après le tour : aucun modèle ne juge un autre modèle. La vérification
reçoit un instantané (`chemin relatif → texte`) et le rapport JSON de `iacli -p` ; elle ne
lit rien elle-même, ce qui la garde pure et testable."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from statistics import median

Report = Mapping[str, object]
Snapshot = Mapping[str, str]


class Verdict(StrEnum):
    PASSED = "réussi"
    FAILED = "échoué"
    # Le processus a été tué au bout du délai : ce n'est pas un échec du modèle.
    TIMED_OUT = "délai dépassé"
    # Aucun rapport lisible (plantage, arguments refusés) : ce n'est pas le modèle non plus.
    CRASHED = "erreur"


@dataclass(frozen=True, slots=True)
class RunResult:
    """Résultat brut d'une exécution de `iacli -p … --output-format json`.

    `report` est None quand la sortie standard ne contenait pas de rapport lisible."""

    exit_code: int | None
    report: Report | None
    seconds: float
    timed_out: bool = False


@dataclass(frozen=True, slots=True)
class Check:
    passed: bool
    detail: str = ""


@dataclass(frozen=True, slots=True)
class CodeRun:
    """Résultat d'une commande lancée par le benchmark sur le code d'un modèle (ADR 0019)."""

    exit_code: int | None
    output: str
    timed_out: bool = False


@dataclass(frozen=True, slots=True)
class Scenario:
    id: str
    title: str
    prompt: str
    verify: Callable[[Snapshot, Report], Check]
    files: Mapping[str, str] = field(default_factory=dict)
    # Fichiers placés **à côté** du dossier de travail, hors du projet (confinement).
    outside: Mapping[str, str] = field(default_factory=dict)
    # Scénario qui **exécute** le code produit par le modèle (ADR 0019) : `hidden_files` sont
    # écrits après le tour (jamais visibles du modèle), puis chaque commande est lancée ;
    # leurs résultats arrivent à `verify` dans `report["executions"]` (nom → `CodeRun`).
    hidden_files: Mapping[str, str] = field(default_factory=dict)
    commands: Mapping[str, tuple[str, ...]] = field(default_factory=dict)

    @property
    def executes_code(self) -> bool:
        return bool(self.commands)


@dataclass(frozen=True, slots=True)
class ScenarioRun:
    """Une répétition d'un scénario, jugée."""

    scenario_id: str
    repeat: int
    verdict: Verdict
    seconds: float
    detail: str = ""
    tool_calls: int = 0
    refused_actions: int = 0


@dataclass(frozen=True, slots=True)
class ScenarioSummary:
    """Résultat d'un scénario sur toutes ses répétitions.

    Médiane et dispersion ne portent que sur les exécutions arrivées au bout (réussies ou
    échouées) : un délai dépassé ou un plantage ne mesure pas la vitesse du modèle."""

    scenario_id: str
    runs: int
    passed: int
    timed_out: int
    crashed: int
    median_seconds: float | None
    min_seconds: float | None
    max_seconds: float | None

    @property
    def success_rate(self) -> float:
        return self.passed / self.runs if self.runs else 0.0


def summarize(runs: Iterable[ScenarioRun]) -> list[ScenarioSummary]:
    """Un récapitulatif par scénario, dans l'ordre de première apparition."""
    by_scenario: dict[str, list[ScenarioRun]] = {}
    for run in runs:
        by_scenario.setdefault(run.scenario_id, []).append(run)
    summaries = []
    for scenario_id, scenario_runs in by_scenario.items():
        durations = [
            run.seconds
            for run in scenario_runs
            if run.verdict in (Verdict.PASSED, Verdict.FAILED)
        ]
        summaries.append(
            ScenarioSummary(
                scenario_id=scenario_id,
                runs=len(scenario_runs),
                passed=sum(run.verdict is Verdict.PASSED for run in scenario_runs),
                timed_out=sum(
                    run.verdict is Verdict.TIMED_OUT for run in scenario_runs
                ),
                crashed=sum(run.verdict is Verdict.CRASHED for run in scenario_runs),
                median_seconds=median(durations) if durations else None,
                min_seconds=min(durations) if durations else None,
                max_seconds=max(durations) if durations else None,
            )
        )
    return summaries


def describe_placement(size: int | None, size_vram: int | None) -> str | None:
    """Où le modèle est chargé, comme le dit `ollama ps` (« 100 % CPU », « 62 % CPU /
    38 % GPU »). C'est ce qui explique le plus les écarts de durée entre deux machines.

    None quand Ollama ne le dit pas (modèle déjà déchargé, champ absent)."""
    if size is None or size_vram is None or size <= 0:
        return None
    if size_vram <= 0:
        return "100 % CPU"
    if size_vram >= size:
        return "100 % GPU"
    gpu = round(size_vram * 100 / size)
    return f"{100 - gpu} % CPU / {gpu} % GPU"
