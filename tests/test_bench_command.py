"""Commande `iacli bench` (ADR 0017) : options, validation et câblage, avec un faux
exécuteur à la place du processus fils (aucun Ollama)."""

import json
from argparse import Namespace

import pytest

from iacli.cli import build_parser, handle_bench, parse_arguments
from iacli.domain.benchmark import CodeRun, RunResult
from iacli.domain.config import ConfigurationState, OllamaSettings
from iacli.domain.models import ModelInfo
from iacli.services.benchmark import SCENARIOS


def test_bench_has_sensible_defaults():
    args = build_parser().parse_args(["bench"])

    assert args.models is None
    assert args.scenarios is None
    assert args.quick is False
    assert args.repeat == 1
    assert args.timeout == 600.0
    assert args.output is None


def test_bench_accepts_several_models_and_a_scenario_list():
    args = parse_arguments(
        [
            "bench",
            "--model",
            "qwen3:8b",
            "--model",
            "mistral",
            "--scenarios",
            "S1,S6",
            "--repeat",
            "3",
            "--timeout",
            "120",
            "--output",
            "rapport.json",
        ]
    )

    assert args.models == ["qwen3:8b", "mistral"]
    assert args.scenarios == ["S1", "S6"]
    assert args.repeat == 3
    assert args.timeout == 120.0
    assert str(args.output) == "rapport.json"


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["bench", "--scenarios", "S1,S99"], "S99"),
        (["bench", "--quick", "--scenarios", "S1"], "--quick"),
        (["bench", "--repeat", "0"], "--repeat"),
        (["bench", "--timeout", "0"], "--timeout"),
        (["-p", "x", "bench"], "-p"),
        (["--tui", "bench"], "--tui"),
        (["--model", "m", "bench"], "--model"),
    ],
)
def test_invalid_bench_arguments_are_refused(argv, message, capsys):
    with pytest.raises(SystemExit) as exit_info:
        parse_arguments(argv)

    assert exit_info.value.code == 2
    assert message in capsys.readouterr().err


def _wire(
    tmp_path,
    monkeypatch,
    *,
    installed=("qwen3:8b",),
    warnings=(),
    events=None,
    interrupt_after=None,
):
    settings = OllamaSettings(
        "http://ollama.test:11434",
        "https://registry.ollama.ai",
        "qwen3:8b",
        num_ctx=8000,
    )
    (tmp_path / "config.toml").write_text("", encoding="utf-8")

    class FakeConfigGateway:
        def ensure_configuration(self, directory):
            return ConfigurationState(tmp_path, settings, warnings=tuple(warnings))

    class FakeGateway:
        def model_sizes(self):
            return {"qwen3:8b": 5 * 1024**3}

        def unload_model(self, model):
            events.append(("unload", model))
            loaded.discard(model)

        def installed_models(self):
            return set(installed)

        def version(self):
            return "0.40.19"

        def running_models(self):
            return [{"name": name, "size": 6, "size_vram": 0} for name in loaded]

        def model_info(self, model):
            return ModelInfo(parameter_size="8.2B", quantization="Q4_K_M")

    calls = []
    loaded = set()
    if events is None:
        events = []

    class FakeRunner:
        def __init__(self, command, config_dir):
            self.config_dir = config_dir

        def run(self, prompt, workspace, model, timeout):
            calls.append((model, timeout, self.config_dir))
            loaded.add(model)
            events.append(("run", model))
            if interrupt_after is not None and len(calls) > interrupt_after:
                raise KeyboardInterrupt
            (workspace / "notes.txt").write_text("Bonjour IACLI", encoding="utf-8")
            return RunResult(0, {"error": None, "tool_calls": [{}]}, 12.0)

    monkeypatch.setattr("iacli.cli.FileConfigurationGateway", FakeConfigGateway)
    monkeypatch.setattr(
        "iacli.cli.OllamaClientFactory.create", lambda _self, _settings: FakeGateway()
    )
    monkeypatch.setattr(
        "iacli.infrastructure.benchmark_runner.SubprocessPromptRunner", FakeRunner
    )
    monkeypatch.setattr(
        "iacli.infrastructure.benchmark_runner.describe_machine",
        lambda: {
            "system": "Windows",
            "cpu_count": 8,
            "gpus": [],
            "gpu_detection": None,
            "available_memory_bytes": 2 * 1024**3,
        },
    )
    return calls


