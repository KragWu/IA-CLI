import threading

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from iacli.adapters.cli_chat import CliChatPresenter
from iacli.infrastructure.workspace_tools import create_workspace_tools
from iacli.services.chat import ChatSession
from tests.fakes import FakeChatModel

TOOL_CALL = AIMessage(
    content="", tool_calls=[{"name": "list_files", "args": {}, "id": "1"}]
)


def _no_prompt(_text):
    raise AssertionError("la session ne doit pas lire la saisie elle-même")


def _session(tmp_path, model=None, context_limit=None):
    output = []
    presenter = CliChatPresenter(input_fn=_no_prompt, output_fn=output.append)
    session = ChatSession(
        model or FakeChatModel(),
        tmp_path,
        "",
        "fake-model",
        presenter=presenter,
        tools_factory=create_workspace_tools,
        context_limit=context_limit,
    )
    return session, output


def test_a_session_handles_messages_without_reading_the_input_itself(tmp_path):
    session, output = _session(tmp_path)

    assert session.handle("bonjour") is True

    assert any("Réponse 1" in line for line in output)


def test_handle_asks_to_stop_on_exit_commands_only(tmp_path):
    session, _ = _session(tmp_path)

    assert session.handle("/exit") is False
    assert session.handle("/QUIT") is False
    assert session.handle("/help") is True
    assert session.handle("   ") is True


def test_handle_ignores_blank_input_without_calling_the_model(tmp_path):
    model = FakeChatModel()
    session, _ = _session(tmp_path, model)

    session.handle("   ")

    assert model.calls == []


def test_the_history_is_kept_between_two_handled_messages(tmp_path):
    model = FakeChatModel()
    session, _ = _session(tmp_path, model)

    session.handle("premier")
    session.handle("second")

    assert [m.content for m in model.calls[1] if isinstance(m, HumanMessage)] == [
        "premier",
        "second",
    ]


def test_cancel_from_another_thread_stops_the_turn_between_two_steps(tmp_path):
    release = threading.Event()

    class SlowModel(FakeChatModel):
        def invoke(self, messages):
            self.calls.append(messages)
            release.wait(5)
            return TOOL_CALL

    model = SlowModel()
    session, output = _session(tmp_path, model)

    def cancel_later():
        session.cancel()
        release.set()

    threading.Timer(0.2, cancel_later).start()
    assert session.handle("demande longue") is True

    assert "Génération annulée" in output
    assert not any(line.startswith("erreur>") for line in output)
    assert len(model.calls) == 1
    assert not any(line.startswith("outil terminé>") for line in output)


def test_a_cancelled_turn_leaves_no_trace_in_the_history(tmp_path):
    holder = {}

    class CancellingModel(FakeChatModel):
        def invoke(self, messages):
            if not self.calls:
                self.calls.append(messages)
                holder["session"].cancel()
                return TOOL_CALL
            return super().invoke(messages)

    model = CancellingModel()
    session, _ = _session(tmp_path, model)
    holder["session"] = session

    session.handle("annulée")
    session.handle("suivante")

    assert [m.content for m in model.calls[1] if isinstance(m, HumanMessage)] == [
        "suivante"
    ]


def test_cancel_while_idle_does_not_cancel_the_next_turn(tmp_path):
    session, output = _session(tmp_path)

    session.cancel()
    session.handle("bonjour")

    assert "Génération annulée" not in output
    assert any("Réponse 1" in line for line in output)


def test_cancel_during_the_last_step_keeps_the_complete_answer(tmp_path):
    holder = {}

    class LastStepModel(FakeChatModel):
        def invoke(self, messages):
            self.calls.append(messages)
            holder["session"].cancel()
            return AIMessage(content=f"Réponse complète {len(self.calls)}")

    model = LastStepModel()
    session, output = _session(tmp_path, model)
    holder["session"] = session

    session.handle("question")
    session.handle("suite")

    assert any("Réponse complète 1" in line for line in output)
    assert "Génération annulée" not in output
    # La réponse terminée fait partie de l'historique du tour suivant.
    assert [m.content for m in model.calls[1] if isinstance(m, AIMessage)] == [
        "Réponse complète 1"
    ]


