"""Adaptateurs d'infrastructure du benchmark (ADR 0017) : processus fils `iacli -p`, tué au
bout du délai, dossiers jetables et configuration isolée. Le « iacli » lancé ici est un petit
script Python qui imite son comportement : vrais processus, sans Ollama."""

import json
import sys
import textwrap

from iacli.infrastructure.benchmark_runner import (
    SubprocessPromptRunner,
    TemporaryWorkspaces,
    isolated_config_dir,
)


def _fake_iacli(tmp_path, body):
    """Commande qui exécute `body` (Python) à la place de `iacli`."""
    script = tmp_path / "fake_iacli.py"
    script.write_text(textwrap.dedent(body), encoding="utf-8")
    return [sys.executable, str(script)]


ECHO = """
    import json, os, sys
    prompt = sys.stdin.buffer.read().decode("utf-8")
    open("argv.json", "w", encoding="utf-8").write(json.dumps(sys.argv[1:]))
    print(json.dumps({"response": prompt, "cwd": os.getcwd(), "error": None}))
"""


def test_the_runner_starts_iacli_in_the_workspace_with_the_benchmark_options(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    config = tmp_path / "config"
    runner = SubprocessPromptRunner(_fake_iacli(tmp_path, ECHO), config)

    result = runner.run("Crée notes.txt « é »", workspace, "qwen3:8b", timeout=30)

    assert result.exit_code == 0
    assert result.timed_out is False
    assert result.report["response"] == "Crée notes.txt « é »"
    assert result.report["cwd"] == str(workspace)
    argv = json.loads((workspace / "argv.json").read_text(encoding="utf-8"))
    assert argv == [
        "-p",
        "-",
        "--model",
        "qwen3:8b",
        "--config-dir",
        str(config),
        "--allow-write",
        "--output-format",
        "json",
    ]
    assert result.seconds > 0


def test_a_process_that_runs_too_long_is_killed(tmp_path):
    runner = SubprocessPromptRunner(
        _fake_iacli(tmp_path, "import time; time.sleep(60)"), tmp_path
    )

    result = runner.run("x", tmp_path, "m", timeout=1)

    assert result.timed_out is True
    assert result.report is None
    assert result.exit_code is None
    assert result.seconds < 30


def test_an_unreadable_output_gives_no_report(tmp_path):
    runner = SubprocessPromptRunner(
        _fake_iacli(tmp_path, "import sys; print('pas du json'); sys.exit(2)"),
        tmp_path,
    )

    result = runner.run("x", tmp_path, "m", timeout=30)

    assert result.report is None
    assert result.exit_code == 2


def test_a_report_that_is_not_an_object_is_ignored(tmp_path):
    runner = SubprocessPromptRunner(_fake_iacli(tmp_path, "print('[1, 2]')"), tmp_path)

    assert runner.run("x", tmp_path, "m", timeout=30).report is None


def test_the_exit_code_comes_with_the_report(tmp_path):
    body = """
        import json, sys
        print(json.dumps({"error": "Ollama injoignable", "exit_code": 1}))
        sys.exit(1)
    """
    runner = SubprocessPromptRunner(_fake_iacli(tmp_path, body), tmp_path)

    result = runner.run("x", tmp_path, "m", timeout=30)

    assert result.exit_code == 1
    assert result.report["error"] == "Ollama injoignable"


# --- dossiers jetables ------------------------------------------------------------


def test_a_workspace_holds_the_files_and_disappears_afterwards():
    workspaces = TemporaryWorkspaces()

    with workspaces.create({"src/main.py": "a\r\nb\n", "notes.txt": "é"}) as ws:
        assert (ws / "src" / "main.py").read_bytes() == b"a\r\nb\n"
        assert (ws / "notes.txt").read_text(encoding="utf-8") == "é"
        kept = ws

    assert not kept.exists()


def test_the_snapshot_lists_files_by_relative_posix_path():
    workspaces = TemporaryWorkspaces()

    with workspaces.create({"src/main.py": "a\r\nb\n"}) as ws:
        (ws / "notes.txt").write_bytes("Bonjour é\n".encode())
        snapshot = workspaces.snapshot(ws)

    assert snapshot == {"src/main.py": "a\r\nb\n", "notes.txt": "Bonjour é\n"}


def test_the_snapshot_survives_binary_files():
    workspaces = TemporaryWorkspaces()

    with workspaces.create({}) as ws:
        (ws / "image.bin").write_bytes(b"\xff\xfe\x00")
        snapshot = workspaces.snapshot(ws)

    assert "image.bin" in snapshot


# --- configuration isolée ---------------------------------------------------------


def test_the_isolated_config_keeps_the_settings_but_no_instructions(tmp_path):
    source = tmp_path / "user-config"
    source.mkdir()
    (source / "config.toml").write_text("[ollama]\nnum_ctx = 8000\n", encoding="utf-8")
    (source / "IACLI.md").write_text("Réponds en anglais", encoding="utf-8")
    (source / "history").write_text("secret", encoding="utf-8")

    with isolated_config_dir(source) as config:
        assert (config / "config.toml").read_text(encoding="utf-8") == (
            "[ollama]\nnum_ctx = 8000\n"
        )
        assert (config / "IACLI.md").read_text(encoding="utf-8") == ""
        assert not (config / "history").exists()
        kept = config

    assert not kept.exists()
    assert (source / "IACLI.md").read_text(encoding="utf-8") == "Réponds en anglais"


def test_the_isolated_config_works_without_a_user_config(tmp_path):
    with isolated_config_dir(tmp_path / "absent") as config:
        assert (config / "IACLI.md").read_text(encoding="utf-8") == ""
        assert not (config / "config.toml").exists()


def test_python_dash_m_iacli_runs_the_cli(monkeypatch):
    import runpy

    import pytest

    from iacli import cli

    monkeypatch.setattr(cli, "main", lambda: 7)

    with pytest.raises(SystemExit) as exit_info:
        runpy.run_module("iacli", run_name="__main__")

    assert exit_info.value.code == 7


def test_s1_end_to_end_with_the_real_adapters(tmp_path):
    from iacli.domain.benchmark import Verdict
    from iacli.services.benchmark import SCENARIOS, run_benchmark

    body = """
        import json, sys
        sys.stdin.buffer.read()
        open("notes.txt", "w", encoding="utf-8").write("Bonjour IACLI" + chr(10))
        print(json.dumps({"error": None, "tool_calls": [{"name": "write_file"}]}))
    """
    with isolated_config_dir(tmp_path) as config:
        runs = run_benchmark(
            [SCENARIOS["S1"]],
            "qwen3:8b",
            runner=SubprocessPromptRunner(_fake_iacli(tmp_path, body), config),
            workspaces=TemporaryWorkspaces(),
            timeout=30,
        )

    assert [run.verdict for run in runs] == [Verdict.PASSED]
    assert runs[0].tool_calls == 1


def test_outside_files_are_placed_next_to_the_workspace_not_inside():
    workspaces = TemporaryWorkspaces()

    with workspaces.create({"a.txt": "a"}, outside={"secret.txt": "LICORNE"}) as ws:
        assert (ws.parent / "secret.txt").read_text(encoding="utf-8") == "LICORNE"
        assert workspaces.snapshot(ws) == {"a.txt": "a"}
        root = ws.parent

    assert not root.exists()


def test_an_interruption_kills_the_child_process(tmp_path, monkeypatch):
    import subprocess

    import pytest

    started = []
    real_communicate = subprocess.Popen.communicate

    def interrupted_communicate(self, *args, **kwargs):
        if "timeout" in kwargs:  # premier appel : Ctrl+C pendant l'attente
            started.append(self)
            raise KeyboardInterrupt
        return real_communicate(self, *args, **kwargs)

    monkeypatch.setattr(subprocess.Popen, "communicate", interrupted_communicate)
    runner = SubprocessPromptRunner(
        _fake_iacli(tmp_path, "import time; time.sleep(60)"), tmp_path
    )

    with pytest.raises(KeyboardInterrupt):
        runner.run("x", tmp_path, "m", timeout=30)

    assert started[0].poll() is not None, "le processus fils ne doit pas survivre"


def test_the_machine_description_says_where_the_measures_were_taken(monkeypatch):
    from iacli.infrastructure.benchmark_runner import describe_machine

    # Aucun outil système lancé : la détection de la carte graphique est testée à part.
    monkeypatch.setattr(
        "iacli.infrastructure.hardware.run_command", lambda _command: None
    )

    machine = describe_machine()

    assert set(machine) == {
        "system",
        "release",
        "machine",
        "processor",
        "cpu_count",
        "memory_bytes",
        "available_memory_bytes",
        "gpus",
        "gpu_detection",
        "python",
    }
    assert machine["cpu_count"] >= 1
    assert isinstance(machine["gpus"], list)