def _args(tmp_path, **values):
    defaults = {
        "config_dir": tmp_path,
        "models": None,
        "scenarios": ["S1"],
        "quick": False,
        "repeat": 1,
        "timeout": 600.0,
        "output": None,
        "run_tests": False,
    }
    defaults.update(values)
    return Namespace(**defaults)


def test_bench_runs_the_default_model_and_prints_a_summary(
    tmp_path, monkeypatch, capsys
):
    calls = _wire(tmp_path, monkeypatch)

    code = handle_bench(_args(tmp_path))

    out = capsys.readouterr().out
    assert code == 0
    assert [call[0] for call in calls] == ["qwen3:8b"]
    assert "1 exécutions" in out
    assert "réussi" in out
    assert "Récapitulatif pour qwen3:8b" in out
    assert "1/1" in out


def test_bench_uses_an_isolated_config_dir(tmp_path, monkeypatch):
    calls = _wire(tmp_path, monkeypatch)

    handle_bench(_args(tmp_path))

    config_dir = calls[0][2]
    assert config_dir != tmp_path
    assert not config_dir.exists(), "la configuration jetable est supprimée à la fin"


def test_quick_plays_s1_and_s6(tmp_path, monkeypatch, capsys):
    calls = _wire(tmp_path, monkeypatch)

    handle_bench(_args(tmp_path, scenarios=None, quick=True))

    assert len(calls) == 2
    assert "S1, S6" in capsys.readouterr().out


def test_all_scenarios_are_played_by_default(tmp_path, monkeypatch):
    calls = _wire(tmp_path, monkeypatch)

    handle_bench(_args(tmp_path, scenarios=None, models=["qwen3:8b"], timeout=5.0))

    assert len(calls) == len(
        [scenario for scenario in SCENARIOS.values() if not scenario.executes_code]
    )
    assert {call[1] for call in calls} == {5.0}


def test_bench_writes_the_json_report(tmp_path, monkeypatch):
    _wire(tmp_path, monkeypatch, installed=("qwen3:8b", "mistral"))
    output = tmp_path / "rapport.json"

    handle_bench(_args(tmp_path, models=["qwen3:8b", "mistral"], output=output))

    report = json.loads(output.read_text(encoding="utf-8"))
    assert [model["model"] for model in report["models"]] == ["qwen3:8b", "mistral"]
    assert report["settings"] == {"num_ctx": 8000, "temperature": 0}
    assert "system" in report["machine"]
    assert report["ollama"] == "0.40.19"
    assert report["models"][0]["details"]["placement"] == "100 % CPU"
    assert report["models"][0]["details"]["quantization"] == "Q4_K_M"
    assert report["models"][0]["scenarios"][0]["passed"] == 1


def test_bench_shows_the_machine_and_where_each_model_ran(
    tmp_path, monkeypatch, capsys
):
    _wire(tmp_path, monkeypatch)

    handle_bench(_args(tmp_path))

    out = capsys.readouterr().out
    assert "carte graphique : non détectée" in out
    assert "Ollama 0.40.19" in out
    assert "100 % CPU" in out


def test_each_model_is_unloaded_before_the_next_one(tmp_path, monkeypatch):
    events = []
    _wire(tmp_path, monkeypatch, installed=("qwen3:8b", "mistral"), events=events)

    handle_bench(_args(tmp_path, models=["qwen3:8b", "mistral"]))

    assert events == [
        ("run", "qwen3:8b"),
        ("unload", "qwen3:8b"),
        ("run", "mistral"),
        ("unload", "mistral"),
    ]


def test_an_interrupted_bench_keeps_the_finished_runs(tmp_path, monkeypatch):
    events = []
    _wire(tmp_path, monkeypatch, events=events, interrupt_after=1)
    output = tmp_path / "rapport.json"

    with pytest.raises(KeyboardInterrupt):
        handle_bench(_args(tmp_path, repeat=3, output=output))

    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["complete"] is False
    assert report["models"][0]["scenarios"][0]["runs_count"] == 1
    assert events[-1] == ("unload", "qwen3:8b"), "le modèle ne reste pas en mémoire"


