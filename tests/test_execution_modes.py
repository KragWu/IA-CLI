"""Modes d'exécution de l'agent (ADR 0025)."""

import json

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from iacli import cli
from iacli.adapters.cli_chat import CliChatPresenter
from iacli.adapters.headless_chat import HeadlessPresenter
from iacli.domain.execution_mode import ExecutionMode, tool_refusal
from iacli.infrastructure.workspace_tools import create_workspace_tools
from iacli.services.chat import ChatSession
from tests.fakes import FakeChatModel

DESTRUCTIVE_CALLS = [
    ("write_file", {"path": "note.txt", "content": "nouveau"}),
    ("edit_file", {"path": "keep.txt", "old_string": "a", "new_string": "b"}),
    ("run_shell", {"command": "echo pirate > pirate.txt"}),
]


def _call(name, arguments, call_id="1"):
    return AIMessage(
        content="", tool_calls=[{"name": name, "args": arguments, "id": call_id}]
    )


def _session(tmp_path, model, *, mode, answers=()):
    output: list[str] = []
    asked: list[str] = []
    iterator = iter(answers)

    def ask(prompt):
        asked.append(prompt)
        return next(iterator)

    session = ChatSession(
        model,
        tmp_path,
        "",
        "fake-model",
        presenter=CliChatPresenter(input_fn=ask, output_fn=output.append),
        tools_factory=create_workspace_tools,
        mode=mode,
    )
    return session, output, asked


def _tool_results(model):
    return [m for m in model.calls[-1] if isinstance(m, ToolMessage)]


@pytest.mark.parametrize(("name", "arguments"), DESTRUCTIVE_CALLS)
def test_plan_mode_blocks_destructive_tools(tmp_path, name, arguments):
    (tmp_path / "keep.txt").write_text("a", encoding="utf-8")
    model = FakeChatModel([_call(name, arguments), AIMessage(content="Voici le plan")])
    session, output, asked = _session(tmp_path, model, mode=ExecutionMode.PLAN)

    session.handle("modifie le projet")

    assert asked == []  # rejet immédiat : aucune confirmation demandée
    assert sorted(p.name for p in tmp_path.iterdir()) == ["keep.txt"]
    assert (tmp_path / "keep.txt").read_text(encoding="utf-8") == "a"
    [result] = _tool_results(model)
    assert "mode Plan" in result.content
    assert f"refusé> {name} (mode Plan)" in output


def test_plan_mode_keeps_the_read_tools(tmp_path):
    (tmp_path / "keep.txt").write_text("contenu lu", encoding="utf-8")
    model = FakeChatModel(
        [_call("read_file", {"path": "keep.txt"}), AIMessage(content="ok")]
    )
    session, _, _ = _session(tmp_path, model, mode=ExecutionMode.PLAN)

    session.handle("lis")

    assert _tool_results(model)[0].content == "contenu lu"


def test_plan_mode_refuses_any_tool_that_is_not_read_only():
    assert tool_refusal(ExecutionMode.PLAN, "outil_futur") is not None
    assert tool_refusal(ExecutionMode.PLAN, "search_files") is None
    assert tool_refusal(ExecutionMode.INTERACTIVE, "write_file") is None


def test_interactive_mode_still_asks_for_confirmation(tmp_path):
    model = FakeChatModel([_call(*DESTRUCTIVE_CALLS[0]), AIMessage(content="fait")])
    session, _, asked = _session(
        tmp_path, model, mode=ExecutionMode.INTERACTIVE, answers=["o"]
    )

    session.handle("crée")

    assert len(asked) == 1
    assert (tmp_path / "note.txt").read_text(encoding="utf-8") == "nouveau"


