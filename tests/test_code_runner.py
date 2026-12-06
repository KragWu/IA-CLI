"""Exécuteur de code du benchmark (ADR 0019) : vrais processus Python dans un dossier
jetable ; le code lancé ici est écrit par les tests, jamais par un modèle."""

import sys

from iacli.infrastructure.benchmark_runner import SubprocessCodeRunner


def _run(tmp_path, hidden, commands, timeout=20.0):
    return SubprocessCodeRunner().run(tmp_path, hidden, commands, timeout)


def test_hidden_files_are_written_then_commands_run_in_the_workspace(tmp_path):
    (tmp_path / "outil.py").write_text("VALEUR = 42\n", encoding="utf-8")
    hidden = {"verif.py": "from outil import VALEUR\nprint(VALEUR)\n"}

    runs = _run(tmp_path, hidden, {"verif": ("python", "verif.py")})

    assert runs["verif"].exit_code == 0
    assert runs["verif"].output.strip() == "42"
    assert not runs["verif"].timed_out
    assert (tmp_path / "verif.py").is_file()


def test_python_is_the_interpreter_running_iacli(tmp_path):
    runs = _run(
        tmp_path,
        {"v.py": "import sys\nprint(sys.executable)\n"},
        {"v": ("python", "v.py")},
    )

    assert runs["v"].output.strip() == sys.executable


def test_a_failing_command_reports_its_code_and_its_error_output(tmp_path):
    hidden = {"v.py": "raise SystemExit('perdu')\n"}

    runs = _run(tmp_path, hidden, {"v": ("python", "v.py")})

    assert runs["v"].exit_code == 1
    assert "perdu" in runs["v"].output


def test_a_command_that_never_ends_is_killed_at_the_timeout(tmp_path):
    hidden = {"v.py": "while True:\n    pass\n"}

    runs = _run(tmp_path, hidden, {"v": ("python", "v.py")}, timeout=1.0)

    assert runs["v"].timed_out
    assert runs["v"].exit_code is None


def test_an_unknown_command_is_a_failure_not_an_exception(tmp_path):
    runs = _run(tmp_path, {}, {"v": ("commande-qui-n-existe-pas-7351",)})

    assert runs["v"].exit_code is None
    assert runs["v"].output


def test_output_is_truncated(tmp_path):
    hidden = {"v.py": "print('x' * 100000)\n"}

    runs = _run(tmp_path, hidden, {"v": ("python", "v.py")})

    assert len(runs["v"].output) <= 5000


def test_each_command_is_independent(tmp_path):
    hidden = {"ok.py": "print('ok')\n", "ko.py": "raise SystemExit(3)\n"}

    runs = _run(
        tmp_path,
        hidden,
        {"ok": ("python", "ok.py"), "ko": ("python", "ko.py")},
    )

    assert runs["ok"].exit_code == 0
    assert runs["ko"].exit_code == 3


def test_bytecode_is_not_left_in_the_workspace(tmp_path):
    (tmp_path / "outil.py").write_text("X = 1\n", encoding="utf-8")

    _run(tmp_path, {"v.py": "import outil\n"}, {"v": ("python", "v.py")})

    assert not list(tmp_path.rglob("__pycache__"))
