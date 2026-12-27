"""`/rewind` : retour à un tour donné de la conversation."""

import pytest
from langchain_core.messages import HumanMessage

from iacli.adapters.cli_chat import CliChatPresenter
from iacli.domain.commands import COMMANDS
from iacli.domain.rewind import parse_rewind
from iacli.infrastructure.session_store import FileSessionStore
from iacli.infrastructure.workspace_tools import create_workspace_tools
from iacli.services.chat import ChatSession
from tests.fakes import FakeChatModel


def _session(tmp_path, **options):
    output = []
    model = FakeChatModel()
    session = ChatSession(
        model,
        tmp_path,
        "",
        "fake-model",
        presenter=CliChatPresenter(output_fn=output.append),
        tools_factory=create_workspace_tools,
        **options,
    )
    return session, model, output


def _requests(model):
    return [m.content for m in model.calls[-1] if isinstance(m, HumanMessage)]


@pytest.mark.parametrize(("argument", "turn"), [("", None), ("0", 0), (" 12 ", 12)])
def test_the_turn_to_keep_is_read_from_the_argument(argument, turn):
    assert parse_rewind(argument).turn == turn


@pytest.mark.parametrize("argument", ["-1", "deux", "1 2", "--mode", "--mode nope 1"])
def test_an_invalid_argument_gives_the_usage(argument):
    with pytest.raises(ValueError, match="/rewind"):
        parse_rewind(argument)


def test_rewind_is_a_command_with_arguments():
    command = next(c for c in COMMANDS if c.name == "/rewind")

    assert command.accepts_arguments


def test_rewind_messages_only(tmp_path):
    session, model, _ = _session(tmp_path)
    for request in ("un", "deux", "trois", "quatre"):
        session.handle(request)

    session.handle("/rewind 2")
    session.handle("cinq")

    assert _requests(model) == ["un", "deux", "cinq"]


def test_rewind_without_argument_lists_the_turns(tmp_path):
    session, _, output = _session(tmp_path)
    session.handle("premier\ntour")
    session.handle("second")
    output.clear()

    session.handle("/rewind")

    assert any("1  premier tour" in line for line in output)
    assert any("2  second" in line for line in output)


def test_rewind_beyond_the_last_turn_changes_nothing(tmp_path):
    session, model, output = _session(tmp_path)
    session.handle("un")

    session.handle("/rewind 3")
    session.handle("deux")

    assert any("1 tour" in line for line in output)
    assert _requests(model) == ["un", "deux"]


def test_the_saved_session_is_truncated_too(tmp_path):
    store = FileSessionStore(tmp_path / "sessions")
    session, _, _ = _session(tmp_path, session_store=store)
    session.handle("un")
    session.handle("deux")

    session.handle("/rewind 1")

    (summary,) = store.summaries()
    saved = store.load(summary.session_id)
    assert [m.content for m in saved.messages if isinstance(m, HumanMessage)] == ["un"]


def test_rewinding_everything_removes_the_saved_session(tmp_path):
    store = FileSessionStore(tmp_path / "sessions")
    session, _, _ = _session(tmp_path, session_store=store)
    session.handle("un")

    session.handle("/rewind 0")

    assert store.summaries() == []
