"""Récapitulatif du benchmark (ADR 0017) : taux de réussite, médiane et dispersion par
scénario, et rapport JSON. Logique pure."""

import json

from iacli.adapters.bench_presenter import BenchPresenter
from iacli.domain.benchmark import ScenarioRun, Verdict, summarize
from iacli.services.benchmark import SCENARIOS, build_report


def _run(scenario_id, verdict, seconds, repeat=1, detail=""):
    return ScenarioRun(scenario_id, repeat, verdict, seconds, detail, tool_calls=1)


def test_the_summary_keeps_the_order_of_the_scenarios():
    runs = [
        _run("S2", Verdict.PASSED, 10),
        _run("S1", Verdict.PASSED, 20),
        _run("S2", Verdict.FAILED, 30, repeat=2),
    ]

    assert [summary.scenario_id for summary in summarize(runs)] == ["S2", "S1"]


def test_the_summary_counts_the_verdicts_and_gives_the_median_and_the_range():
    runs = [
        _run("S1", Verdict.PASSED, 100, 1),
        _run("S1", Verdict.FAILED, 300, 2),
        _run("S1", Verdict.PASSED, 200, 3),
        _run("S1", Verdict.TIMED_OUT, 600, 4),
        _run("S1", Verdict.CRASHED, 1, 5),
    ]

    (summary,) = summarize(runs)

    assert summary.runs == 5
    assert summary.passed == 2
    assert summary.timed_out == 1
    assert summary.crashed == 1
    assert summary.success_rate == 0.4
    # Médiane et dispersion sur les exécutions arrivées au bout (ni délai ni plantage).
    assert summary.median_seconds == 200
    assert (summary.min_seconds, summary.max_seconds) == (100, 300)


def test_the_durations_are_unknown_when_no_run_completed():
    (summary,) = summarize([_run("S1", Verdict.TIMED_OUT, 600)])

    assert summary.median_seconds is None
    assert summary.min_seconds is None
    assert summary.success_rate == 0.0


def test_the_report_is_json_serializable_and_complete():
    results = {
        "qwen3:8b": [_run("S1", Verdict.PASSED, 179.1)],
        "mistral": [_run("S1", Verdict.FAILED, 50.0, detail="notes.txt absent")],
    }

    report = build_report(
        results,
        repeat=1,
        timeout=600.0,
        settings={"num_ctx": 8000, "temperature": 0},
        machine={"system": "Windows", "cpu_count": 8},
        version="0.1.0",
        date="2026-11-26T10:00:00",
    )

    decoded = json.loads(json.dumps(report))
    assert decoded["iacli"] == "0.1.0"
    assert decoded["machine"] == {"system": "Windows", "cpu_count": 8}
    assert decoded["settings"]["num_ctx"] == 8000
    assert [model["model"] for model in decoded["models"]] == ["qwen3:8b", "mistral"]
    scenario = decoded["models"][1]["scenarios"][0]
    assert scenario["id"] == "S1"
    assert scenario["title"] == SCENARIOS["S1"].title
    assert scenario["success_rate"] == 0.0
    assert scenario["runs"][0]["verdict"] == "échoué"
    assert scenario["runs"][0]["detail"] == "notes.txt absent"


# --- affichage ---------------------------------------------------------------------


def _presenter():
    lines = []
    return BenchPresenter(output_fn=lines.append), lines


def test_the_announcement_gives_the_number_of_runs_and_an_estimate():
    presenter, lines = _presenter()

    presenter.announce(["qwen3:8b", "mistral"], ["S1", "S6"], repeat=2, timeout=600)

    text = "\n".join(lines)
    assert "8 exécutions" in text
    assert "qwen3:8b" in text
    assert "S1, S6" in text
    assert "16 à 32 min" in text  # 2 à 4 min par exécution sur processeur seul
    assert "600 s" in text


def test_each_run_is_shown_on_one_line():
    presenter, lines = _presenter()

    presenter.show_run(
        "qwen3:8b", _run("S2", Verdict.FAILED, 234.4, detail="fins de ligne")
    )

    assert len(lines) == 1
    assert "qwen3:8b" in lines[0]
    assert "S2" in lines[0]
    assert "échoué" in lines[0]
    assert "3 min 54" in lines[0]
    assert "fins de ligne" in lines[0]


def test_the_summary_table_shows_rate_and_median():
    presenter, lines = _presenter()
    summaries = summarize(
        [_run("S1", Verdict.PASSED, 179), _run("S1", Verdict.FAILED, 181, 2)]
    )

    presenter.show_summary("qwen3:8b", summaries)

    text = "\n".join(lines)
    assert "qwen3:8b" in text
    assert "1/2" in text
    assert "50 %" in text
    assert "3 min" in text


def test_a_detail_from_the_model_cannot_drive_the_terminal():
    presenter, lines = _presenter()

    presenter.show_run("m", _run("S1", Verdict.FAILED, 1, detail="\x1b[31mrouge"))

    assert chr(27) not in lines[0]
