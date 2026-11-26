"""Affichage de `iacli bench` (ADR 0017) : annonce avec estimation, une ligne par exécution
dès qu'elle est jugée, puis un tableau récapitulatif par modèle."""

from collections.abc import Callable, Sequence

from iacli.domain.benchmark import ScenarioRun, ScenarioSummary
from iacli.domain.status import format_duration
from iacli.domain.text import neutralize_control_characters as safe

# Ordre de grandeur mesuré sur processeur seul (qwen3:8b, 2026-11-26) : 2 min 16 à 3 min 54
# par exécution. Une carte graphique divise ces durées ; l'estimation reste une fourchette.
CPU_MINUTES_PER_RUN = (2, 4)


def _duration(seconds: float | None) -> str:
    return "-" if seconds is None else format_duration(seconds)


class BenchPresenter:
    def __init__(self, output_fn: Callable[[str], None] = print) -> None:
        self._output = output_fn

    def announce(
        self,
        models: Sequence[str],
        scenario_ids: Sequence[str],
        *,
        repeat: int,
        timeout: float,
    ) -> None:
        runs = len(models) * len(scenario_ids) * repeat
        low, high = (runs * minutes for minutes in CPU_MINUTES_PER_RUN)
        self._output(
            f"Benchmark : {runs} exécutions ({len(models)} modèle(s), "
            f"{len(scenario_ids)} scénario(s), {repeat} répétition(s))."
        )
        self._output(f"Modèles : {', '.join(safe(model) for model in models)}")
        self._output(f"Scénarios : {', '.join(scenario_ids)}")
        self._output(
            f"Durée estimée sur processeur seul : {low} à {high} min "
            f"(bien moins avec une carte graphique) ; délai maximal par exécution : "
            f"{timeout:.0f} s."
        )

    def show_run(self, model: str, run: ScenarioRun) -> None:
        detail = f" : {safe(run.detail)}" if run.detail else ""
        self._output(
            f"[{safe(model)}] {run.scenario_id} n° {run.repeat} — {run.verdict.value} "
            f"en {format_duration(run.seconds)}, {run.tool_calls} appel(s) d'outil"
            f"{detail}"
        )

    def show_summary(self, model: str, summaries: Sequence[ScenarioSummary]) -> None:
        self._output("")
        self._output(f"Récapitulatif pour {safe(model)}")
        self._output(
            f"  {'scénario':<9} {'réussite':>12} {'médiane':>12} {'min à max':>25}"
        )
        for summary in summaries:
            rate = f"{summary.passed}/{summary.runs} ({summary.success_rate:.0%})"
            rate = rate.replace("%", " %")
            spread = (
                f"{_duration(summary.min_seconds)} à {_duration(summary.max_seconds)}"
            )
            notes = []
            if summary.timed_out:
                notes.append(f"{summary.timed_out} délai(s) dépassé(s)")
            if summary.crashed:
                notes.append(f"{summary.crashed} erreur(s)")
            suffix = f"  ({', '.join(notes)})" if notes else ""
            self._output(
                f"  {summary.scenario_id:<9} {rate:>12} "
                f"{_duration(summary.median_seconds):>12} {spread:>25}{suffix}"
            )

    def report_saved(self, path: object) -> None:
        self._output("")
        self._output(f"Rapport JSON écrit dans {safe(str(path))}")
