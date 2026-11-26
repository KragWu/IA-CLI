"""Un nom importé seulement sous `if TYPE_CHECKING:` n'existe pas à l'exécution : dans une
annotation, il doit être **entre guillemets**.

Python 3.14 évalue les annotations à la demande (PEP 649) et masque l'erreur ; Python 3.11 à
3.13 les évaluent à la définition de la fonction, et l'import du module échoue avec un
`NameError`. Trouvé le 2026-11-26 par la vérification sous WSL (Python 3.12) : `iacli` ne
démarrait plus. Ce test lit le code source, il échoue donc quelle que soit la version."""

import ast
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "src" / "iacli"


def _type_checking_names(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    for node in tree.body:
        if (
            isinstance(node, ast.If)
            and isinstance(node.test, ast.Name)
            and node.test.id == "TYPE_CHECKING"
        ):
            for statement in node.body:
                if isinstance(statement, ast.ImportFrom | ast.Import):
                    names.update(
                        alias.asname or alias.name.split(".")[0]
                        for alias in statement.names
                    )
    return names


def _annotations(tree: ast.Module):
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            arguments = node.args
            for argument in [
                *arguments.posonlyargs,
                *arguments.args,
                *arguments.kwonlyargs,
                arguments.vararg,
                arguments.kwarg,
            ]:
                if argument is not None and argument.annotation is not None:
                    yield argument.annotation
            if node.returns is not None:
                yield node.returns
        elif isinstance(node, ast.AnnAssign):
            yield node.annotation


def _unquoted_names(annotation: ast.expr) -> set[str]:
    # Une chaîne (annotation entre guillemets) n'est pas évaluée : ast.Constant, ignorée.
    return {node.id for node in ast.walk(annotation) if isinstance(node, ast.Name)}


MODULES = sorted(
    path
    for path in SOURCE.rglob("*.py")
    if "TYPE_CHECKING" in path.read_text(encoding="utf-8")
)


@pytest.mark.parametrize("path", MODULES, ids=lambda path: path.name)
def test_type_checking_names_are_quoted_in_annotations(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    if "from __future__ import annotations" in path.read_text(encoding="utf-8"):
        return
    hidden = _type_checking_names(tree)

    offending = {
        name
        for annotation in _annotations(tree)
        for name in _unquoted_names(annotation) & hidden
    }

    assert not offending, f"{path.name} : à mettre entre guillemets : {offending}"


def test_the_modules_using_type_checking_are_found():
    assert {path.name for path in MODULES} >= {"cli.py", "ports.py"}
