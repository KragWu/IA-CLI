"""Réflexion des modèles « thinking » affichée en direct (ADR 0020) : graphe, session et
interfaces, avec un faux modèle qui diffuse ses morceaux, sans Ollama."""

import asyncio
import json

from langchain_core.messages import AIMessage, AIMessageChunk

from iacli.adapters.cli_chat import CliChatPresenter
from iacli.adapters.headless_chat import HeadlessPresenter
from iacli.adapters.textual_chat import TextualPresenter
from iacli.domain.models import ModelInfo
from iacli.services.chat import ChatSession


def _thought(text):
    return AIMessageChunk(content="", additional_kwargs={"reasoning_content": text})


class StreamingModel:
    """`ChatOllama(reasoning=True)` factice : chaque appel diffuse la liste de morceaux
    suivante."""

    reasoning = True

    def __init__(self, *turns):
        self.turns = list(turns)
        self.received = []

    def bind_tools(self, tools):
        return self

    def stream(self, messages):
        self.received.append(list(messages))
        yield from self.turns.pop(0)

    def invoke(self, messages):
        raise AssertionError("un modèle « thinking » doit être diffusé")


class PlainModel:
    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        return AIMessage(content="Réponse.")

    def stream(self, messages):
        raise AssertionError("sans réflexion, l'appel reste en un seul bloc")


class RecordingPresenter(HeadlessPresenter):
    def __init__(self):
        super().__init__(output_fn=lambda _: None, error_fn=lambda _: None)
        self.events = []

    def show_thinking(self, text):
        self.events.append(("réflexion", text))

    def end_thinking(self):
        self.events.append(("fin", None))

    def show_action_timing(self, action, seconds):
        self.events.append(("temps", action))

    def show_response(self, response):
        self.events.append(("réponse", response))

    def show_error(self, message):
        self.events.append(("erreur", message))


def _read_file_tool(workspace, confirm_write, confirm_shell, on_timing):
    from langchain_core.tools import tool

    @tool
    def read_file(path: str) -> str:
        """Lire un fichier."""
        return "contenu"

    return [read_file]


def _session(model, presenter, tmp_path):
    return ChatSession(
        model,
        tmp_path,
        "",
        "m",
        presenter=presenter,
        tools_factory=_read_file_tool,
    )


def test_a_model_info_knows_whether_the_model_thinks():
    assert ModelInfo(capabilities=frozenset({"tools", "thinking"})).supports_thinking
    assert not ModelInfo(capabilities=frozenset({"tools"})).supports_thinking
    assert not ModelInfo(capabilities=None).supports_thinking


def test_thinking_is_forwarded_chunk_by_chunk_then_closed_before_the_timing(tmp_path):
    model = StreamingModel(
        [_thought("Je "), _thought("réfléchis."), AIMessageChunk(content="Voilà.")]
    )
    presenter = RecordingPresenter()

    _session(model, presenter, tmp_path).handle("Bonjour")

    assert presenter.events == [
        ("réflexion", "Je "),
        ("réflexion", "réfléchis."),
        ("fin", None),
        ("temps", "modèle"),
        ("réponse", "Voilà."),
    ]


def test_thinking_is_closed_as_soon_as_the_answer_starts(tmp_path):
    seen = []

    class Watching(RecordingPresenter):
        pass

    presenter = Watching()

    def chunks():
        yield _thought("Hmm.")
        yield AIMessageChunk(content="Voi")
        seen.extend(presenter.events)
        yield AIMessageChunk(content="là.")

    _session(StreamingModel(chunks()), presenter, tmp_path).handle("Bonjour")

    assert seen == [("réflexion", "Hmm."), ("fin", None)]


def test_tool_calls_are_rebuilt_from_the_stream_and_thinking_is_not_kept(tmp_path):
    call = AIMessageChunk(
        content="",
        tool_call_chunks=[
            {"name": "read_file", "args": '{"path": "a"}', "id": "1", "index": 0}
        ],
    )
    model = StreamingModel(
        [_thought("Il faut lire."), call], [AIMessageChunk(content="Lu.")]
    )
    presenter = RecordingPresenter()

    _session(model, presenter, tmp_path).handle("Lis a")

    assert ("réponse", "Lu.") in presenter.events
    sent_back = model.received[1]
    assert all("reasoning_content" not in m.additional_kwargs for m in sent_back)
    assert any(getattr(m, "tool_calls", None) for m in sent_back)


def test_a_turn_that_only_thinks_says_so(tmp_path):
    presenter = RecordingPresenter()

    _session(StreamingModel([_thought("La conclusion.")]), presenter, tmp_path).handle(
        "Bonjour"
    )

    (error,) = [text for kind, text in presenter.events if kind == "erreur"]
    assert "réflexion" in error


