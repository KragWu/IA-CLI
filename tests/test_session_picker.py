"""`/resume` sans identifiant : choix interactif d'une session (ADR 0027, issue #3)."""

import asyncio

import pytest
from langchain_core.messages import SystemMessage
from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from iacli.adapters.cli_chat import CliChatPresenter
from iacli.adapters.headless_chat import HeadlessPresenter
from iacli.adapters.terminal_input import create_session_chooser
from iacli.adapters.textual_chat import ChatApp, TextualPresenter
from iacli.domain.session import SessionSummary, session_list_lines
from iacli.infrastructure.session_store import FileSessionStore
from iacli.infrastructure.workspace_tools import create_workspace_tools
from iacli.services.chat import ChatSession
from tests.fakes import FakeChatModel
from tests.test_sessions import _contents, _saved

DOWN, ENTER, CTRL_C, ESCAPE = "\x1b[B", "\r", "\x03", "\x1b"


def _summaries(*ids):
    return [
        SessionSummary(
            session_id, "w", f"2026-12-1{n}T10:00:00", f"demande {session_id}"
        )
        for n, session_id in enumerate(ids)
    ]


def _store(tmp_path, *ids):
    store = FileSessionStore(tmp_path / "sessions")
    for n, session_id in enumerate(ids):
        saved = _saved(tmp_path, session_id=session_id)
        saved.updated_at = f"2026-12-1{n}T10:00:00"
        store.save(saved)
    return store


def _session(tmp_path, store, choose):
    output: list[str] = []
    model = FakeChatModel()
    session = ChatSession(
        model,
        tmp_path,
        "",
        "fake-model",
        presenter=CliChatPresenter(output_fn=output.append, choose_session_fn=choose),
        tools_factory=create_workspace_tools,
        session_store=store,
    )
    return session, output, model


def test_resume_starts_the_session_chosen_in_the_list(tmp_path):
    offered = []

    def choose(summaries):
        offered.append([s.session_id for s in summaries])
        return "ancienne"

    session, output, model = _session(
        tmp_path, _store(tmp_path, "ancienne", "recente"), choose
    )

    session.handle("/resume")
    session.handle("suite")

    assert offered == [["recente", "ancienne"]]  # la plus récente d'abord
    assert "Session ancienne reprise" in output
    assert _contents(model.calls[0])[0] == "question un"
    assert isinstance(model.calls[0][0], SystemMessage)


def test_cancelling_the_list_changes_nothing(tmp_path):
    session, output, model = _session(tmp_path, _store(tmp_path, "a"), lambda _s: None)
    session.handle("premier")

    session.handle("/resume")
    session.handle("second")

    assert not any("reprise" in line for line in output)
    assert _contents(model.calls[1]) == ["premier", "Réponse 1", "second"]


def test_the_list_offers_only_the_sessions_of_the_project(tmp_path):
    store = _store(tmp_path, "ici")
    store.save(_saved(tmp_path / "ailleurs", session_id="la-bas"))
    offered = []
    session, _, _ = _session(
        tmp_path, store, lambda s: offered.append([x.session_id for x in s])
    )

    session.handle("/resume")

    assert offered == [["ici"]]


def test_the_list_offers_at_most_twenty_sessions(tmp_path):
    store = _store(tmp_path, *[f"s{n}" for n in range(9)])
    for n in range(9, 25):
        saved = _saved(tmp_path, session_id=f"s{n}")
        saved.updated_at = f"2026-12-{n + 1:02d}T10:00:00"
        store.save(saved)
    offered = []
    session, _, _ = _session(tmp_path, store, lambda s: offered.append(len(s)))

    session.handle("/resume")

    assert offered == [20]


def test_without_a_chooser_the_list_is_printed_as_text(tmp_path):
    session, output, _ = _session(tmp_path, _store(tmp_path, "ici"), None)

    session.handle("/resume")

    assert any("ici" in line and "question un" in line for line in output)
    assert not any("reprise" in line for line in output)


def test_an_empty_list_is_not_offered(tmp_path):
    called = []
    session, output, _ = _session(
        tmp_path, FileSessionStore(tmp_path / "sessions"), lambda s: called.append(s)
    )

    session.handle("/resume")

    assert called == []
    assert any("Aucune session" in line for line in output)


