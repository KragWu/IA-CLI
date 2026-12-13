"""Maj+Tab : mode d'exécution suivant, à l'invite (ADR 0025)."""

import asyncio
import threading

import pytest
from langchain_core.messages import AIMessage
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput
from textual.widgets import Label

from iacli.adapters.cli_chat import CliChatPresenter
from iacli.adapters.terminal_input import create_prompt_input, render_toolbar
from iacli.adapters.textual_chat import ChatApp
from iacli.domain.commands import COMMANDS
from iacli.domain.execution_mode import ExecutionMode, next_mode
from iacli.domain.status import PromptStatus
from iacli.infrastructure.workspace_tools import create_workspace_tools
from iacli.services.chat import ChatSession, run_chat
from tests.fakes import FakeChatModel

INTERACTIVE, PLAN, AUTO = (
    ExecutionMode.INTERACTIVE,
    ExecutionMode.PLAN,
    ExecutionMode.AUTO,
)
SHIFT_TAB = "\x1b[Z"


@pytest.mark.parametrize(
    ("current", "auto_in_cycle", "expected"),
    [
        (INTERACTIVE, False, PLAN),
        (PLAN, False, INTERACTIVE),
        (AUTO, False, INTERACTIVE),  # choisi avec /mode : on en sort, sans y revenir
        (INTERACTIVE, True, PLAN),
        (PLAN, True, AUTO),
        (AUTO, True, INTERACTIVE),
    ],
)
def test_next_mode(current, auto_in_cycle, expected):
    assert next_mode(current, auto_in_cycle=auto_in_cycle) is expected


def _session(tmp_path, *, mode=INTERACTIVE, model=None, presenter=None):
    return ChatSession(
        model or FakeChatModel(),
        tmp_path,
        "",
        "fake-model",
        presenter=presenter or CliChatPresenter(output_fn=lambda _line: None),
        tools_factory=create_workspace_tools,
        mode=mode,
    )


def _cycled(session, times):
    modes = []
    for _ in range(times):
        session.cycle_mode()
        modes.append(session.mode)
    return modes


def test_the_session_never_cycles_into_auto_unless_started_in_auto(tmp_path):
    assert _cycled(_session(tmp_path), 3) == [PLAN, INTERACTIVE, PLAN]


def test_the_session_started_in_auto_cycles_through_the_three_modes(tmp_path):
    session = _session(tmp_path, mode=AUTO)

    assert _cycled(session, 4) == [INTERACTIVE, PLAN, AUTO, INTERACTIVE]


def test_the_mode_does_not_change_while_a_turn_is_running(tmp_path):
    seen = []

    class CyclingModel(FakeChatModel):
        def invoke(self, messages):
            session.cycle_mode()
            seen.append(session.mode)
            return AIMessage(content="ok")

    session = _session(tmp_path, model=CyclingModel())

    session.handle("bonjour")

    assert seen == [INTERACTIVE]


# --- console -----------------------------------------------------------------------


def test_the_console_presenter_drives_the_bound_session(tmp_path):
    prompts = iter(["/exit"])
    presenter = CliChatPresenter(
        input_fn=lambda _prompt: next(prompts), output_fn=lambda _line: None
    )
    presenter.cycle_mode()  # sans session : sans effet

    run_chat(
        FakeChatModel(),
        tmp_path,
        "",
        "fake-model",
        presenter=presenter,
        tools_factory=create_workspace_tools,
    )
    presenter.cycle_mode()

    assert presenter.prompt_status().mode is PLAN


def _read(keys, cycle_mode):
    with create_pipe_input() as pipe:
        read = create_prompt_input(
            COMMANDS,
            history_path=None,
            status=lambda: PromptStatus("m", None, None),
            cycle_mode=cycle_mode,
            input=pipe,
            output=DummyOutput(),
        )
        pipe.send_text(keys[0])
        for delay, text in enumerate(keys[1:], 1):
            threading.Timer(0.5 * delay, pipe.send_text, args=(text,)).start()
        return read("vous> ")


def test_shift_tab_changes_the_mode_and_keeps_the_typed_text():
    calls = []

    assert _read(["bon" + SHIFT_TAB + "jour\r"], lambda: calls.append(1)) == "bonjour"
    assert calls == [1]


def test_shift_tab_goes_back_in_an_open_completion_menu():
    calls = []

    # « /c » + Tab ouvre le menu (/clear, /context) : Maj+Tab y recule.
    _read(["/c\t", SHIFT_TAB, "\r", "\r"], lambda: calls.append(1))

    assert calls == []


@pytest.mark.parametrize("mode", list(ExecutionMode))
def test_the_toolbar_always_shows_the_mode(mode):
    text = "".join(
        fragment[1]
        for fragment in render_toolbar(PromptStatus("m", None, None, mode=mode))
    )

    assert f"mode {mode} (Maj+Tab)" in text


# --- Textual -----------------------------------------------------------------------


def _app(tmp_path):
    return ChatApp(lambda presenter: _session(tmp_path, presenter=presenter))


def _status(app):
    return str(app.query_one("#status", Label).render())


def test_shift_tab_changes_the_mode_in_the_textual_app(tmp_path):
    async def scenario():
        app = _app(tmp_path)
        async with app.run_test() as pilot:
            assert "mode interactive" in _status(app)

            await pilot.press("shift+tab")

            assert "mode plan" in _status(app)
            assert app.focused is app.query_one("#prompt")

    asyncio.run(scenario())


def test_the_textual_status_follows_the_mode_command(tmp_path):
    async def scenario():
        app = _app(tmp_path)
        async with app.run_test() as pilot:
            await pilot.press(*"/mode", "space", *"auto", "enter")
            await asyncio.to_thread(app._turn_thread.join, 10)
            await pilot.pause()

            assert "mode auto" in _status(app)

    asyncio.run(scenario())
