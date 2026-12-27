"""Presenter du mode non interactif (ADR 0018, étape 3) : la réponse seule sur la sortie
standard, tout le reste sur la sortie d'erreur, aucun ANSI, une politique de confirmation."""

import io
import sys
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from iacli.adapters.headless_chat import HeadlessPresenter, use_utf8_output
from iacli.domain.commands import COMMANDS
from iacli.services.chat import ChatSession
from tests.fakes import FakeChatModel


def _presenter():
    out, err = [], []
    return HeadlessPresenter(output_fn=out.append, error_fn=err.append), out, err


def test_the_response_goes_to_the_standard_output_alone():
    presenter, out, err = _presenter()

    presenter.show_response("Voici la réponse")

    assert out == ["Voici la réponse"]
    assert err == []


def test_a_response_cannot_drive_the_terminal():
    presenter, out, _ = _presenter()

    presenter.show_response("ok\x1b[31m rouge \u202e inversé")

    assert chr(27) not in out[0]
    assert r"\x1b" in out[0]
    assert chr(0x202E) not in out[0]


def test_everything_else_goes_to_the_error_output():
    presenter, out, err = _presenter()

    presenter.start(Path("/projet"), "qwen3:8b")
    presenter.start_progress()
    presenter.update_progress("Appel des outils : read_file")
    presenter.show_tool_call("read_file", {"path": "a.txt"})
    presenter.show_tool_result("read_file")
    presenter.show_action_timing("read_file", 0.5)
    presenter.show_total_duration(2.0)
    presenter.show_context_usage(14400, 18000)
    presenter.show_context_warning(14400, 18000)
    presenter.show_notice("Historique effacé")
    presenter.stop_progress()

    assert out == []
    text = "\n".join(err)
    assert "qwen3:8b" in text
    assert 'read_file({"path": "a.txt"})' in text
    assert "80 %" in text
    assert "Historique effacé" in text


def test_the_help_is_a_result_so_it_goes_to_the_standard_output():
    presenter, out, err = _presenter()

    presenter.show_help(COMMANDS)

    assert any("/help" in line for line in out)
    assert err == []


def test_an_error_goes_to_the_error_output_and_is_remembered():
    presenter, out, err = _presenter()

    presenter.show_error("Ollama est injoignable")

    assert out == []
    assert "Ollama est injoignable" in err[0]
    assert presenter.finish() == 1


def test_writes_and_shell_commands_are_refused_and_explained():
    presenter, out, err = _presenter()

    assert presenter.confirm_file_write("a.txt", "+texte") is False
    assert presenter.confirm_shell_command("rm -rf x", Path("/projet")) is False

    assert out == []
    text = "\n".join(err)
    assert "a.txt" in text
    assert "rm -rf x" in text
    assert "refus" in text.lower()


def test_a_successful_turn_exits_with_zero():
    presenter, _, _ = _presenter()

    presenter.start_progress()
    presenter.show_response("Réponse")

    assert presenter.finish() == 0


def test_a_turn_without_any_response_is_an_error_exit():
    presenter, _, err = _presenter()

    presenter.start_progress()
    presenter.show_response("   ")

    assert presenter.finish() == 1
    assert any("réponse vide" in line for line in err)


def test_a_slash_command_without_a_turn_exits_with_zero():
    presenter, _, _ = _presenter()

    presenter.show_notice("Historique effacé")

    assert presenter.finish() == 0


def test_a_cancelled_turn_exits_with_130():
    presenter, _, _ = _presenter()

    presenter.start_progress()
    presenter.show_cancelled()

    assert presenter.finish() == 130


def test_a_real_session_prints_only_the_answer_on_the_standard_output(tmp_path):
    presenter, out, _ = _presenter()
    model = FakeChatModel([AIMessage(content="La réponse finale")])
    session = ChatSession(
        model,
        tmp_path,
        "",
        "fake-model",
        presenter=presenter,
        tools_factory=lambda *args, **kwargs: [],
        context_limit=18000,
    )

    session.handle("Bonjour")

    assert out == ["La réponse finale"]
    assert presenter.finish() == 0