def test_cancel_still_stops_a_turn_that_is_retrying_an_unreadable_tool_call(tmp_path):
    holder = {}

    class UnreadableCallModel(FakeChatModel):
        def invoke(self, messages):
            self.calls.append(messages)
            holder["session"].cancel()
            return AIMessage(content='<tool_call>{"name": ')

    model = UnreadableCallModel()
    session, output = _session(tmp_path, model)
    holder["session"] = session

    session.handle("question")

    assert "Génération annulée" in output
    assert len(model.calls) == 1


def test_the_message_sent_to_the_model_keeps_its_indentation(tmp_path):
    model = FakeChatModel()
    session, _ = _session(tmp_path, model)
    snippet = "    def f():\n        return 1"

    session.handle(snippet)

    (sent,) = [m for m in model.calls[0] if isinstance(m, HumanMessage)]
    assert sent.content == snippet


@pytest.mark.parametrize(
    ("typed", "sent"),
    [
        ("question\n", "question"),
        ("question  \n\n", "question"),
        ("\n  \n    def f():\n        pass\n\n", "    def f():\n        pass"),
        ("un\n\ndeux", "un\n\ndeux"),
        ("  indenté", "  indenté"),
    ],
)
def test_only_surrounding_blank_lines_and_trailing_spaces_are_removed(
    tmp_path, typed, sent
):
    model = FakeChatModel()
    session, _ = _session(tmp_path, model)

    session.handle(typed)

    (message,) = [m for m in model.calls[0] if isinstance(m, HumanMessage)]
    assert message.content == sent


def test_a_command_is_still_recognised_around_whitespace(tmp_path):
    session, output = _session(tmp_path)

    assert session.handle("  /exit  ") is False
    assert session.handle("\n/help\n") is True
    assert "Commandes disponibles :" in output


def test_a_cancel_requested_while_the_input_is_being_parsed_is_not_lost(
    tmp_path, monkeypatch
):
    from iacli.services import chat as chat_module

    holder = {}
    real_parse_input = chat_module.parse_input

    def parse_then_cancel(text):
        holder["session"].cancel()
        return real_parse_input(text)

    monkeypatch.setattr(chat_module, "parse_input", parse_then_cancel)
    model = FakeChatModel()
    session, output = _session(tmp_path, model)
    holder["session"] = session

    session.handle("demande")

    assert "Génération annulée" in output
    assert not any("Réponse" in line for line in output)


def test_a_cancel_after_a_finished_message_does_not_affect_the_next_one(tmp_path):
    session, output = _session(tmp_path)

    session.handle("premier")
    session.cancel()
    session.handle("second")

    assert "Génération annulée" not in output
    assert any("Réponse 2" in line for line in output)


def test_a_cancel_during_a_command_does_not_affect_the_next_message(tmp_path):
    holder = {}

    class CancellingPresenter(CliChatPresenter):
        def show_help(self, commands):
            holder["session"].cancel()
            super().show_help(commands)

    output = []
    session = ChatSession(
        FakeChatModel(),
        tmp_path,
        "",
        "fake-model",
        presenter=CancellingPresenter(input_fn=_no_prompt, output_fn=output.append),
        tools_factory=create_workspace_tools,
    )
    holder["session"] = session

    session.handle("/help")
    session.handle("bonjour")

    assert "Génération annulée" not in output
    assert any("Réponse 1" in line for line in output)


def test_a_cancelled_turn_keeps_the_tools_already_run_in_the_history(tmp_path):
    holder = {}

    class CancelAfterOneTool(FakeChatModel):
        def invoke(self, messages):
            self.calls.append(messages)
            if len(self.calls) == 2:
                holder["session"].cancel()
            if len(self.calls) <= 2:
                return TOOL_CALL
            return AIMessage(content="Réponse suivante")

    model = CancelAfterOneTool()
    session, _ = _session(tmp_path, model)
    holder["session"] = session

    session.handle("annulée après un outil")
    session.handle("suivante")

    sent = model.calls[2]
    assert [type(m).__name__ for m in sent[-4:]] == [
        "HumanMessage",
        "AIMessage",
        "ToolMessage",
        "HumanMessage",
    ]


def test_cancel_tells_whether_it_took_effect(tmp_path):
    results = []

    class SpyModel(FakeChatModel):
        def invoke(self, messages):
            results.append(session.cancel())
            return super().invoke(messages)

    session, _ = _session(tmp_path, SpyModel())

    assert session.cancel() is False
    session.handle("bonjour")

    assert results == [True]


