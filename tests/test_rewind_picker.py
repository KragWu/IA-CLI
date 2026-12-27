"""`/rewind` sans numéro : choix interactif du tour puis, si des fichiers ont changé, du mode."""

import asyncio

from langchain_core.messages import AIMessage, HumanMessage
from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from iacli.adapters.cli_chat import CliChatPresenter
from iacli.adapters.terminal_input import create_option_chooser
from iacli.adapters.textual_chat import ChatApp
from iacli.domain.rewind import RewindMode, parse_rewind
from iacli.infrastructure.workspace_tools import create_workspace_tools
from iacli.services.chat import ChatSession
from tests.fakes import FakeChatModel
from tests.test_rewind import _files_session, _four_turns, _play, _requests

DOWN, ENTER, ESCAPE = "\x1b[B", "\r", "\x1b"


class Chooser:
    """Choisit les valeurs données, dans l'ordre, et retient ce qui était proposé."""

    def __init__(self, *values):
        self._values = iter(values)
        self.offered = []

    def __call__(self, title, options):
        self.offered.append([value for value, _ in options])
        return next(self._values)


def _chat_session(tmp_path, chooser):
    output = []
    model = FakeChatModel()
    session = ChatSession(
        model,
        tmp_path,
        "",
        "fake-model",
        presenter=CliChatPresenter(output_fn=output.append, choose_option_fn=chooser),
        tools_factory=create_workspace_tools,
    )
    for request in ("un", "deux", "trois"):
        session.handle(request)
    return session, model, output


def test_a_mode_can_be_given_without_a_turn():
    request = parse_rewind("--mode full")

    assert (request.turn, request.mode) == (None, RewindMode.FULL)


def test_the_chosen_request_and_the_following_ones_are_removed(tmp_path):
    chooser = Chooser("2")
    session, model, _ = _chat_session(tmp_path, chooser)

    session.handle("/rewind")
    session.handle("suite")

    assert chooser.offered == [["3", "2", "1"]]  # pas de choix du mode sans fichiers
    assert _requests(model) == ["un", "suite"]


def test_cancelling_the_list_changes_nothing(tmp_path):
    session, model, _ = _chat_session(tmp_path, Chooser(None))

    session.handle("/rewind")
    session.handle("suite")

    assert _requests(model) == ["un", "deux", "trois", "suite"]


def test_the_list_offers_at_most_twenty_turns(tmp_path):
    chooser = Chooser(None)
    session, _, _ = _chat_session(tmp_path, chooser)
    for n in range(20):
        session.handle(f"demande {n}")

    session.handle("/rewind")

    assert chooser.offered[0][0] == "23" and len(chooser.offered[0]) == 20


def _picking_session(tmp_path, *values):
    project = tmp_path / "projet"
    project.mkdir()
    session, model, _ = _files_session(tmp_path, project, _four_turns())
    chooser = Chooser(*values)
    session._presenter._choose_option = chooser
    _play(session)
    return session, model, project, chooser


def test_the_mode_is_asked_when_files_changed(tmp_path):
    session, model, project, chooser = _picking_session(tmp_path, "3", "full")

    session.handle("/rewind")
    session.handle("cinq")

    assert chooser.offered[1] == ["chat", "full", "files"]
    assert (project / "a.txt").read_text() == "tour 2"
    assert _requests(model) == ["un", "deux", "cinq"]


def test_cancelling_the_mode_changes_nothing(tmp_path):
    session, model, project, _ = _picking_session(tmp_path, "3", None)

    session.handle("/rewind")
    session.handle("cinq")

    assert (project / "a.txt").read_text() == "tour 3"
    assert len(_requests(model)) == 5


def test_a_given_mode_is_not_asked_again(tmp_path):
    session, _, project, chooser = _picking_session(tmp_path, "3")

    session.handle("/rewind --mode files")

    assert len(chooser.offered) == 1
    assert (project / "a.txt").read_text() == "tour 2"


def test_the_console_option_list_is_driven_by_the_arrow_keys():
    options = [("a", "première"), ("b", "seconde")]
    for keys, expected in ((DOWN + ENTER, "b"), (ESCAPE, None)):
        with (
            create_pipe_input() as pipe,
            create_app_session(input=pipe, output=DummyOutput()),
        ):
            pipe.send_text(keys)
            assert create_option_chooser()("Quoi ?", options) == expected


def test_the_textual_list_rewinds_to_the_selected_turn(tmp_path):
    model = FakeChatModel([AIMessage(content=f"r{n}") for n in range(4)])

    def create_session(presenter):
        return ChatSession(
            model,
            tmp_path,
            "",
            "fake-model",
            presenter=presenter,
            tools_factory=create_workspace_tools,
        )

    app = ChatApp(create_session)

    async def send(pilot, text):
        await pilot.press(*text, "enter")
        await pilot.pause(0.05)

    async def finish(pilot):
        thread = app._turn_thread
        if thread is not None:
            await asyncio.to_thread(thread.join, 10)
        await pilot.pause()

    async def scenario():
        async with app.run_test() as pilot:
            await pilot.click("#prompt")
            for request in ("un", "deux"):
                await send(pilot, request)
                await finish(pilot)
            await send(pilot, "/rewind")
            for _ in range(100):
                await pilot.pause(0.05)
                if app.query_one("#question").display:
                    break
            await pilot.press("enter")  # la plus récente : « deux »
            await finish(pilot)
            await send(pilot, "trois")
            await finish(pilot)

    asyncio.run(scenario())

    assert [m.content for m in model.calls[-1] if isinstance(m, HumanMessage)] == [
        "un",
        "trois",
    ]