@pytest.mark.parametrize("slash", ["/help", "/context"])
def test_slash_commands_work_as_in_the_interactive_mode(tmp_path, slash):
    presenter, _, _ = _presenter()
    session = ChatSession(
        FakeChatModel(),
        tmp_path,
        "",
        "fake-model",
        presenter=presenter,
        tools_factory=lambda *args, **kwargs: [],
    )

    assert session.handle(slash) is True
    assert presenter.finish() == 0


def _redirected(encoding):
    """Flux redirigé (ni terminal) tel que Python Windows en ouvre un : cp1252 par défaut."""
    raw = io.BytesIO()
    return raw, io.TextIOWrapper(
        raw, encoding=encoding, write_through=True, newline=chr(10)
    )


def test_redirected_outputs_are_forced_to_utf_8(monkeypatch):
    out_raw, out = _redirected("cp1252")
    err_raw, err = _redirected("cp1252")
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)

    use_utf8_output()
    print("réponse \U0001f600 accentuée")
    print("modèle", file=sys.stderr)

    assert out_raw.getvalue().decode("utf-8") == "réponse \U0001f600 accentuée\n"
    assert err_raw.getvalue().decode("utf-8") == "modèle\n"


def test_a_terminal_output_is_left_as_it_is(monkeypatch):
    class Tty(io.TextIOWrapper):
        def isatty(self):
            return True

    stream = Tty(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", stream)

    use_utf8_output()

    assert stream.encoding == "cp1252"


def test_a_stream_that_cannot_be_reconfigured_is_ignored(monkeypatch):
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    monkeypatch.setattr(sys, "stderr", None)

    use_utf8_output()  # ne doit pas lever


def test_allow_write_accepts_writes_and_logs_the_diff_on_the_error_output():
    out, err = [], []
    presenter = HeadlessPresenter(
        output_fn=out.append, error_fn=err.append, allow_write=True
    )

    accepted = presenter.confirm_file_write("a.txt", "-ancien" + chr(10) + "+nouveau")

    assert accepted is True
    assert out == []
    text = chr(10).join(err)
    assert "a.txt" in text
    assert "+nouveau" in text
    assert "--allow-write" in text


def test_allow_write_does_not_accept_shell_commands():
    out, err = [], []
    presenter = HeadlessPresenter(
        output_fn=out.append, error_fn=err.append, allow_write=True
    )

    assert presenter.confirm_shell_command("ls", Path("/projet")) is False
    assert "refus" in chr(10).join(err).lower()


def test_allow_shell_accepts_commands_and_logs_them():
    out, err = [], []
    presenter = HeadlessPresenter(
        output_fn=out.append, error_fn=err.append, allow_shell=True
    )

    accepted = presenter.confirm_shell_command("pytest -q", Path("/projet"))

    assert accepted is True
    assert out == []
    text = chr(10).join(err)
    assert "pytest -q" in text
    assert "/projet" in text.replace(chr(92), "/")
    assert "--allow-shell" in text


def test_allow_shell_does_not_accept_writes():
    out, err = [], []
    presenter = HeadlessPresenter(
        output_fn=out.append, error_fn=err.append, allow_shell=True
    )

    assert presenter.confirm_file_write("a.txt", "+x") is False


def test_what_is_accepted_is_logged_without_driving_the_terminal():
    out, err = [], []
    presenter = HeadlessPresenter(
        output_fn=out.append, error_fn=err.append, allow_write=True, allow_shell=True
    )

    presenter.confirm_file_write("a.txt", "+" + chr(27) + "[31mrouge")
    presenter.confirm_shell_command("echo " + chr(27) + "[2J", Path("/p"))

    assert all(chr(27) not in line for line in err)


def test_a_rewind_is_refused_without_a_user_to_confirm():
    presenter = HeadlessPresenter(allow_write=True, allow_shell=True)

    assert presenter.confirm_rewind(["rétabli : a.txt"], "+avant") is False
