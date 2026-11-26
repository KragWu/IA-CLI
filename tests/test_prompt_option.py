"""Option `-p/--prompt` : un seul tour sans interface (ADR 0018, étape 2)."""

import io

import pytest

from iacli.cli import build_parser, parse_arguments
from tests.test_chat import _handle_chat_with_capabilities


class _Tty(io.StringIO):
    def isatty(self):
        return True


def test_the_prompt_option_is_accepted_by_iacli_and_by_chat():
    parser = build_parser()

    assert (
        parser.parse_args(["-p", "Explique ce fichier"]).prompt == "Explique ce fichier"
    )
    assert parser.parse_args(["--prompt", "salut"]).prompt == "salut"
    assert parser.parse_args(["chat", "-p", "salut"]).prompt == "salut"


def test_there_is_no_prompt_by_default():
    assert build_parser().parse_args([]).prompt is None
    assert build_parser().parse_args(["chat"]).prompt is None


def test_the_prompt_option_is_refused_with_init(capsys):
    with pytest.raises(SystemExit) as exit_info:
        parse_arguments(["-p", "salut", "init"])

    assert exit_info.value.code == 2
    assert "-p" in capsys.readouterr().err


def test_the_prompt_option_is_refused_with_the_textual_interface(capsys):
    with pytest.raises(SystemExit) as exit_info:
        parse_arguments(["--tui", "-p", "salut"])

    assert exit_info.value.code == 2
    assert "--tui" in capsys.readouterr().err


@pytest.mark.parametrize("empty", ["", "   ", "\n"])
def test_an_empty_prompt_is_an_argument_error(empty, capsys):
    with pytest.raises(SystemExit) as exit_info:
        parse_arguments(["-p", empty])

    assert exit_info.value.code == 2
    assert "vide" in capsys.readouterr().err


def test_a_dash_reads_the_prompt_from_the_standard_input(monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO("Résume ce dépôt\n"))

    assert parse_arguments(["-p", "-"]).prompt == "Résume ce dépôt"


def test_a_dash_on_a_terminal_is_refused_instead_of_waiting(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", _Tty(""))

    with pytest.raises(SystemExit) as exit_info:
        parse_arguments(["-p", "-"])

    assert exit_info.value.code == 2
    assert "redirigée" in capsys.readouterr().err


def test_a_dash_with_an_empty_input_is_an_argument_error(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("  \n"))

    with pytest.raises(SystemExit) as exit_info:
        parse_arguments(["-p", "-"])

    assert exit_info.value.code == 2
    assert "vide" in capsys.readouterr().err


def test_the_standard_input_is_left_alone_without_a_dash(monkeypatch):
    monkeypatch.setattr("sys.stdin", None)  # toute lecture lèverait une erreur

    assert parse_arguments(["-p", "texte"]).prompt == "texte"


def test_chat_with_a_prompt_runs_one_headless_turn_instead_of_the_console_loop(
    tmp_path, monkeypatch
):
    received = {}

    def fake_run_headless(model, workspace, instructions, model_name, prompt, **kwargs):
        received.update(model_name=model_name, prompt=prompt, **kwargs)
        return 3

    def forbidden_run_chat(*args, **kwargs):
        raise AssertionError("la boucle console ne doit pas démarrer")

    monkeypatch.setattr("iacli.cli.run_headless", fake_run_headless, raising=False)

    result = _handle_chat_with_capabilities(
        tmp_path, monkeypatch, {"tools"}, prompt="Explique ce fichier"
    )

    assert result == 3
    assert received["prompt"] == "Explique ce fichier"
    assert received["model_name"] == "coder:latest"
    assert received["context_limit"] == 18000


def test_run_headless_prints_only_the_answer_on_the_standard_output(tmp_path, capsys):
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
    )

    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == "Réponse 1" + chr(10)
    assert "fake-model" in captured.err


def test_main_returns_the_exit_code_of_the_handler(monkeypatch):
    from iacli import cli

    monkeypatch.setattr(cli, "handle_chat", lambda args: 7)
    monkeypatch.setattr("sys.argv", ["iacli", "-p", "salut"])

    assert cli.main() == 7


def test_main_returns_zero_when_the_handler_returns_nothing(monkeypatch):
    from iacli import cli

    monkeypatch.setattr(cli, "handle_chat", lambda args: None)
    monkeypatch.setattr("sys.argv", ["iacli", "chat"])

    assert cli.main() == 0


