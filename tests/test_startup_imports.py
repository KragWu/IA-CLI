"""Démarrage rapide : `--help` et `init` n'ont pas besoin des bibliothèques du chat.

Mesuré le 2026-11-23 : `iacli --help` prenait ~5 s parce que `cli.py` importait LangChain,
LangGraph, `prompt_toolkit` et `rich` dès le chargement (voir `docs/revues/`)."""

import json
import subprocess
import sys
from pathlib import Path

HEAVY = [
    "langchain_core",
    "langchain_ollama",
    "langgraph",
    "langsmith",
    "prompt_toolkit",
    "rich",
    "markdown_it",
    "textual",
]

SRC = Path(__file__).resolve().parents[1] / "src"


def loaded_heavy_modules(code: str) -> list[str]:
    """Exécute `code` dans un interpréteur neuf et renvoie les bibliothèques lourdes chargées."""
    script = (
        "import json, sys\n"
        f"{code}\n"
        f"heavy = {HEAVY!r}\n"
        "print(json.dumps(sorted(h for h in heavy if any("
        "m == h or m.startswith(h + '.') for m in sys.modules))))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=True,
        env={"PYTHONPATH": str(SRC), "PATH": "", "SYSTEMROOT": _systemroot()},
    )
    return json.loads(result.stdout.strip().splitlines()[-1])


def _systemroot() -> str:
    import os

    return os.environ.get("SYSTEMROOT", "")


def test_importing_the_cli_loads_no_chat_library():
    assert loaded_heavy_modules("import iacli.cli") == []


def test_parsing_the_help_and_init_arguments_loads_no_chat_library():
    code = (
        "from iacli import cli\n"
        "cli.parse_arguments(['init'])\n"
        "cli.build_parser().format_help()\n"
    )
    assert loaded_heavy_modules(code) == []
