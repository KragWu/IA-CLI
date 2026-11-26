"""Option `--output-format json` du mode non interactif (ADR 0018, étape 7 ; ADR 0017).

Sur la sortie standard, un seul objet JSON remplace la réponse en texte brut : c'est ce que
lit le benchmark. La sortie d'erreur ne change pas."""

import json
from pathlib import Path

import pytest

from iacli import __version__
from iacli.adapters.headless_chat import HeadlessPresenter
from iacli.cli import build_parser, parse_arguments
from tests.test_chat import _handle_chat_with_capabilities


def _json_presenter(**kwargs):
    out, err = [], []
    presenter = HeadlessPresenter(
        output_fn=out.append, error_fn=err.append, output_format="json", **kwargs
    )
    return presenter, out, err


def _report(presenter, out):
    code = presenter.finish()
    assert len(out) == 1, "un seul objet JSON sur la sortie standard"
    report = json.loads(out[0])
    assert report["exit_code"] == code
    return report


def test_the_response_is_not_printed_before_the_report():
    presenter, out, _ = _json_presenter()
    presenter.start(Path("/projet"), "qwen3:8b")
    presenter.start_progress()

    presenter.show_response("Voici la réponse")

    assert out == []
    report = _report(presenter, out)
    assert report["response"] == "Voici la réponse"
    assert report["model"] == "qwen3:8b"
    assert report["iacli"] == __version__
    assert report["exit_code"] == 0
    assert report["error"] is None
    assert report["cancelled"] is False


def test_the_report_is_a_single_ascii_line():
    presenter, out, _ = _json_presenter()
    presenter.start_progress()
    presenter.show_response("é\x1b[31m‮\nsuite")

    presenter.finish()

    assert "\n" not in out[0]
    assert out[0].isascii()
    # Données fidèles : le JSON échappe, il ne neutralise pas.
    assert json.loads(out[0])["response"] == "é\x1b[31m‮\nsuite"


def test_the_error_output_is_unchanged_in_json_mode():
    presenter, _, err = _json_presenter()

    presenter.start(Path("/projet"), "qwen3:8b")
    presenter.show_tool_call("read_file", {"path": "a.txt"})

    text = "\n".join(err)
    assert "qwen3:8b" in text
    assert 'read_file({"path": "a.txt"})' in text


def test_timings_tool_calls_and_context_are_reported():
    presenter, out, _ = _json_presenter(allow_write=True)
    presenter.start_progress()
    presenter.show_action_timing("modèle", 40.45)
    presenter.show_tool_call("read_file", {"path": "a.txt"})
    presenter.show_action_timing("read_file", 0.25)
    presenter.show_tool_result("read_file")
    presenter.show_tool_call("write_file", {"path": "b.txt", "content": "x"})
    presenter.confirm_file_write("b.txt", "+x")
    presenter.show_action_timing("write_file", 0.002)
    presenter.show_tool_result("write_file")
    presenter.show_action_timing("modèle", 34.56)
    presenter.show_response("Fait")
    presenter.show_total_duration(75.1)
    presenter.show_context_usage(1028, 8000)

    report = _report(presenter, out)

    assert report["model_seconds"] == [40.45, 34.56]
    assert report["total_seconds"] == 75.1
    assert report["context"] == {"used": 1028, "limit": 8000}
    assert report["refused_actions"] == 0
    assert report["tool_calls"] == [
        {
            "name": "read_file",
            "arguments": {"path": "a.txt"},
            "seconds": 0.25,
            "accepted": True,
        },
        {
            "name": "write_file",
            "arguments": {"path": "b.txt", "content": "x"},
            "seconds": 0.002,
            "accepted": True,
        },
    ]


def test_a_refused_action_is_counted_and_marked():
    presenter, out, _ = _json_presenter()
    presenter.start_progress()
    presenter.show_tool_call("edit_file", {"path": "a.txt"})
    presenter.confirm_file_write("a.txt", "-a\n+b")
    presenter.show_action_timing("edit_file", 0.01)
    presenter.show_tool_call("run_shell", {"command": "ls"})
    presenter.confirm_shell_command("ls", Path("/projet"))
    presenter.show_response("Refusé")

    report = _report(presenter, out)

    assert report["refused_actions"] == 2
    assert [call["accepted"] for call in report["tool_calls"]] == [False, False]