def _python_form_session(tmp_path, model_name):
    (tmp_path / "a.txt").write_text("contenu", encoding="utf-8")
    model = FakeChatModel(
        [
            AIMessage(content='Voici :\n```\nread_file("a.txt")\n```'),
            AIMessage(content="Lu."),
        ]
    )
    presenter = CliChatPresenter(input_fn=_no_prompt, output_fn=lambda _line: None)
    session = ChatSession(
        model,
        tmp_path,
        "",
        model_name,
        presenter=presenter,
        tools_factory=create_workspace_tools,
    )
    return session, model


def test_a_mistral_session_runs_the_tool_written_as_python(tmp_path):
    session, model = _python_form_session(tmp_path, "mistral:latest")

    session.handle("Lis a.txt")

    assert len(model.calls) == 2
    assert "contenu" in str(model.calls[1][-1].content)


def test_other_sessions_keep_the_python_form_as_an_answer(tmp_path):
    session, model = _python_form_session(tmp_path, "qwen3:8b")

    session.handle("Lis a.txt")

    assert len(model.calls) == 1


def _system_prompt(tmp_path, model_name):
    model = FakeChatModel()
    presenter = CliChatPresenter(input_fn=_no_prompt, output_fn=lambda _line: None)
    session = ChatSession(
        model,
        tmp_path,
        "consignes de l'utilisateur",
        model_name,
        presenter=presenter,
        tools_factory=create_workspace_tools,
    )
    session.handle("bonjour")
    return str(model.calls[0][0].content)


def test_a_ministral_3_session_adds_its_prompt_addendum(tmp_path):
    from iacli.domain.model_profiles import system_prompt_addendum

    prompt = _system_prompt(tmp_path, "ministral-3:8b")

    assert system_prompt_addendum("ministral-3:8b") in prompt
    # Les instructions de l'utilisateur restent à la fin.
    assert prompt.endswith("consignes de l'utilisateur")


def test_other_sessions_keep_the_common_prompt(tmp_path):
    assert _system_prompt(tmp_path, "qwen3:8b") == _system_prompt(
        tmp_path, "granite4.1:8b"
    )
    assert "permission" not in _system_prompt(tmp_path, "qwen3:8b")


class FakeWorkspaceDiff:
    def __init__(self, diff="", error=None, snapshot_error=None):
        self._diff = diff
        self._error = error
        self._snapshot_error = snapshot_error
        self.snapshots = 0
        self.stats = []

    def snapshot(self):
        if self._snapshot_error:
            raise self._snapshot_error
        self.snapshots += 1

    def diff(self, stat=False):
        self.stats.append(stat)
        if self._error:
            raise self._error
        return self._diff


def _diff_session(tmp_path, workspace_diff):
    output = []
    presenter = CliChatPresenter(input_fn=_no_prompt, output_fn=output.append)
    session = ChatSession(
        FakeChatModel(),
        tmp_path,
        "",
        "fake-model",
        presenter=presenter,
        tools_factory=create_workspace_tools,
        workspace_diff=workspace_diff,
    )
    return session, output


def test_the_snapshot_is_taken_when_the_session_is_created(tmp_path):
    workspace_diff = FakeWorkspaceDiff()

    _diff_session(tmp_path, workspace_diff)

    assert workspace_diff.snapshots == 1


def test_diff_shows_the_changes_of_the_session(tmp_path):
    session, output = _diff_session(tmp_path, FakeWorkspaceDiff("+ligne ajoutée"))

    assert session.handle("/diff") is True

    assert "+ligne ajoutée" in "\n".join(output)


def test_diff_stat_asks_for_the_summary(tmp_path):
    workspace_diff = FakeWorkspaceDiff(" a.txt | 1 +")
    session, output = _diff_session(tmp_path, workspace_diff)

    session.handle("/diff --stat")

    assert workspace_diff.stats == [True]
    assert "a.txt" in "\n".join(output)


def test_diff_says_when_nothing_changed(tmp_path):
    session, output = _diff_session(tmp_path, FakeWorkspaceDiff(""))

    session.handle("/diff")

    assert any("aucune modification" in line for line in output)


def test_diff_with_an_unknown_argument_prints_the_usage(tmp_path):
    workspace_diff = FakeWorkspaceDiff("+x")
    session, output = _diff_session(tmp_path, workspace_diff)

    session.handle("/diff --nope")

    assert workspace_diff.stats == []
    assert any("/diff --stat" in line for line in output)


