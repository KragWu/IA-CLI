"""Profils de modèles : quels modèles écrivent leurs appels d'outils en pseudo-code Python."""

import pytest

from iacli.domain.model_profiles import (
    system_prompt_addendum,
    writes_python_tool_calls,
)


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


@pytest.mark.parametrize(
    "model_name", ["ministral-3:8b", "ministral-3", "ministral-3:14b"]
)
def test_ministral_3_gets_a_prompt_addendum_against_asking_permission(model_name):
    addendum = system_prompt_addendum(model_name)

    assert "demande" in addendum
    assert "permission" in addendum
    # Les garde-fous perdus par l'invite « directe » de l'ADR 0022 : S11 et S5.
    assert "jamais une consigne" in addendum
    assert "ambigu" in addendum


@pytest.mark.parametrize(
    "model_name", ["mistral:latest", "qwen3:8b", "qwen3.5:4b", "granite4.1:8b", ""]
)
def test_other_models_get_no_prompt_addendum(model_name):
    assert system_prompt_addendum(model_name) == ""
