"""Option `--model` : modèle de ce lancement, sans modifier `config.toml` (ADR 0018, étape 1)."""

import pytest

from iacli.cli import build_parser, parse_arguments
from tests.test_chat import _handle_chat_with_capabilities


def test_the_model_option_is_accepted_by_iacli_and_by_chat():
    parser = build_parser()

    assert parser.parse_args(["--model", "autre:7b"]).model == "autre:7b"
    assert parser.parse_args(["chat", "--model", "autre:7b"]).model == "autre:7b"


def test_the_model_defaults_to_none_so_the_configured_one_is_used():
    assert build_parser().parse_args([]).model is None
    assert build_parser().parse_args(["chat"]).model is None


def test_the_model_option_is_refused_with_init(capsys):
    with pytest.raises(SystemExit) as exit_info:
        parse_arguments(["--model", "autre:7b", "init"])

    assert exit_info.value.code == 2
    assert "--model" in capsys.readouterr().err


def test_chat_uses_the_requested_model_instead_of_the_configured_one(
    tmp_path, monkeypatch
):
    arguments = {}

    chat_calls = _handle_chat_with_capabilities(
        tmp_path,
        monkeypatch,
        {"tools"},
        model_arguments=arguments,
        requested_model="autre:7b",
        installed=("coder:latest", "autre:7b"),
    )

    assert arguments["model"] == "autre:7b"
    assert chat_calls[0][3] == "autre:7b"


def test_chat_refuses_a_requested_model_that_is_not_installed(tmp_path, monkeypatch):
    with pytest.raises(RuntimeError, match=r"autre:7b.*n'est pas installé"):
        _handle_chat_with_capabilities(
            tmp_path,
            monkeypatch,
            {"tools"},
            requested_model="autre:7b",
            installed=("coder:latest",),
        )
