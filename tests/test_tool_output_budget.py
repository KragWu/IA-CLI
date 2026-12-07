"""Sorties d'outils bornées par la fenêtre de contexte (ADR 0021) : un long fichier ne doit
pas faire échouer le tour (erreur 400 d'Ollama), et le modèle doit pouvoir lire la suite."""

import sys

import pytest

from iacli.domain.context import estimate_tokens, fitting_length
from iacli.infrastructure.workspace_tools import create_workspace_tools

BUDGET = 1_000


def _tools(tmp_path, output_tokens=BUDGET):
    return {
        item.name: item
        for item in create_workspace_tools(
            tmp_path,
            lambda _path, _diff: False,
            lambda _command, _cwd: True,
            output_tokens=output_tokens,
        )
    }


def _numbered(count):
    return "".join(
        f"ligne numéro {number:04d} du fichier\n" for number in range(1, count + 1)
    )


# --- estimation ------------------------------------------------------------------


def test_digits_cost_more_than_letters():
    assert estimate_tokens("1234567890" * 30) == 300
    assert estimate_tokens("abcdefghij" * 30) == 100


def test_fitting_length_respects_the_token_budget_and_the_character_limit():
    assert fitting_length("a" * 100, max_tokens=10, max_chars=1000) == 30
    assert fitting_length("1" * 100, max_tokens=10, max_chars=1000) == 10
    assert fitting_length("a" * 100, max_tokens=1000, max_chars=40) == 40
    assert fitting_length("abc", max_tokens=1000, max_chars=1000) == 3


# --- read_file -------------------------------------------------------------------


def test_a_short_file_is_returned_unchanged(tmp_path):
    (tmp_path / "a.txt").write_text("un\ndeux\n", encoding="utf-8")

    assert _tools(tmp_path)["read_file"].invoke({"path": "a.txt"}) == "un\ndeux\n"


def test_a_long_file_is_cut_on_a_line_and_says_how_to_continue(tmp_path):
    (tmp_path / "long.txt").write_text(_numbered(500), encoding="utf-8")

    result = _tools(tmp_path)["read_file"].invoke({"path": "long.txt"})

    body, marker = result.rsplit("\n[", 1)
    last = len(body.splitlines())
    assert estimate_tokens(body) <= BUDGET
    assert body.splitlines()[-1] == f"ligne numéro {last:04d} du fichier"
    assert f"lignes 1 à {last} sur 500" in marker
    assert f"start_line={last + 1}" in marker
    assert "search_files" in marker


def test_start_line_reads_the_following_part_until_the_end(tmp_path):
    (tmp_path / "long.txt").write_text(_numbered(500), encoding="utf-8")
    read = _tools(tmp_path)["read_file"]

    result = read.invoke({"path": "long.txt", "start_line": 480})

    assert result.startswith("ligne numéro 0480")
    assert "ligne numéro 0500" in result
    assert "tronqué" not in result


@pytest.mark.parametrize("start_line", [0, -3])
def test_a_start_line_before_the_first_line_means_the_first_line(tmp_path, start_line):
    # Observé avec qwen2.5-coder : `start_line=0` ; l'intention ne fait aucun doute.
    (tmp_path / "a.txt").write_text("un\ndeux\n", encoding="utf-8")

    result = _tools(tmp_path)["read_file"].invoke(
        {"path": "a.txt", "start_line": start_line}
    )

    assert result == "un\ndeux\n"


def test_a_start_line_after_the_end_of_the_file_is_an_error(tmp_path):
    (tmp_path / "long.txt").write_text(_numbered(500), encoding="utf-8")

    with pytest.raises(ValueError, match="500 lignes"):
        _tools(tmp_path)["read_file"].invoke({"path": "long.txt", "start_line": 501})


def test_a_single_huge_line_is_cut(tmp_path):
    (tmp_path / "min.js").write_text("x" * 100_000, encoding="utf-8")

    result = _tools(tmp_path)["read_file"].invoke({"path": "min.js"})

    assert len(result) < 3_500
    assert "ligne 1 coupée" in result


def test_without_a_budget_only_the_character_limit_applies(tmp_path):
    (tmp_path / "long.txt").write_text(_numbered(500), encoding="utf-8")

    result = _tools(tmp_path, output_tokens=None)["read_file"].invoke(
        {"path": "long.txt"}
    )

    assert result == _numbered(500)


# --- autres outils ---------------------------------------------------------------


def test_search_results_are_bounded_too(tmp_path):
    (tmp_path / "a.log").write_text(
        ("ERREUR " + "9" * 200 + "\n") * 80, encoding="utf-8"
    )

    result = _tools(tmp_path)["search_files"].invoke({"query": "ERREUR"})

    assert estimate_tokens(result) <= BUDGET + 50
    assert "tronqué" in result
    assert result.startswith("a.log:1:")


def test_shell_output_is_bounded_and_keeps_the_error_stream(tmp_path):
    script = tmp_path / "bruit.py"
    script.write_text(
        "import sys\nprint('7' * 20000)\nprint('FATAL', file=sys.stderr)\n",
        encoding="utf-8",
    )

    result = _tools(tmp_path)["run_shell"].invoke(
        {"command": f'"{sys.executable}" bruit.py'}
    )

    assert len(result) < 2_000
    assert "FATAL" in result