def test_the_allow_options_are_accepted_by_iacli_and_by_chat():
    parser = build_parser()

    root = parser.parse_args(["-p", "x", "--allow-write", "--allow-shell"])
    chat = parser.parse_args(["chat", "-p", "x", "--allow-write", "--allow-shell"])

    assert (root.allow_write, root.allow_shell) == (True, True)
    assert (chat.allow_write, chat.allow_shell) == (True, True)


def test_nothing_is_allowed_by_default():
    args = build_parser().parse_args(["-p", "x"])

    assert (args.allow_write, args.allow_shell) == (False, False)


@pytest.mark.parametrize("option", ["--allow-write", "--allow-shell"])
def test_the_allow_options_need_a_prompt(option, capsys):
    with pytest.raises(SystemExit) as exit_info:
        parse_arguments([option])

    assert exit_info.value.code == 2
    err = capsys.readouterr().err
    assert option in err
    assert "-p" in err


def test_the_allow_options_reach_the_headless_run(tmp_path, monkeypatch):
    received = {}

    def fake_run_headless(model, workspace, instructions, model_name, prompt, **kwargs):
        received.update(kwargs)
        return 0

    monkeypatch.setattr("iacli.cli.run_headless", fake_run_headless, raising=False)

    _handle_chat_with_capabilities(
        tmp_path,
        monkeypatch,
        {"tools"},
        prompt="x",
        allow_write=True,
        allow_shell=False,
    )

    assert received["allow_write"] is True
    assert received["allow_shell"] is False


def test_run_headless_gives_the_policy_to_its_presenter(tmp_path):
    from langchain_core.messages import AIMessage

    from iacli.cli import run_headless
    from tests.fakes import FakeChatModel

    written = []

    def tools_factory(
        workspace, confirm_file_write, confirm_shell_command, on_action_timing=None
    ):
        written.append(confirm_file_write("a.txt", "+x"))
        written.append(confirm_shell_command("ls", workspace))
        return []

    run_headless(
        FakeChatModel([AIMessage(content="ok")]),
        tmp_path,
        "",
        "fake-model",
        "x",
        tools_factory=tools_factory,
        context_limit=None,
        allow_write=True,
        allow_shell=False,
    )

    assert written == [True, False]


def test_the_model_is_told_why_an_action_is_refused_in_the_headless_mode(
    tmp_path, monkeypatch
):
    received = {}

    def fake_run_headless(model, workspace, instructions, model_name, prompt, **kwargs):
        received.update(kwargs)
        return 0

    monkeypatch.setattr("iacli.cli.run_headless", fake_run_headless, raising=False)
    _handle_chat_with_capabilities(tmp_path, monkeypatch, {"tools"}, prompt="x")
    tools = {
        item.name: item
        for item in received["tools_factory"](
            tmp_path, lambda _path, _diff: False, lambda _command, _cwd: False
        )
    }

    write_result = tools["write_file"].invoke({"path": "a.txt", "content": "x"})
    shell_result = tools["run_shell"].invoke({"command": "echo x"})

    assert "--allow-write" in write_result
    assert "mode non interactif" in write_result
    assert "--allow-shell" in shell_result
    assert "mode non interactif" in shell_result
    assert "par l'utilisateur" not in write_result


def test_the_interactive_refusal_message_is_unchanged(tmp_path, monkeypatch):
    chat_kwargs = {}
    _handle_chat_with_capabilities(
        tmp_path, monkeypatch, {"tools"}, chat_kwargs=chat_kwargs
    )
    tools = {
        item.name: item
        for item in chat_kwargs["tools_factory"](
            tmp_path, lambda _path, _diff: False, lambda _command, _cwd: False
        )
    }

    assert "par l'utilisateur" in tools["run_shell"].invoke({"command": "echo x"})


class _BinaryStdin(io.TextIOWrapper):
    """Entrée redirigée dont l'encodage texte n'est pas UTF-8 (cp1252 sous Windows)."""

    def __init__(self, data: bytes):
        super().__init__(io.BytesIO(data), encoding="cp1252")

    def isatty(self):
        return False


def test_a_redirected_prompt_is_read_as_utf8_whatever_the_locale(monkeypatch):
    monkeypatch.setattr("sys.stdin", _BinaryStdin("Crée « é »".encode()))

    assert parse_arguments(["-p", "-"]).prompt == "Crée « é »"
