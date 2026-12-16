"""Mise en page de l'interface Textual : rien ne doit sortir de l'écran en largeur."""

import asyncio

from iacli.adapters.textual_chat import ChatApp
from iacli.infrastructure.workspace_tools import create_workspace_tools
from iacli.services.chat import ChatSession
from tests.fakes import FakeChatModel

NARROW = (40, 20)


def _app(tmp_path):
    def create_session(presenter):
        return ChatSession(
            FakeChatModel(),
            tmp_path,
            "",
            "fake-model",
            presenter=presenter,
            tools_factory=create_workspace_tools,
        )

    return ChatApp(create_session)


def test_a_long_log_line_wraps_instead_of_scrolling_sideways(tmp_path):
    async def scenario():
        app = _app(tmp_path)
        async with app.run_test(size=NARROW) as pilot:
            app._write("outil> " + "x" * 200)
            await pilot.pause()

            assert app.query_one("#log").max_scroll_x == 0

    asyncio.run(scenario())


def test_page_up_and_down_scroll_the_log_while_the_prompt_has_focus(tmp_path):
    async def scenario():
        app = _app(tmp_path)
        async with app.run_test(size=NARROW) as pilot:
            for i in range(60):
                app._write(f"ligne {i}")
            await pilot.pause()
            log = app.query_one("#log")
            bottom = log.scroll_y
            assert app.focused is app.query_one("#prompt")

            await pilot.press("pageup")
            await pilot.pause()
            assert log.scroll_y < bottom

            await pilot.press("pagedown")
            await pilot.pause()
            assert log.scroll_y == bottom

    asyncio.run(scenario())


def test_a_long_progress_message_wraps_inside_the_screen(tmp_path):
    async def scenario():
        app = _app(tmp_path)
        async with app.run_test(size=NARROW) as pilot:
            app.start_progress()
            app.set_progress_message("lecture " + "y" * 150)
            await pilot.pause(0.3)
            label = app.query_one("#progress")

            assert label.size.width <= NARROW[0]
            assert label.size.height >= 2

    asyncio.run(scenario())


def test_the_status_bar_wraps_inside_the_screen(tmp_path):
    async def scenario():
        app = _app(tmp_path)
        async with app.run_test(size=NARROW) as pilot:
            app._model_name = "modele-tres-long-" + "z" * 40
            app._draw_status()
            await pilot.pause()
            status = app.query_one("#status")

            assert status.size.width <= NARROW[0]
            assert status.size.height >= 2

    asyncio.run(scenario())
