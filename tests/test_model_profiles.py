"""Profils de modèles : quels modèles écrivent leurs appels d'outils en pseudo-code Python."""

import pytest

from iacli.domain.model_profiles import writes_python_tool_calls


@pytest.mark.parametrize(
    "model_name", ["mistral", "mistral:latest", "mistral:7b", "MISTRAL:latest"]
)
def test_mistral_writes_its_tool_calls_as_python(model_name):
    assert writes_python_tool_calls(model_name) is True


@pytest.mark.parametrize(
    "model_name",
    [
        "ministral-3:8b",
        "mistral-nemo:latest",
        "qwen3:8b",
        "qwen2.5-coder:7b",
        "granite4.1:8b",
        "",
    ],
)
def test_other_models_are_not_affected(model_name):
    assert writes_python_tool_calls(model_name) is False
