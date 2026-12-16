"""Couleurs des préfixes du chat console : iacli en bleu, réflexion en cyan, outils en orange, temps et messages d'attente en gris, erreurs et refus en rouge, avertissements et réessais en jaune."""

import time
from io import StringIO

from iacli.adapters.cli_chat import CliChatPresenter
from iacli.domain.status import format_duration

BLUE = "\x1b[94m"
CYAN = "\x1b[96m"
ORANGE = "\x1b[38;5;208m"
GRAY = "\x1b[90m"
RED = "\x1b[91m"
YELLOW = "\x1b[93m"
RESET = "\x1b[0m"


def _coloured():
    shown, written = [], []
    presenter = CliChatPresenter(
        output_fn=shown.append, write_fn=written.append, colors=True
    )
    return presenter, shown, written


def _plain():
    shown, written = [], []
    presenter = CliChatPresenter(output_fn=shown.append, write_fn=written.append)
    return presenter, shown, written


def test_response_prefix_is_blue_when_colours_are_enabled():
    presenter, shown, _ = _coloured()

    presenter.show_response("Bonjour")

    assert f"{BLUE}iacli> {RESET}Bonjour" in shown[0]


def test_thinking_prefix_is_cyan_and_its_text_is_not_coloured():
    presenter, _, written = _coloured()

    presenter.show_thinking("Je lis")
    presenter.end_thinking()

    assert "".join(written) == f"{CYAN}réflexion> {RESET}Je lis\n"


def test_thinking_continuation_lines_stay_aligned_after_the_coloured_prefix():
    presenter, _, written = _coloured()

    presenter.show_thinking("un\ndeux")

    assert "".join(written) == f"{CYAN}réflexion> {RESET}un\n           deux"


def test_tool_call_line_is_orange():
    presenter, shown, _ = _coloured()

    presenter.show_tool_call("read_file", {"path": "a.txt"})

    assert shown[0] == f'{ORANGE}outil> read_file({{"path": "a.txt"}}){RESET}'


def test_tool_result_line_is_orange():
    presenter, shown, _ = _coloured()

    presenter.show_tool_result("read_file")

    assert shown[0] == f"{ORANGE}outil terminé> read_file{RESET}"


def test_without_colours_the_prefixes_are_plain_text():
    presenter, shown, written = _plain()

    presenter.show_response("Bonjour")
    presenter.show_thinking("Je lis")
    presenter.show_tool_call("read_file", {})
    presenter.show_tool_result("read_file")

    assert shown[0] == "\niacli> Bonjour\n"
    assert "".join(written) == "réflexion> Je lis"
    assert shown[1] == "outil> read_file({})"
    assert shown[2] == "outil terminé> read_file"


def test_action_timing_line_is_grey():
    presenter, shown, _ = _coloured()

    presenter.show_action_timing("modèle", 1.5)

    assert shown[0] == f"{GRAY}temps action> modèle : {format_duration(1.5)}{RESET}"


def test_total_duration_line_is_grey():
    presenter, shown, _ = _coloured()

    presenter.show_total_duration(2.0)

    assert shown[0] == f"{GRAY}temps total> demande : {format_duration(2.0)}{RESET}"


def test_timing_lines_stay_plain_without_colours():
    presenter, shown, _ = _plain()

    presenter.show_action_timing("modèle", 1.5)
    presenter.show_total_duration(2.0)

    assert shown == [
        f"temps action> modèle : {format_duration(1.5)}",
        f"temps total> demande : {format_duration(2.0)}",
    ]


class _TtyStringIO(StringIO):
    def isatty(self):
        return True


def test_waiting_message_line_is_grey():
    shown = []
    stream = _TtyStringIO()
    presenter = CliChatPresenter(
        output_fn=shown.append, progress_stream=stream, colors=True
    )

    presenter.start_progress()
    presenter.stop_progress()

    assert shown[0] == f"{GRAY}L'agent traite votre demande...{RESET}"


def test_spinner_line_is_grey():
    stream = _TtyStringIO()
    presenter = CliChatPresenter(
        output_fn=lambda _line: None, progress_stream=stream, colors=True
    )

    presenter.start_progress()
    time.sleep(0.25)
    presenter.stop_progress()

    assert f"\r{GRAY}⠋ L'agent traite votre demande (" in stream.getvalue()


def test_error_line_is_red():
    presenter, shown, _ = _coloured()

    presenter.show_error("boom")

    assert shown[0] == f"{RED}erreur> boom{RESET}"


def test_refused_tool_line_is_red():
    presenter, shown, _ = _coloured()

    presenter.show_tool_refused("write_file", "refusé")

    assert shown[0] == f"{RED}refusé> write_file (refusé){RESET}"


def test_context_warning_line_is_yellow():
    presenter, shown, _ = _coloured()

    presenter.show_context_warning(1900, 2000)

    assert shown[0].startswith(f"{YELLOW}attention> contexte")
    assert shown[0].endswith(RESET)


def test_retry_message_in_the_spinner_is_yellow():
    stream = _TtyStringIO()
    presenter = CliChatPresenter(
        output_fn=lambda _line: None, progress_stream=stream, colors=True
    )

    presenter.start_progress()
    presenter.update_progress("Appel d'outil illisible ; l'agent réessaie")
    time.sleep(0.25)
    presenter.stop_progress()

    assert (
        f"\r{YELLOW}⠋ Appel d'outil illisible ; l'agent réessaie (" in stream.getvalue()
    )


def test_other_progress_messages_stay_grey_after_a_retry_message():
    stream = _TtyStringIO()
    presenter = CliChatPresenter(
        output_fn=lambda _line: None, progress_stream=stream, colors=True
    )

    presenter.start_progress()
    presenter.update_progress("Appel d'outil illisible ; l'agent réessaie")
    presenter.update_progress("L'agent traite votre demande")
    time.sleep(0.25)
    presenter.stop_progress()

    assert f"\r{GRAY}⠋ L'agent traite votre demande (" in stream.getvalue()