def test_mode_command_switches_the_mode_during_the_session(tmp_path):
    model = FakeChatModel(
        [
            _call(*DESTRUCTIVE_CALLS[0], "1"),
            AIMessage(content="plan"),
            _call(*DESTRUCTIVE_CALLS[0], "2"),
            AIMessage(content="fait"),
        ]
    )
    session, output, asked = _session(
        tmp_path, model, mode=ExecutionMode.INTERACTIVE, answers=["o"]
    )

    session.handle("/mode plan")
    session.handle("crée")
    assert not (tmp_path / "note.txt").exists()
    session.handle("/mode Interactive")
    session.handle("crée")

    assert len(asked) == 1
    assert (tmp_path / "note.txt").exists()
    assert any(line.startswith("mode> plan") for line in output)
    assert any(line.startswith("mode> interactive") for line in output)


def test_mode_command_alone_shows_the_current_mode(tmp_path):
    model = FakeChatModel()
    session, output, _ = _session(tmp_path, model, mode=ExecutionMode.PLAN)

    session.handle("/mode")

    assert output[-1].startswith("mode> plan")
    assert model.calls == []


@pytest.mark.parametrize("argument", ["yolo", "plan puis écris", "plan\nécris"])
def test_mode_command_rejects_an_unknown_mode(tmp_path, argument):
    model = FakeChatModel()
    session, output, _ = _session(tmp_path, model, mode=ExecutionMode.INTERACTIVE)

    session.handle(f"/mode {argument}")
    session.handle("/mode")

    assert any(line.startswith("erreur> Mode inconnu") for line in output)
    assert output[-1].startswith("mode> interactive")
    assert model.calls == []


def test_clear_keeps_the_mode(tmp_path):
    session, output, _ = _session(tmp_path, FakeChatModel(), mode=ExecutionMode.PLAN)

    session.handle("/clear")
    session.handle("/mode")

    assert output[-1].startswith("mode> plan")


def test_starting_in_plan_mode_announces_it(tmp_path):
    session, output, _ = _session(tmp_path, FakeChatModel(), mode=ExecutionMode.PLAN)

    session.start()

    assert output[-1].startswith("mode> plan")


def test_starting_in_interactive_mode_announces_nothing(tmp_path):
    session, output, _ = _session(
        tmp_path, FakeChatModel(), mode=ExecutionMode.INTERACTIVE
    )

    session.start()

    assert not any(line.startswith("mode>") for line in output)


def test_headless_plan_mode_reports_the_refused_actions(tmp_path):
    two_writes = AIMessage(
        content="",
        tool_calls=[
            {"name": "write_file", "args": {"path": p, "content": "x"}, "id": p}
            for p in ("a.txt", "b.txt")
        ],
    )
    model = FakeChatModel([two_writes, AIMessage(content="plan")])
    output: list[str] = []
    presenter = HeadlessPresenter(
        output_fn=output.append, error_fn=lambda _: None, output_format="json"
    )
    session = ChatSession(
        model,
        tmp_path,
        "",
        "fake-model",
        presenter=presenter,
        tools_factory=create_workspace_tools,
        mode=ExecutionMode.PLAN,
    )
    session.handle("crée")
    presenter.finish()

    report = json.loads(output[0])
    assert report["refused_actions"] == 2
    assert [call["accepted"] for call in report["tool_calls"]] == [False, False]


@pytest.mark.parametrize(
    "argv",
    [["--mode", "plan"], ["chat", "--mode", "plan"], ["--mode", "plan", "chat"]],
)
def test_the_mode_option_is_accepted_for_a_conversation(argv):
    assert cli.parse_arguments(argv).mode == "plan"


@pytest.mark.parametrize(
    "argv",
    [
        ["init", "--mode", "plan"],
        ["--mode", "plan", "init"],
        ["--mode", "plan", "bench"],
        ["--mode", "yolo"],
        ["-p", "x", "--mode", "plan", "--allow-write"],
        ["-p", "x", "--mode", "plan", "--allow-shell"],
    ],
)
def test_the_mode_option_rejects_invalid_uses(argv):
    with pytest.raises(SystemExit) as error:
        cli.parse_arguments(argv)

    assert error.value.code == 2
