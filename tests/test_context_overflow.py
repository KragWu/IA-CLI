"""Dépassement de la fenêtre de contexte (ADR 0021) : message compréhensible, et la session
reste utilisable ensuite."""

from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool

from iacli.adapters.headless_chat import HeadlessPresenter
from iacli.services.chat import ChatSession

OLLAMA_ERROR = (
    "the prompt is longer than the context length currently available to the model; "
    "shorten the prompt, adjust the context length in settings (status code: 400)"
)


class OverflowingModel:
    """Demande un outil, puis échoue comme Ollama ; répond ensuite normalement."""

    def __init__(self):
        self.calls = 0
        self.received = []

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        self.calls += 1
        self.received.append(list(messages))
        if self.calls == 1:
            return AIMessage(
                content="",
                tool_calls=[{"name": "big", "args": {}, "id": "1"}],
            )
        if self.calls == 2:
            raise RuntimeError(OLLAMA_ERROR)
        return AIMessage(content="Ça repart.")


def _tools(workspace, confirm_write, confirm_shell, on_timing):
    @tool
    def big() -> str:
        """Sortie énorme."""
        return "9" * 50_000

    return [big]


def _run(tmp_path, context_limit=8_000):
    errors = []

    class Presenter(HeadlessPresenter):
        def show_error(self, message):
            errors.append(message)

    model = OverflowingModel()
    session = ChatSession(
        model,
        tmp_path,
        "",
        "m",
        presenter=Presenter(output_fn=lambda _: None, error_fn=lambda _: None),
        tools_factory=_tools,
        context_limit=context_limit,
    )
    session.handle("Lis tout")
    return session, model, errors


def test_the_overflow_is_explained_in_french_with_what_to_do(tmp_path):
    _, _, (error,) = _run(tmp_path)

    assert "fenêtre de contexte" in error
    assert "8 000" in error
    assert "/clear" in error
    assert "num_ctx" in error
    assert "longer than" not in error


def test_the_message_works_without_a_known_context_limit(tmp_path):
    _, _, (error,) = _run(tmp_path, context_limit=None)

    assert "fenêtre de contexte" in error


def test_the_oversized_output_does_not_stay_in_the_history(tmp_path):
    session, model, _ = _run(tmp_path)

    session.handle("Et maintenant ?")

    sent = model.received[-1]
    (result,) = [m for m in sent if isinstance(m, ToolMessage)]
    assert len(result.content) < 200
    assert "retirée" in result.content


def test_another_error_is_shown_unchanged(tmp_path):
    errors = []

    class Failing(OverflowingModel):
        def invoke(self, messages):
            raise RuntimeError("panne réseau")

    class Presenter(HeadlessPresenter):
        def show_error(self, message):
            errors.append(message)

    ChatSession(
        Failing(),
        tmp_path,
        "",
        "m",
        presenter=Presenter(output_fn=lambda _: None, error_fn=lambda _: None),
        tools_factory=_tools,
    ).handle("Bonjour")

    assert errors == ["panne réseau"]
