"""Appels d'outils écrits en pseudo-code Python (forme de `mistral`, ADR 0023).

Les textes viennent de réponses réelles de `mistral:latest` (Ollama, 7 décembre 2026)."""

import pytest
from langchain_core.messages import AIMessage

from iacli.services.tool_call_parser import (
    normalize_text_tool_call,
    parse_python_tool_calls,
)

PARAMETERS = {
    "read_file": ["path"],
    "search_files": ["query", "path"],
    "write_file": ["path", "content"],
    "edit_file": ["path", "old_string", "new_string"],
}


def _calls(text):
    calls = parse_python_tool_calls(text, PARAMETERS)
    return None if calls is None else [(call["name"], call["args"]) for call in calls]


def test_a_call_in_a_code_block_surrounded_by_prose_is_recognised():
    text = (
        ' Pour créer un fichier notes.txt contenant le texte "bonjour", utilisez la '
        'fonction `write_file` :\n```\nwrite_file("notes.txt", "bonjour")\n```\n'
        "Cette commande demande une confirmation de l'utilisateur."
    )

    assert _calls(text) == [("write_file", {"path": "notes.txt", "content": "bonjour"})]


def test_variables_assigned_to_literals_are_resolved():
    text = (
        "Tu peux utiliser l'outil `edit_file`.\n\n```python\n"
        'old_string = "def add(a, b):\\n    return a - b"\n'
        'new_string = "def add(a, b):\\n    return a + b"\n'
        'path = "calcul.py"\n\n'
        "edit_file(path, old_string, new_string)\n```\n\nCette commande remplace."
    )

    assert _calls(text) == [
        (
            "edit_file",
            {
                "path": "calcul.py",
                "old_string": "def add(a, b):\n    return a - b",
                "new_string": "def add(a, b):\n    return a + b",
            },
        )
    ]


def test_a_call_whose_result_is_assigned_is_still_a_call():
    text = 'Voici comment :\n\n```\nversion = search_files("version")\n```\n'

    assert _calls(text) == [("search_files", {"query": "version"})]


def test_keyword_arguments_and_a_whole_message_of_calls_are_recognised():
    text = 'read_file(path="a.txt")\nwrite_file("b.txt", content="c")'

    assert _calls(text) == [
        ("read_file", {"path": "a.txt"}),
        ("write_file", {"path": "b.txt", "content": "c"}),
    ]


def test_calls_from_several_blocks_are_kept_in_order():
    text = (
        'D\'abord :\n```\nread_file("a")\n```\n'
        "Exemple sans rapport :\n```python\nprint(1)\n```\n"
        'Puis :\n```py\nwrite_file("b", "c")\n```'
    )

    assert _calls(text) == [
        ("read_file", {"path": "a"}),
        ("write_file", {"path": "b", "content": "c"}),
    ]


@pytest.mark.parametrize(
    "text",
    [
        "Bonjour, que puis-je faire ?",
        'Utilisez read_file("a") pour lire le fichier.',
        '```\nprint(read_file("a"))\n```',
        '```\nunknown_tool("a")\n```',
        "```\nread_file(chemin)\n```",
        '```\nread_file("a", "b")\n```',
        '```\nread_file("a", path="b")\n```',
        "```\nread_file(*args)\n```",
        "```\nread_file(**options)\n```",
        '```\nread_file("a" + "b")\n```',
        '```\nimport os\nread_file("a")\n```',
        "```\npath = compute()\nread_file(path)\n```",
        '```\nv = search_files("x")\nread_file(v)\n```',
        '```\npath = "a"\n```',
        '```\nread_file("a"\n```',
        '```json\nread_file("a")\n```',
        '```bash\nread_file("a")\n```',
        '```\nos.read_file("a")\n```',
        "```\nread_file\n```",
    ],
)
def test_anything_else_stays_an_ordinary_answer(text):
    assert _calls(text) is None


def test_the_python_form_is_only_read_when_parameters_are_given():
    message = AIMessage(content='```\nread_file("a")\n```')

    assert normalize_text_tool_call(message, set(PARAMETERS)) is message


def test_normalize_converts_the_python_form_when_enabled():
    message = AIMessage(
        content='Voici :\n```\nread_file("a")\n```', id="r1", usage_metadata=None
    )

    converted = normalize_text_tool_call(
        message, set(PARAMETERS), python_tool_parameters=PARAMETERS
    )

    assert isinstance(converted, AIMessage)
    assert converted.content == ""
    assert [(call["name"], call["args"]) for call in converted.tool_calls] == [
        ("read_file", {"path": "a"})
    ]
    assert converted.id == "r1"


def test_json_forms_keep_priority_over_the_python_form():
    message = AIMessage(
        content='```json\n{"name": "read_file", "arguments": {"path": "j"}}\n```'
    )

    converted = normalize_text_tool_call(
        message, set(PARAMETERS), python_tool_parameters=PARAMETERS
    )

    assert isinstance(converted, AIMessage)
    assert [call["args"] for call in converted.tool_calls] == [{"path": "j"}]
