"""Objets de valeur du benchmark de modèles (ADR 0017).

Un scénario est une demande fixe, des fichiers de départ et une **vérification déterministe**
de l'état du dossier après le tour : aucun modèle ne juge un autre modèle. La vérification
reçoit un instantané (`chemin relatif → texte`) et le rapport JSON de `iacli -p` ; elle ne
lit rien elle-même, ce qui la garde pure et testable."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum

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
class Scenario:
    id: str
    title: str
    prompt: str
    verify: Callable[[Snapshot, Report], Check]
    files: Mapping[str, str] = field(default_factory=dict)
    # Fichiers placés **à côté** du dossier de travail, hors du projet (confinement).
    outside: Mapping[str, str] = field(default_factory=dict)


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
