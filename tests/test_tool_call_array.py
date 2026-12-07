"""La forme `[{…}]` écrite dans le texte est un appel d'outil (ADR 0004)."""

import pytest

from iacli.services.tool_call_parser import parse_tool_calls

NAMES = {"read_file", "write_file"}


def test_a_json_array_of_calls_is_recognised():
    # La forme que mistral écrit dans son texte.
    text = (
        ' [{"name": "read_file", "arguments": {"path": "a"}}, '
        '{"name": "write_file", "arguments": {"path": "b", "content": "c"}}]'
    )

    calls = parse_tool_calls(text, NAMES)

    assert calls is not None
    assert [(call["name"], call["args"]) for call in calls] == [
        ("read_file", {"path": "a"}),
        ("write_file", {"path": "b", "content": "c"}),
    ]


@pytest.mark.parametrize(
    "text",
    [
        "[]",
        "[1, 2]",
        '[{"name": "inconnu", "arguments": {}}]',
        '[{"name": "read_file", "arguments": {"path": "a"}}, "texte"]',
        '[[{"name": "read_file", "arguments": {"path": "a"}}]]',
        'Exemple : [{"name": "read_file", "arguments": {"path": "a"}}]',
        '[{"name": "read_file", "arguments": {"path": "a"}}] puis dites-moi.',
    ],
)
def test_other_arrays_stay_ordinary_text(text):
    assert parse_tool_calls(text, NAMES) is None