def test_unmeasured_values_are_null():
    presenter, out, _ = _json_presenter()
    presenter.start_progress()
    presenter.show_response("ok")

    report = _report(presenter, out)

    assert report["context"] is None
    assert report["total_seconds"] is None
    assert report["model_seconds"] == []
    assert report["tool_calls"] == []


def test_long_arguments_are_truncated():
    presenter, out, _ = _json_presenter()
    presenter.start_progress()
    presenter.show_tool_call("write_file", {"path": "a.txt", "content": "x" * 10_000})
    presenter.show_response("ok")

    report = _report(presenter, out)

    content = report["tool_calls"][0]["arguments"]["content"]
    assert len(content) < 300
    assert content.startswith("xxx")
    assert "tronqué" in content
    assert report["tool_calls"][0]["arguments"]["path"] == "a.txt"


def test_an_error_is_reported_with_exit_code_one():
    presenter, out, _ = _json_presenter()
    presenter.start_progress()
    presenter.show_error("Ollama injoignable")

    report = _report(presenter, out)

    assert report["exit_code"] == 1
    assert report["error"] == "Ollama injoignable"
    assert report["response"] is None


def test_an_empty_response_is_reported_as_an_error():
    presenter, out, _ = _json_presenter()
    presenter.start_progress()
    presenter.show_response("  ")

    report = _report(presenter, out)

    assert report["exit_code"] == 1
    assert "vide" in report["error"]


def test_a_cancelled_turn_is_reported():
    presenter, out, _ = _json_presenter()
    presenter.start_progress()
    presenter.show_cancelled()

    report = _report(presenter, out)

    assert report["exit_code"] == 130
    assert report["cancelled"] is True


def test_the_help_becomes_the_response_in_json_mode():
    from iacli.domain.commands import COMMANDS

    presenter, out, _ = _json_presenter()
    presenter.show_help(COMMANDS)

    report = _report(presenter, out)

    assert "/help" in report["response"]
    assert report["exit_code"] == 0


def test_the_text_mode_is_unchanged():
    out, err = [], []
    presenter = HeadlessPresenter(output_fn=out.append, error_fn=err.append)
    presenter.start_progress()
    presenter.show_response("Réponse")

    assert presenter.finish() == 0
    assert out == ["Réponse"]


# --- ligne de commande --------------------------------------------------------------


def test_the_output_format_is_text_by_default():
    assert build_parser().parse_args(["-p", "x"]).output_format == "text"


def test_the_output_format_option_is_accepted_by_iacli_and_by_chat():
    parser = build_parser()

    assert parser.parse_args(["-p", "x", "--output-format", "json"]).output_format == (
        "json"
    )
    assert (
        parser.parse_args(["chat", "-p", "x", "--output-format", "json"]).output_format
        == "json"
    )


def test_an_unknown_output_format_is_an_argument_error():
    with pytest.raises(SystemExit) as exit_info:
        parse_arguments(["-p", "x", "--output-format", "xml"])

    assert exit_info.value.code == 2


def test_the_json_output_needs_a_prompt(capsys):
    with pytest.raises(SystemExit) as exit_info:
        parse_arguments(["--output-format", "json"])

    assert exit_info.value.code == 2
    err = capsys.readouterr().err
    assert "--output-format" in err
    assert "-p" in err


def test_the_output_format_reaches_the_headless_run(tmp_path, monkeypatch):
    received = {}

    def fake_run_headless(model, workspace, instructions, model_name, prompt, **kwargs):
        received.update(kwargs)
        return 0

    monkeypatch.setattr("iacli.cli.run_headless", fake_run_headless, raising=False)

    _handle_chat_with_capabilities(
        tmp_path, monkeypatch, {"tools"}, prompt="x", output_format="json"
    )

    assert received["output_format"] == "json"


def test_run_headless_prints_one_json_object(tmp_path, capsys):
    from iacli.cli import run_headless
    from tests.fakes import FakeChatModel

    code = run_headless(
        FakeChatModel(),
        tmp_path,
        "",
        "fake-model",
        "Bonjour",
        tools_factory=lambda *args, **kwargs: [],
        context_limit=18000,
        output_format="json",
    )

    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert code == 0
    assert report["response"] == "Réponse 1"
    assert report["model"] == "fake-model"
    assert report["exit_code"] == 0
    assert report["total_seconds"] is not None
    assert "fake-model" in captured.err