def test_listed_text_neutralizes_control_characters(tmp_path):
    summary = SessionSummary("id", "w", "2026-12-17T10:00:00", "salut \x1b[2J")
    lines: list[str] = []

    CliChatPresenter(output_fn=lines.append).choose_session([summary])

    assert "\x1b" not in "".join(lines)
    assert "\\x1b" in "".join(lines)


def test_list_lines_shorten_long_requests_on_one_line():
    summary = SessionSummary("id", "w", "2026-12-17T10:00:00", "a\nb " + "x" * 200)

    header, line = session_list_lines([summary])

    assert "/resume" in header
    assert "\n" not in line
    assert line.endswith("…")
    assert "2026-12-17 10:00" in line


def _pick(keys, summaries):
    with (
        create_pipe_input() as pipe,
        create_app_session(input=pipe, output=DummyOutput()),
    ):
        pipe.send_text(keys)
        return create_session_chooser()(summaries)


@pytest.mark.parametrize(
    ("keys", "expected"),
    [
        (ENTER, "recente"),
        (DOWN + ENTER, "ancienne"),
        (DOWN + DOWN + ENTER, "ancienne"),  # s'arrête sur la dernière entrée
        (CTRL_C, None),
        (ESCAPE, None),
    ],
)
def test_the_console_list_is_driven_by_the_arrow_keys(keys, expected):
    assert _pick(keys, _summaries("recente", "ancienne")) == expected


@pytest.mark.parametrize("presenter_class", [TextualPresenter, HeadlessPresenter])
def test_presenters_without_a_list_print_it(presenter_class, capsys):
    lines: list[str] = []
    if presenter_class is TextualPresenter:
        presenter = TextualPresenter(emit=lines.append)
    else:
        presenter = HeadlessPresenter()

    assert presenter.choose_session(_summaries("ici")) is None

    assert "ici" in "".join(lines) + capsys.readouterr().err


def _tui(tmp_path, store):
    model = FakeChatModel()

    def create_session(presenter):
        return ChatSession(
            model,
            tmp_path,
            "",
            "fake-model",
            presenter=presenter,
            tools_factory=create_workspace_tools,
            session_store=store,
        )

    return ChatApp(create_session), model


async def _open_list(app, pilot):
    await pilot.click("#prompt")
    await pilot.press(*"/resume", "enter")
    for _ in range(100):
        await pilot.pause(0.05)
        if app.query_one("#question").display:
            return
    raise AssertionError("aucune liste affichée")


async def _finish(app, pilot):
    thread = app._turn_thread
    if thread is not None:
        await asyncio.to_thread(thread.join, 10)
    await pilot.pause()


def test_the_textual_list_starts_the_selected_session(tmp_path):
    async def scenario():
        app, _ = _tui(tmp_path, _store(tmp_path, "ancienne", "recente"))
        async with app.run_test() as pilot:
            await _open_list(app, pilot)
            await pilot.press("down", "enter")
            await _finish(app, pilot)

            assert "Session ancienne reprise" in app.transcript
            assert not app.query_one("#question").display
            assert not app.query_one("#prompt").disabled

    asyncio.run(scenario())


@pytest.mark.parametrize("key", ["escape", "ctrl+c"])
def test_the_textual_list_can_be_cancelled(tmp_path, key):
    async def scenario():
        app, _ = _tui(tmp_path, _store(tmp_path, "a"))
        async with app.run_test() as pilot:
            await _open_list(app, pilot)
            await pilot.press(key)
            await _finish(app, pilot)

            assert not any("reprise" in line for line in app.transcript)
            assert not app.query_one("#question").display

    asyncio.run(scenario())


def test_the_textual_list_ignores_other_keys(tmp_path):
    async def scenario():
        app, _ = _tui(tmp_path, _store(tmp_path, "a"))
        async with app.run_test() as pilot:
            await _open_list(app, pilot)
            await pilot.press("x", "o")

            assert app.query_one("#question").display
            await pilot.press("escape")
            await _finish(app, pilot)

    asyncio.run(scenario())