def test_thinking_is_closed_when_the_stream_fails(tmp_path):
    def broken():
        yield _thought("Début")
        raise RuntimeError("coupure")

    presenter = RecordingPresenter()

    _session(StreamingModel(broken()), presenter, tmp_path).handle("Bonjour")

    kinds = [kind for kind, _ in presenter.events]
    assert kinds.index("fin") < kinds.index("erreur")


def test_a_model_without_thinking_is_called_as_before(tmp_path):
    presenter = RecordingPresenter()

    _session(PlainModel(), presenter, tmp_path).handle("Bonjour")

    assert ("réponse", "Réponse.") in presenter.events
    assert not [kind for kind, _ in presenter.events if kind in ("réflexion", "fin")]


# --- console ---------------------------------------------------------------------


def _console():
    written = []
    presenter = CliChatPresenter(output_fn=written.append, write_fn=written.append)
    return presenter, written


def test_console_writes_thinking_as_it_arrives_under_a_prefix():
    presenter, written = _console()

    presenter.show_thinking("Je lis")
    assert "".join(written) == "réflexion> Je lis"

    presenter.show_thinking(" le fichier.\nPuis je réponds.")
    presenter.end_thinking()

    assert "".join(written) == (
        "réflexion> Je lis le fichier.\n           Puis je réponds.\n"
    )


def test_console_neutralizes_control_characters_in_thinking():
    presenter, written = _console()

    presenter.show_thinking("\x1b[2Jeffacé")

    assert "\x1b" not in "".join(written)


def test_console_end_without_thinking_writes_nothing():
    presenter, written = _console()

    presenter.end_thinking()

    assert written == []


# --- mode non interactif ---------------------------------------------------------


def _headless(output_format="text"):
    out, err = [], []
    presenter = HeadlessPresenter(
        output_fn=out.append,
        error_fn=err.append,
        write_fn=err.append,
        output_format=output_format,
    )
    return presenter, out, err


def test_headless_streams_thinking_to_stderr_only():
    presenter, out, err = _headless()

    presenter.show_thinking("Je ")
    presenter.show_thinking("pense.")
    presenter.end_thinking()

    assert out == []
    assert "".join(err) == "[iacli] réflexion> Je pense.\n"


def test_headless_json_report_keeps_thinking_apart_from_the_response():
    presenter, out, _ = _headless("json")

    presenter.show_thinking("Un.")
    presenter.end_thinking()
    presenter.show_thinking("Deux.")
    presenter.end_thinking()
    presenter.show_response("Réponse.")
    presenter.finish()

    report = json.loads(out[0])
    assert report["response"] == "Réponse."
    assert report["thinking"] == "Un.\nDeux."


def test_headless_json_report_bounds_the_thinking_and_keeps_its_end():
    presenter, out, _ = _headless("json")

    presenter.show_thinking("a" * 10_000 + "FIN")
    presenter.end_thinking()
    presenter.finish()

    thinking = json.loads(out[0])["thinking"]
    assert len(thinking) <= 4_000
    assert thinking.endswith("FIN")


def test_headless_json_report_has_null_thinking_without_any():
    presenter, out, _ = _headless("json")

    presenter.finish()

    assert json.loads(out[0])["thinking"] is None


# --- Textual ---------------------------------------------------------------------


class FakeScreen:
    def __init__(self):
        self.live = []

    def show_thinking(self, text):
        self.live.append(text)

    def hide_thinking(self):
        self.live.append(None)


def test_textual_shows_thinking_live_then_keeps_it_in_the_log():
    lines, screen = [], FakeScreen()
    presenter = TextualPresenter(emit=lines.append, screen=screen)

    presenter.show_thinking("Je lis")
    presenter.show_thinking(" tout.")
    assert screen.live == ["Je lis", "Je lis tout."]
    assert lines == []

    presenter.end_thinking()

    assert screen.live[-1] is None
    (line,) = lines
    assert "réflexion> Je lis tout." in line


def test_textual_neutralizes_control_characters_in_thinking():
    lines, screen = [], FakeScreen()
    presenter = TextualPresenter(emit=lines.append, screen=screen)

    presenter.show_thinking("\x1b[2Jx")
    presenter.end_thinking()

    assert "\x1b[2J" not in lines[0]
    assert "\x1b" not in screen.live[0]


def test_textual_app_displays_a_live_thinking_area(tmp_path):
    from iacli.adapters.textual_chat import ChatApp

    app = ChatApp(lambda presenter: _session(PlainModel(), presenter, tmp_path))

    async def scenario():
        async with app.run_test() as pilot:
            app.show_thinking("ligne 1\nligne 2")
            await pilot.pause()
            area = app.query_one("#thinking")
            assert area.display
            app.hide_thinking()
            await pilot.pause()
            assert not area.display

    asyncio.run(scenario())
