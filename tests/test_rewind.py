"""`/rewind` : retour à un tour donné de la conversation."""

import shutil

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from iacli.adapters.cli_chat import CliChatPresenter
from iacli.domain.commands import COMMANDS
from iacli.domain.execution_mode import ExecutionMode
from iacli.domain.rewind import CheckpointError, parse_rewind
from iacli.infrastructure.git_checkpoints import GitCheckpoints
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


# --- Fichiers -------------------------------------------------------------------


def _write(path, content):
    call = {"name": "write_file", "args": {"path": path, "content": content}, "id": "1"}
    return [AIMessage(content="", tool_calls=[call]), AIMessage(content="Fait.")]


@pytest.fixture
def project(tmp_path):
    folder = tmp_path / "projet"
    folder.mkdir()
    return folder


def _files_session(tmp_path, project, responses, answers=("o",) * 20, **options):
    if shutil.which("git") is None:
        pytest.skip("git absent")
    replies = iter(answers)
    output = []
    checkpoints = GitCheckpoints(project, tmp_path / "checkpoints")
    model = FakeChatModel(responses)
    session = ChatSession(
        model,
        project,
        "",
        "fake-model",
        presenter=CliChatPresenter(
            input_fn=lambda _prompt: next(replies), output_fn=output.append
        ),
        tools_factory=create_workspace_tools,
        workspace_checkpoints=checkpoints,
        **options,
    )
    return session, model, output


def _four_turns():
    """Fichier modifié aux tours 2, 3 et 4."""
    return [
        AIMessage(content="Bonjour."),
        *_write("a.txt", "tour 2"),
        *_write("a.txt", "tour 3"),
        *_write("b.txt", "tour 4"),
        AIMessage(content="Suite."),
    ]


def _play(session):
    for request in ("un", "deux", "trois", "quatre"):
        session.handle(request)


def test_rewind_full_restores_messages_and_files(tmp_path, project):
    session, model, _ = _files_session(tmp_path, project, _four_turns())
    _play(session)

    session.handle("/rewind --mode full 2")
    session.handle("cinq")

    assert (project / "a.txt").read_text() == "tour 2"
    assert not (project / "b.txt").exists()
    assert _requests(model) == ["un", "deux", "cinq"]


def test_rewind_files_keeps_the_messages(tmp_path, project):
    session, model, _ = _files_session(tmp_path, project, _four_turns())
    _play(session)

    session.handle("/rewind --mode files 1")
    session.handle("cinq")

    assert not (project / "a.txt").exists()
    assert len(_requests(model)) == 5


def test_a_refused_restoration_changes_nothing(tmp_path, project):
    session, model, _ = _files_session(
        tmp_path, project, _four_turns(), answers=("o", "o", "o", "n")
    )
    _play(session)

    session.handle("/rewind --mode full 2")
    session.handle("cinq")

    assert (project / "a.txt").read_text() == "tour 3"
    assert len(_requests(model)) == 5


def test_a_file_edited_by_the_user_is_left_alone(tmp_path, project):
    session, _, output = _files_session(tmp_path, project, _four_turns())
    _play(session)
    (project / "a.txt").write_text("à la main", encoding="utf-8")

    session.handle("/rewind --mode full 2")

    assert (project / "a.txt").read_text(encoding="utf-8") == "à la main"
    assert not (project / "b.txt").exists()
    assert any("conflit" in line and "a.txt" in line for line in output)


def test_files_can_still_be_restored_after_a_rewind_of_the_messages(tmp_path, project):
    session, _, _ = _files_session(tmp_path, project, _four_turns())
    _play(session)

    session.handle("/rewind 2")
    session.handle("/rewind --mode files 2")

    assert (project / "a.txt").read_text() == "tour 2"


def test_auto_mode_still_asks_before_restoring(tmp_path, project):
    session, _, _ = _files_session(
        tmp_path,
        project,
        _write("a.txt", "x"),
        answers=("n",),
        mode=ExecutionMode.AUTO,
    )
    session.handle("un")

    session.handle("/rewind --mode full 0")

    assert (project / "a.txt").exists()


def test_the_turns_of_a_resumed_session_have_no_checkpoint(tmp_path, project):
    store = FileSessionStore(tmp_path / "sessions")
    session, _, output = _files_session(
        tmp_path, project, _write("a.txt", "x"), session_store=store
    )
    session.handle("un")
    (summary,) = store.summaries()
    session.handle("/clear")
    session.handle(f"/resume {summary.session_id}")

    session.handle("/rewind --mode files 0")

    assert (project / "a.txt").exists()
    assert any("--mode chat" in line for line in output)


def test_without_checkpoints_only_the_messages_can_be_rewound(tmp_path):
    session, _, output = _session(tmp_path)
    session.handle("un")

    session.handle("/rewind --mode full 0")

    assert any("indisponible" in line for line in output)


def test_a_failed_checkpoint_is_reported_and_blocks_the_restoration(tmp_path, project):
    session, _, output = _files_session(tmp_path, project, _write("a.txt", "x"))

    def fail():
        raise CheckpointError("disque plein")

    session._journal._checkpoints.capture = fail
    session.handle("un")
    session.handle("/rewind --mode files 0")

    assert (project / "a.txt").exists()
    assert any("disque plein" in line for line in output)
    assert any("--mode chat" in line for line in output)
