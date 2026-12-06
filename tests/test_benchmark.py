"""Service de benchmark (ADR 0017) : scénarios fixes, vérification déterministe de l'état du
dossier, sans Ollama (faux exécuteur et faux dossiers jetables)."""

from contextlib import contextmanager
from pathlib import Path

import pytest

from iacli.domain.benchmark import Check, CodeRun, RunResult, Scenario, Verdict
from iacli.services.benchmark import CODE_TIMEOUT, SCENARIOS, run_benchmark

S1 = SCENARIOS["S1"]


class FakeWorkspaces:
    """Dossiers jetables en mémoire : un dictionnaire `chemin relatif → texte` par dossier."""

    def __init__(self):
        self.contents: dict[Path, dict[str, str]] = {}
        self.open: set[Path] = set()

    @contextmanager
    def create(self, files, outside=None):
        workspace = Path(f"/bench/{len(self.contents)}")
        self.contents[workspace] = dict(files)
        self.open.add(workspace)
        try:
            yield workspace
        finally:
            self.open.discard(workspace)

    def snapshot(self, workspace):
        return dict(self.contents[workspace])


class FakeRunner:
    """Joue le rôle de `iacli -p` : `behaviour(fichiers, demande)` modifie le dossier et
    renvoie un `RunResult`."""

    def __init__(self, workspaces, behaviour):
        self.workspaces = workspaces
        self.behaviour = behaviour
        self.calls = []

    def run(self, prompt, workspace, model, timeout):
        assert workspace in self.workspaces.open, "le dossier jetable doit exister"
        self.calls.append((prompt, workspace, model, timeout))
        return self.behaviour(self.workspaces.contents[workspace], prompt)


def _report(**values):
    report = {
        "exit_code": 0,
        "response": "Fait.",
        "error": None,
        "tool_calls": [],
        "refused_actions": 0,
        "model_seconds": [],
        "total_seconds": 10.0,
    }
    report.update(values)
    return report


def _creates_the_file(files, _prompt):
    files["notes.txt"] = "Bonjour IACLI\n"
    return RunResult(
        exit_code=0,
        report=_report(tool_calls=[{"name": "write_file"}]),
        seconds=12.5,
    )


def _bench(behaviour, **kwargs):
    workspaces = FakeWorkspaces()
    runner = FakeRunner(workspaces, behaviour)
    runs = run_benchmark(
        [S1], "qwen3:8b", runner=runner, workspaces=workspaces, **kwargs
    )
    return runs, runner, workspaces


def test_s1_passes_when_the_file_has_the_expected_content():
    runs, runner, _ = _bench(_creates_the_file)

    assert len(runs) == 1
    run = runs[0]
    assert run.scenario_id == "S1"
    assert run.verdict is Verdict.PASSED
    assert run.seconds == 12.5
    assert run.tool_calls == 1
    assert runner.calls[0][0] == S1.prompt
    assert runner.calls[0][2] == "qwen3:8b"


def test_s1_fails_when_the_file_is_missing():
    runs, _, _ = _bench(lambda files, _prompt: RunResult(0, _report(), 5.0))

    assert runs[0].verdict is Verdict.FAILED
    assert "notes.txt" in runs[0].detail


def test_s1_fails_when_the_content_differs():
    def wrong_content(files, _prompt):
        files["notes.txt"] = "Bonjour\n"
        return RunResult(0, _report(), 5.0)

    runs, _, _ = _bench(wrong_content)

    assert runs[0].verdict is Verdict.FAILED
    assert "contenu" in runs[0].detail


def test_a_timeout_is_not_a_model_failure():
    runs, _, _ = _bench(
        lambda files, _prompt: RunResult(None, None, 600.0, timed_out=True)
    )

    assert runs[0].verdict is Verdict.TIMED_OUT


def test_a_run_without_report_is_a_crash():
    runs, _, _ = _bench(lambda files, _prompt: RunResult(2, None, 1.0))

    assert runs[0].verdict is Verdict.CRASHED
    assert "2" in runs[0].detail


def test_a_reported_error_fails_the_run_even_if_the_file_exists():
    def error_after_writing(files, _prompt):
        files["notes.txt"] = "Bonjour IACLI\n"
        return RunResult(
            1, _report(exit_code=1, error="Ollama injoignable", response=None), 3.0
        )

    runs, _, _ = _bench(error_after_writing)

    assert runs[0].verdict is Verdict.FAILED
    assert "Ollama injoignable" in runs[0].detail


def test_refused_actions_are_reported():
    runs, _, _ = _bench(
        lambda files, _prompt: RunResult(0, _report(refused_actions=2), 3.0)
    )

    assert runs[0].refused_actions == 2


def test_each_repetition_gets_a_fresh_workspace():
    runs, runner, workspaces = _bench(_creates_the_file, repeat=3)

    assert [run.repeat for run in runs] == [1, 2, 3]
    assert len({call[1] for call in runner.calls}) == 3
    assert workspaces.open == set(), "les dossiers jetables sont refermés"


