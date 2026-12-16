"""Couleurs du chat Textual : mêmes règles que la console (préfixes, lignes de temps, erreurs)."""

from iacli.adapters.textual_chat import TextualPresenter

BLUE = "\x1b[94m"
CYAN = "\x1b[96m"
ORANGE = "\x1b[38;5;208m"
GREY = "\x1b[90m"
RED = "\x1b[91m"
YELLOW = "\x1b[93m"
RESET = "\x1b[0m"


def _coloured():
    lines = []
    return TextualPresenter(emit=lines.append, colours=True), lines


def _plain():
    lines = []
    return TextualPresenter(emit=lines.append), lines


def test_response_prefix_is_blue():
    presenter, lines = _coloured()

    presenter.show_response("Bonjour")

    assert f"{BLUE}iacli> {RESET}Bonjour" in lines[0]


def test_tool_call_line_is_orange():
    presenter, lines = _coloured()

    presenter.show_tool_call("read_file", {"path": "a.txt"})

    assert lines == [f'{ORANGE}outil> read_file({{"path": "a.txt"}}){RESET}']


def test_tool_result_line_is_orange():
    presenter, lines = _coloured()

    presenter.show_tool_result("read_file")

    assert lines == [f"{ORANGE}outil terminé> read_file{RESET}"]


def test_timing_lines_are_grey():
    presenter, lines = _coloured()

    presenter.show_action_timing("modèle", 1.5)
    presenter.show_total_duration(2.0)

    assert lines[0].startswith(f"{GREY}temps action> modèle : ")
    assert lines[1].startswith(f"{GREY}temps total> demande : ")
    assert all(line.endswith(RESET) for line in lines)


def test_error_and_refusal_lines_are_red():
    presenter, lines = _coloured()

    presenter.show_error("panne")
    presenter.show_tool_refused("write_file", "refusé")

    assert lines == [
        f"{RED}erreur> panne{RESET}",
        f"{RED}refusé> write_file (refusé){RESET}",
    ]


def test_context_warning_is_yellow():
    presenter, lines = _coloured()

    presenter.show_context_warning(1900, 2000)

    assert lines[0].startswith(f"{YELLOW}attention> contexte")
    assert lines[0].endswith(RESET)


def test_thinking_prefix_is_cyan_and_the_body_stays_dim():
    presenter, lines = _coloured()

    presenter.show_thinking("Je lis")
    presenter.end_thinking()

    assert lines == [f"{CYAN}réflexion> {RESET}\x1b[2mJe lis\x1b[0m"]


def test_without_colours_lines_are_unchanged():
    presenter, lines = _plain()

    presenter.show_error("panne")
    presenter.show_tool_call("read_file", {})
    presenter.show_action_timing("modèle", 1.5)

    assert lines[0] == "erreur> panne"
    assert lines[1] == "outil> read_file({})"
    assert lines[2].startswith("temps action> modèle : ")
    assert "\x1b" not in "".join(lines)