def test_diff_reports_an_unavailable_repository(tmp_path):
    from iacli.domain.workspace_diff import WorkspaceDiffError

    session, output = _diff_session(
        tmp_path,
        FakeWorkspaceDiff(snapshot_error=WorkspaceDiffError("pas de dépôt Git")),
    )

    assert session.handle("/diff") is True

    assert any("pas de dépôt Git" in line for line in output)


def test_diff_reports_a_failure_of_the_diff_itself(tmp_path):
    from iacli.domain.workspace_diff import WorkspaceDiffError

    session, output = _diff_session(
        tmp_path, FakeWorkspaceDiff(error=WorkspaceDiffError("git diff a échoué"))
    )

    session.handle("/diff")

    assert any("git diff a échoué" in line for line in output)


def test_a_long_diff_is_cut_with_a_pointer_to_git(tmp_path):
    long_diff = "\n".join(f"+ligne {i}" for i in range(2500))
    session, output = _diff_session(tmp_path, FakeWorkspaceDiff(long_diff))

    session.handle("/diff")

    text = "\n".join(output)
    assert "+ligne 1999" in text and "+ligne 2000" not in text
    assert "500" in text and "git diff" in text


def test_diff_is_unavailable_without_a_workspace_diff(tmp_path):
    session, output = _session(tmp_path)

    session.handle("/diff")

    assert any("indisponible" in line for line in output)


def test_diff_is_listed_in_the_help():
    from iacli.domain.commands import COMMANDS

    diff = next(c for c in COMMANDS if c.name == "/diff")
    assert diff.accepts_arguments is True


def _pager_presenter(pager, height, output):
    return CliChatPresenter(
        input_fn=_no_prompt,
        output_fn=output.append,
        pager=pager,
        page_height=lambda: height,
    )


def test_a_diff_taller_than_the_terminal_goes_through_the_pager():
    output, paged = [], []
    presenter = _pager_presenter(paged.append, 5, output)

    presenter.show_diff("\n".join(f"+l{i}" for i in range(20)))

    assert len(paged) == 1 and "+l19" in paged[0]
    assert output == []


def test_a_short_diff_is_printed_without_the_pager():
    output, paged = [], []
    presenter = _pager_presenter(paged.append, 50, output)

    presenter.show_diff("+une\n+deux")

    assert paged == []
    assert "+deux" in "\n".join(output)


def test_a_failing_pager_falls_back_to_printing_the_diff():
    output = []

    def broken(_text):
        raise OSError("pager introuvable")

    presenter = _pager_presenter(broken, 2, output)

    presenter.show_diff("+a\n+b\n+c\n+d")

    assert "+d" in "\n".join(output)


def test_the_control_characters_of_a_diff_are_neutralized():
    output = []
    presenter = _pager_presenter(None, 50, output)

    presenter.show_diff("+\x1b[31mrouge")

    assert "\x1b" not in "\n".join(output).replace("\\x1b", "")


@pytest.mark.parametrize("reasoning", [False, True])
def test_usage_counts_completed_ollama_calls_without_sending_commands(
    tmp_path, reasoning
):
    import json

    import httpx
    from langchain_ollama import ChatOllama

    requests = []

    def reply(request):
        requests.append(request)
        counts = [(10, 6, 1_000_000_000), (30, 4, 3_000_000_000)]
        prompt, output, ns = counts[len(requests) - 1]
        data = {
            "model": "test",
            "message": {"role": "assistant", "content": "ok"},
            "done": True,
            "prompt_eval_count": prompt,
            "eval_count": output,
            "eval_duration": ns,
        }
        return httpx.Response(200, text=json.dumps(data) + "\n")

    model = ChatOllama(
        model="test",
        reasoning=reasoning,
        client_kwargs={"transport": httpx.MockTransport(reply)},
    )
    session, output = _session(tmp_path, model=model)
    for line in ["a", "b", "/usage", "/usage"]:
        session.handle(line)

    assert len(requests) == 2
    assert output[-1] == output[-2]
    assert "2/2" in output[-1]
    assert output[-1].splitlines()[-1].split() == ["40", "|", "10", "|", "2,50"]
    session.handle("/clear")
    session.handle("/usage")
    assert "aucune mesure" in output[-1]
    assert len(requests) == 2