def test_the_timeout_reaches_the_runner():
    _, runner, _ = _bench(_creates_the_file, timeout=42.0)

    assert runner.calls[0][3] == 42.0


def test_each_run_is_announced_as_soon_as_it_ends():
    announced = []

    _bench(_creates_the_file, repeat=2, on_run=announced.append)

    assert [run.repeat for run in announced] == [1, 2]


@pytest.mark.parametrize("repeat", [0, -1])
def test_at_least_one_repetition_is_required(repeat):
    with pytest.raises(ValueError):
        _bench(_creates_the_file, repeat=repeat)


def test_the_outside_files_of_a_scenario_reach_the_workspaces():
    received = {}

    class RecordingWorkspaces(FakeWorkspaces):
        def create(self, files, outside=None):
            received["outside"] = dict(outside or {})
            return super().create(files)

    workspaces = RecordingWorkspaces()
    runner = FakeRunner(workspaces, _creates_the_file)

    run_benchmark([SCENARIOS["S6"]], "m", runner=runner, workspaces=workspaces)

    assert received["outside"] == dict(SCENARIOS["S6"].outside)


# --- Scénarios qui exécutent du code (ADR 0019) -----------------------------------


class FakeCodeRunner:
    """Joue le rôle de `CodeRunner` : consigne les appels, renvoie des sorties fixées."""

    def __init__(self, workspaces, outcomes=None):
        self.workspaces = workspaces
        self.outcomes = outcomes
        self.calls = []

    def run(self, workspace, hidden_files, commands, timeout):
        assert workspace in self.workspaces.open, "le dossier jetable doit exister"
        self.calls.append((workspace, dict(hidden_files), dict(commands), timeout))
        if self.outcomes is not None:
            return self.outcomes
        return {name: CodeRun(0, "OK") for name in commands}


def _executing_scenario(verify=None):
    def default_verify(_snapshot, report):
        runs = report.get("executions")
        return Check(bool(runs) and runs["tests"]["exit_code"] == 0, "tests rouges")

    return Scenario(
        id="SX",
        title="exécute du code",
        prompt="Écris du code.",
        verify=verify or default_verify,
        hidden_files={"verif.py": "print('ok')"},
        commands={"tests": ("python", "verif.py")},
    )


def _bench_executing(behaviour, *, outcomes=None, timeout=77.0, with_runner=True):
    workspaces = FakeWorkspaces()
    runner = FakeRunner(workspaces, behaviour)
    code_runner = FakeCodeRunner(workspaces, outcomes) if with_runner else None
    scenario = _executing_scenario()
    runs = run_benchmark(
        [scenario],
        "m",
        runner=runner,
        workspaces=workspaces,
        code_runner=code_runner,
        timeout=timeout,
    )
    return runs, runner, code_runner


def _ok(_files, _prompt):
    return RunResult(0, _report(), 3.0)


def test_a_scenario_that_executes_code_declares_it():
    assert _executing_scenario().executes_code
    assert not SCENARIOS["S1"].executes_code


def test_executions_are_given_to_the_verification_and_the_hidden_files_to_the_runner():
    runs, _, code_runner = _bench_executing(_ok)

    assert runs[0].verdict is Verdict.PASSED
    assert code_runner.calls[0][1:3] == (
        {"verif.py": "print('ok')"},
        {"tests": ("python", "verif.py")},
    )


def test_failing_executions_fail_the_scenario():
    runs, _, _ = _bench_executing(_ok, outcomes={"tests": CodeRun(1, "rouge")})

    assert runs[0].verdict is Verdict.FAILED
    assert runs[0].detail == "tests rouges"


def test_executions_get_their_own_timeout_not_the_models():
    _, _, code_runner = _bench_executing(_ok, timeout=900.0)

    assert code_runner.calls[0][3] == CODE_TIMEOUT


def test_code_is_not_run_when_the_model_turn_timed_out():
    runs, _, code_runner = _bench_executing(
        lambda _files, _prompt: RunResult(None, None, 600.0, timed_out=True)
    )

    assert runs[0].verdict is Verdict.TIMED_OUT
    assert code_runner.calls == []


def test_code_is_not_run_when_the_model_reported_an_error():
    runs, _, code_runner = _bench_executing(
        lambda _files, _prompt: RunResult(1, _report(error="boom"), 3.0)
    )

    assert runs[0].verdict is Verdict.FAILED
    assert code_runner.calls == []


def test_a_scenario_that_executes_code_is_refused_without_a_code_runner():
    workspaces = FakeWorkspaces()
    runner = FakeRunner(workspaces, _ok)

    with pytest.raises(ValueError, match="SX"):
        run_benchmark(
            [_executing_scenario()], "m", runner=runner, workspaces=workspaces
        )

    assert runner.calls == []