def test_an_interruption_keeps_the_details_of_the_finished_models(
    tmp_path, monkeypatch
):
    # Mesure du 2026-12-05 : coupée au modèle suivant, le rapport avait perdu la taille et
    # l'emplacement du modèle qui venait de finir.
    _wire(tmp_path, monkeypatch, installed=("qwen3:8b", "mistral"), interrupt_after=1)
    output = tmp_path / "rapport.json"

    with pytest.raises(KeyboardInterrupt):
        handle_bench(_args(tmp_path, models=["qwen3:8b", "mistral"], output=output))

    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["models"][0]["details"]["placement"] == "100 % CPU"


def test_a_finished_report_is_marked_complete(tmp_path, monkeypatch):
    _wire(tmp_path, monkeypatch)
    output = tmp_path / "rapport.json"

    handle_bench(_args(tmp_path, output=output))

    assert json.loads(output.read_text(encoding="utf-8"))["complete"] is True


def test_an_unwritable_report_fails_before_hours_of_runs(tmp_path, monkeypatch):
    calls = _wire(tmp_path, monkeypatch)

    with pytest.raises(OSError):
        handle_bench(_args(tmp_path, output=tmp_path / "absent" / "rapport.json"))

    assert calls == []


def test_bench_warns_when_free_memory_looks_too_small(tmp_path, monkeypatch, capsys):
    _wire(tmp_path, monkeypatch)

    handle_bench(_args(tmp_path))

    assert "Attention" in capsys.readouterr().out


def test_a_missing_model_stops_before_any_run(tmp_path, monkeypatch):
    calls = _wire(tmp_path, monkeypatch)

    with pytest.raises(RuntimeError, match="mistral"):
        handle_bench(_args(tmp_path, models=["qwen3:8b", "mistral"]))

    assert calls == []


def test_an_unreadable_configuration_stops_the_bench(tmp_path, monkeypatch):
    _wire(tmp_path, monkeypatch, warnings=["num_ctx invalide"])

    with pytest.raises(ValueError, match="num_ctx invalide"):
        handle_bench(_args(tmp_path))


def test_bench_writes_utf8_when_its_output_is_redirected(monkeypatch):
    from iacli import cli

    calls = []
    monkeypatch.setattr(
        "iacli.adapters.headless_chat.use_utf8_output", lambda: calls.append(1)
    )
    monkeypatch.setattr(cli, "handle_bench", lambda args: 0)
    monkeypatch.setattr("sys.argv", ["iacli", "bench"])

    assert cli.main() == 0
    assert calls == [1]


# --- --run-tests : scénarios qui exécutent du code de modèle (ADR 0019) ---------------


def test_run_tests_is_off_by_default_and_can_be_enabled():
    assert build_parser().parse_args(["bench"]).run_tests is False
    assert parse_arguments(["bench", "--run-tests"]).run_tests is True


def test_a_scenario_that_executes_code_needs_run_tests(capsys):
    with pytest.raises(SystemExit) as exit_info:
        parse_arguments(["bench", "--scenarios", "S1,S13"])

    assert exit_info.value.code == 2
    err = capsys.readouterr().err
    assert "--run-tests" in err
    assert "S13" in err


def test_a_scenario_that_executes_code_is_accepted_with_run_tests():
    args = parse_arguments(["bench", "--scenarios", "S13", "--run-tests"])

    assert args.scenarios == ["S13"]


def test_default_scenarios_leave_out_those_that_execute_code(tmp_path, monkeypatch):
    calls = _wire(tmp_path, monkeypatch)

    handle_bench(_args(tmp_path, scenarios=None))

    playing = [s for s in SCENARIOS.values() if not s.executes_code]
    assert len(calls) == len(playing) < len(SCENARIOS)


def test_run_tests_plays_every_scenario_with_a_code_runner(tmp_path, monkeypatch):
    calls = _wire(tmp_path, monkeypatch)
    started = []

    class FakeCodeRunner:
        def run(self, workspace, hidden_files, commands, timeout):
            started.append((sorted(hidden_files), sorted(commands)))
            return {name: CodeRun(1, "rouge") for name in commands}

    monkeypatch.setattr(
        "iacli.infrastructure.benchmark_runner.SubprocessCodeRunner", FakeCodeRunner
    )

    handle_bench(_args(tmp_path, scenarios=None, run_tests=True))

    assert len(calls) == len(SCENARIOS)
    assert started and started[0][1] == ["tests_du_modele", "verification"]
