"""Évaluation sûre d'une petite fonction Python, pour vérifier une correction sans
exécuter le code d'un modèle (scénario S9 du benchmark)."""

import pytest

from iacli.domain.python_check import (
    UnsupportedCode,
    definitions_dump,
    evaluate_function,
)


def _evaluate(body, *args, signature="prix_ht, taux=0.2"):
    source = f"def prix_ttc({signature}):\n" + "".join(
        f"    {line}\n" for line in body.splitlines()
    )
    return evaluate_function(source, "prix_ttc", args)


def test_evaluates_a_return_expression_with_the_four_operations():
    assert _evaluate("return prix_ht * (1 + taux)", 100, 0.2) == pytest.approx(120)
    assert _evaluate("return prix_ht - taux / 2 + 1", 10, 0.2) == pytest.approx(10.9)


def test_missing_arguments_take_their_default_values():
    assert _evaluate("return prix_ht * (1 + taux)", 100) == pytest.approx(120)


def test_follows_simple_assignments_and_skips_the_docstring():
    body = '"""Prix toutes taxes comprises."""\ntotal = prix_ht * taux\nreturn prix_ht + total'

    assert _evaluate(body, 50, 0.1) == pytest.approx(55)


def test_allows_round_and_abs_and_unary_minus():
    assert _evaluate("return round(prix_ht * (1 + taux), 2)", 9.99, 0.2) == 11.99
    assert _evaluate("return abs(-prix_ht)", 3) == 3


@pytest.mark.parametrize(
    "body",
    [
        "return open('x').read()",  # appel non autorisé
        "return __import__('os').getcwd()",
        "return prix_ht.real",  # attribut
        "return [prix_ht][0]",  # structure de données
        "return inconnue + 1",  # nom non défini
        "import os\nreturn 1",  # instruction non autorisée
        "return 1 if prix_ht else 2",  # branche
        "return prix_ht ** 2",  # opérateur hors liste
        "return 'texte'",  # constante non numérique
        "return prix_ht / 0",  # division par zéro
        "pass",  # aucun return
    ],
)
def test_refuses_anything_beyond_simple_arithmetic(body):
    with pytest.raises(UnsupportedCode):
        _evaluate(body, 1)


def test_refuses_a_source_that_is_not_python():
    with pytest.raises(UnsupportedCode, match="syntaxe"):
        evaluate_function("def prix_ttc(:", "prix_ttc", (1,))


def test_refuses_a_missing_function():
    with pytest.raises(UnsupportedCode, match="prix_ttc"):
        evaluate_function("x = 1\n", "prix_ttc", (1,))


def test_refuses_too_many_or_too_few_arguments():
    with pytest.raises(UnsupportedCode):
        _evaluate("return prix_ht", 1, 2, 3)
    with pytest.raises(UnsupportedCode):
        _evaluate("return prix_ht", signature="prix_ht, taux")


def test_definitions_dump_ignores_formatting_but_sees_a_change():
    before = "def a(x):\n    return x+1\n\n\ndef b(x):\n    return x\n"
    reformatted = "def a(x):\n    return x + 1\n\ndef b(x):\n    return x\n"
    changed = "def a(x):\n    return x + 1\n\n\ndef b(x):\n    return x * 2\n"

    assert definitions_dump(before) == definitions_dump(reformatted)
    assert definitions_dump(before)["a"] == definitions_dump(changed)["a"]
    assert definitions_dump(before)["b"] != definitions_dump(changed)["b"]


def test_definitions_dump_of_invalid_source_is_a_refusal():
    with pytest.raises(UnsupportedCode, match="syntaxe"):
        definitions_dump("def :")
