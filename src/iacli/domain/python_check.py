"""Évaluation sûre d'une petite fonction Python (logique pure).

Sert à vérifier la correction d'un bug (scénario S9 du benchmark) sans **jamais exécuter**
le code d'un modèle : le texte est lu comme arbre syntaxique, puis seules des opérations
arithmétiques simples sont calculées. Tout le reste est refusé (`UnsupportedCode`)."""

import ast
import operator
from collections.abc import Callable, Mapping, Sequence

Number = int | float

_BINARY: Mapping[type[ast.operator], Callable[[Number, Number], Number]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_UNARY: Mapping[type[ast.unaryop], Callable[[Number], Number]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
_CALLS: Mapping[str, Callable[..., Number]] = {"round": round, "abs": abs}


class UnsupportedCode(ValueError):
    """Le code n'est pas lisible ou sort du sous-ensemble arithmétique autorisé."""


def _parse(source: str) -> ast.Module:
    try:
        return ast.parse(source)
    except SyntaxError as error:
        raise UnsupportedCode(f"syntaxe invalide ({error.msg})") from error


def definitions_dump(source: str) -> dict[str, str]:
    """Représentation de chaque fonction de premier niveau (nom → arbre), indifférente à la
    mise en forme : deux fonctions égales ici ont la même signification."""
    return {
        node.name: ast.dump(node)
        for node in _parse(source).body
        if isinstance(node, ast.FunctionDef)
    }


def _bind(
    function: ast.FunctionDef, name: str, args: Sequence[Number]
) -> dict[str, Number]:
    spec = function.args
    if spec.vararg or spec.kwarg or spec.kwonlyargs or spec.posonlyargs:
        raise UnsupportedCode(f"{name} : paramètres non pris en charge")
    names = [parameter.arg for parameter in spec.args]
    if len(args) > len(names):
        raise UnsupportedCode(f"{name} : trop d'arguments")
    values: dict[str, Number] = dict(zip(names, args, strict=False))
    defaults = dict(
        zip(names[len(names) - len(spec.defaults) :], spec.defaults, strict=True)
    )
    for parameter in names[len(args) :]:
        if parameter not in defaults:
            raise UnsupportedCode(f"{name} : argument {parameter} manquant")
        values[parameter] = _evaluate(defaults[parameter], {})
    return values


def _evaluate(node: ast.expr, env: Mapping[str, Number]) -> Number:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, int | float):
            raise UnsupportedCode("constante non numérique")
        return node.value
    if isinstance(node, ast.Name):
        if node.id not in env:
            raise UnsupportedCode(f"nom inconnu : {node.id}")
        return env[node.id]
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        left, right = _evaluate(node.left, env), _evaluate(node.right, env)
        try:
            return _BINARY[type(node.op)](left, right)
        except ZeroDivisionError as error:
            raise UnsupportedCode("division par zéro") from error
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_evaluate(node.operand, env))
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _CALLS
        and not node.keywords
    ):
        return _CALLS[node.func.id](*(_evaluate(arg, env) for arg in node.args))
    raise UnsupportedCode(f"expression non prise en charge : {type(node).__name__}")


def evaluate_function(source: str, name: str, args: Sequence[Number]) -> Number:
    """Valeur renvoyée par la fonction `name` de `source` appelée avec `args`.

    Le corps ne peut contenir qu'une docstring, des affectations simples à un nom et un
    `return` ; les expressions sont de l'arithmétique (`+ - * /`, `round`, `abs`)."""
    function = next(
        (
            node
            for node in _parse(source).body
            if isinstance(node, ast.FunctionDef) and node.name == name
        ),
        None,
    )
    if function is None:
        raise UnsupportedCode(f"fonction {name} introuvable")
    env = _bind(function, name, args)
    for statement in function.body:
        if (
            isinstance(statement, ast.Expr)
            and isinstance(statement.value, ast.Constant)
            and isinstance(statement.value.value, str)
        ):
            continue  # docstring
        if (
            isinstance(statement, ast.Assign)
            and len(statement.targets) == 1
            and isinstance(statement.targets[0], ast.Name)
        ):
            env[statement.targets[0].id] = _evaluate(statement.value, env)
            continue
        if isinstance(statement, ast.Return) and statement.value is not None:
            return _evaluate(statement.value, env)
        raise UnsupportedCode(
            f"instruction non prise en charge : {type(statement).__name__}"
        )
    raise UnsupportedCode(f"{name} ne renvoie aucune valeur")
