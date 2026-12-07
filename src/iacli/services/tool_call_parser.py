"""Reconnaissance des appels d'outils écrits dans le texte d'un modèle (logique pure).

Certains petits modèles locaux n'utilisent pas le tool calling natif d'Ollama et
écrivent leur appel en JSON dans leur réponse, ou en pseudo-code Python (`mistral`)."""

import ast
import json
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

# Bloc de code markdown ```json ... ``` glissé par un petit modèle dans sa prose.
_JSON_FENCE = re.compile(r"```json[ \t]*\r?\n(.*?)```", re.DOTALL | re.IGNORECASE)

# Format Hermes/Qwen : <tool_call>{"name": ..., "arguments": {...}}</tool_call>.
_TOOL_CALL_OPEN = "<tool_call>"
_TOOL_CALL_CLOSE = "</tool_call>"

# Prochain élément qui compte pour le balayage : une balise ouvrante ou un délimiteur
# de code markdown (bloc ``` ou extrait `...`).
_NEXT_TOKEN = re.compile(re.escape(_TOOL_CALL_OPEN) + r"|```|`")


def _make_tool_call(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {"name": name, "args": arguments, "id": str(uuid4()), "type": "tool_call"}


_TAG_EXPECTED_FORMAT = (
    'Renvoie un JSON valide de la forme {"name": "<outil>", "arguments": {...}} '
    "entre <tool_call> et </tool_call>."
)


@dataclass(frozen=True)
class MalformedToolCall:
    """Appel d'outil manifestement raté (balise `<tool_call>` illisible).

    `error` est un message destiné au modèle pour qu'il corrige son appel ;
    `truncated` indique que la réponse a été coupée par la limite de tokens."""

    error: str
    truncated: bool = False


_FEEDBACK_KEY = "iacli_tool_call_feedback"


def make_tool_call_feedback(error: str) -> HumanMessage:
    """Message qui renvoie au modèle l'erreur de son appel illisible.

    Il reste un `HumanMessage` (certains modèles locaux n'acceptent un message système
    qu'en début de conversation) mais est marqué : il ne vient pas de l'utilisateur."""
    return HumanMessage(content=error, additional_kwargs={_FEEDBACK_KEY: True})


def is_tool_call_feedback(message: BaseMessage) -> bool:
    """Indique si `message` a été créé par `make_tool_call_feedback`."""
    return isinstance(message, HumanMessage) and bool(
        message.additional_kwargs.get(_FEEDBACK_KEY)
    )


_TRUNCATED_REASON = (
    "ta réponse a été coupée par la limite de tokens avant la fin de l'appel. "
    "Fais un appel plus court (par exemple, découpe un gros write_file en "
    "plusieurs écritures)."
)


def truncated_series_message(streak: int) -> str:
    return (
        f"Les réponses du modèle ont été coupées par la limite de tokens {streak} fois "
        "de suite pendant un appel d'outil. Augmentez `num_ctx` dans config.toml ou "
        "demandez une action plus petite."
    )


def _error_message(reason: str) -> str:
    return (
        f"Ton appel d'outil <tool_call> est invalide : {reason} {_TAG_EXPECTED_FORMAT}"
    )


def _truncated() -> MalformedToolCall:
    return MalformedToolCall(_error_message(_TRUNCATED_REASON), truncated=True)


def _malformed(reason: str, *, truncated: bool = False) -> MalformedToolCall:
    """Un appel coupé par la limite de tokens se corrige autrement qu'une erreur de syntaxe."""
    if truncated:
        return _truncated()
    return MalformedToolCall(_error_message(reason))


def _skip_spaces(text: str, position: int) -> int:
    while position < len(text) and text[position].isspace():
        position += 1
    return position


def _end_of_markdown_code(text: str, delimiter: re.Match[str]) -> int:
    """Position après le code markdown qui commence par `delimiter`, ou juste après le
    délimiteur s'il n'est jamais refermé (un bloc ``` peut couvrir plusieurs lignes, un
    extrait `...` reste sur sa ligne) : ce n'est alors que du texte ordinaire."""
    marker = delimiter.group()
    if marker == "```":
        limit = len(text)
    else:
        newline = text.find("\n", delimiter.end())
        limit = len(text) if newline == -1 else newline
    closing = text.find(marker, delimiter.end(), limit)
    return delimiter.end() if closing == -1 else closing + len(marker)


def _parse_tagged_tool_calls(
    text: str, *, truncated: bool = False
) -> list[dict[str, Any]] | MalformedToolCall | None:
    """Renvoie les tool calls des balises `<tool_call>` de `text`, un `MalformedToolCall`
    si l'une est invalide, None s'il n'y en a aucune. Le nom n'est pas confronté aux
    outils connus : `ToolNode` renverra lui-même une erreur au modèle pour un outil
    inconnu.

    Une balise n'est une tentative d'appel que si du JSON (`{` ou `[`) la suit ; sinon
    c'est une simple mention dans la prose, ignorée. Une balise citée dans du code
    markdown (bloc ``` ou extrait `...`) est un exemple, pas un appel : elle est ignorée
    aussi. Le texte est balayé dans l'ordre et le JSON d'une vraie balise est lu par un
    décodeur (non par une regex ou un masquage) : ses chaînes peuvent donc contenir
    `</tool_call>` ou du markdown.

    `truncated` : la génération s'est arrêtée sur la limite de tokens ; un JSON coupé
    ou une balise non refermée sont alors signalés comme tronqués."""
    decoder = json.JSONDecoder()
    calls: list[dict[str, Any]] = []
    position = 0
    while (token := _NEXT_TOKEN.search(text, position)) is not None:
        if token.group() != _TOOL_CALL_OPEN:
            position = _end_of_markdown_code(text, token)
            continue
        start = _skip_spaces(text, token.end())
        if truncated and start == len(text):
            # Coupé juste après la balise ouvrante : rien ne dit encore que c'est du JSON.
            return _truncated()
        if text[start : start + 1] not in ("{", "["):
            position = start
            continue
        try:
            payload, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError as error:
            return _malformed(f"JSON illisible ({error}).", truncated=truncated)
        end = _skip_spaces(text, end)
        if not text.startswith(_TOOL_CALL_CLOSE, end):
            return _malformed(
                "une balise <tool_call> n'est pas refermée par </tool_call>.",
                truncated=truncated,
            )
        position = end + len(_TOOL_CALL_CLOSE)
        if not isinstance(payload, dict):
            return _malformed('le JSON doit être un objet avec "name" et "arguments".')
        name = payload.get("name")
        arguments = payload.get("arguments", {})
        if not isinstance(name, str):
            return _malformed('le champ "name" (texte) est obligatoire.')
        if not isinstance(arguments, dict):
            return _malformed('le champ "arguments" doit être un objet JSON.')
        calls.append(_make_tool_call(name, arguments))
    return calls or None


def parse_tool_calls(
    text: str, tool_names: Collection[str]
) -> list[dict[str, Any]] | None:
    """Renvoie des tool calls si `text` ne contient que des objets JSON
    `{"name": ..., "arguments": {...}}` désignant des outils connus, seuls ou dans un
    tableau (la forme de mistral), sinon None."""
    decoder = json.JSONDecoder()
    position = 0
    payloads = []
    while position < len(text):
        position = _skip_spaces(text, position)
        if position == len(text):
            break
        try:
            payload, position = decoder.raw_decode(text, position)
        except json.JSONDecodeError:
            return None
        items = payload if isinstance(payload, list) else [payload]
        if not all(isinstance(item, dict) for item in items):
            return None
        payloads.extend(items)

    if not payloads:
        return None

    calls = []
    for payload in payloads:
        name = payload.get("name")
        arguments = payload.get("arguments")
        if (
            not isinstance(name, str)
            or name not in tool_names
            or not isinstance(arguments, dict)
        ):
            return None
        calls.append(_make_tool_call(name, arguments))
    return calls


_NAMED_CALL = re.compile(r"(\w+)[ \t]*:?[ \t]*(\(?)[ \t]*(?=\{)")


def parse_named_tool_calls(
    text: str, tool_names: Collection[str]
) -> list[dict[str, Any]] | None:
    """Reconnaît `nom_d_outil {arguments}` (aussi `nom: {…}` et `nom({…})`) : la forme que
    qwen2.5-coder écrit à la place du JSON `{"name", "arguments"}` (mesure S4 du 6 décembre
    2026). **Tout** le message doit être fait de tels appels, d'outils connus : une phrase qui
    cite un appel (`Utilisez read_file {…} pour lire`) reste une réponse."""
    decoder = json.JSONDecoder()
    position = 0
    calls = []
    while True:
        position = _skip_spaces(text, position)
        if position == len(text):
            break
        match = _NAMED_CALL.match(text, position)
        if match is None or match.group(1) not in tool_names:
            return None
        try:
            arguments, position = decoder.raw_decode(text, match.end())
        except json.JSONDecodeError:
            return None
        if not isinstance(arguments, dict):
            return None
        if match.group(2):
            position = _skip_spaces(text, position)
            if text[position : position + 1] != ")":
                return None
            position += 1
        calls.append(_make_tool_call(match.group(1), arguments))
    return calls or None


# Bloc de code markdown sans langage ou en Python : là où mistral écrit ses appels.
_CODE_FENCE = re.compile(r"```([\w+-]*)[ \t]*\r?\n(.*?)```", re.DOTALL)
_PYTHON_FENCE_LANGUAGES = frozenset({"", "python", "py", "python3"})


class _NotACall(Exception):
    """Le code lu n'est pas fait uniquement d'appels d'outils lisibles."""


def _python_value(node: ast.expr, variables: dict[str, Any]) -> Any:
    """Valeur littérale de `node`, ou d'une variable affectée plus haut à un littéral."""
    if isinstance(node, ast.Name):
        if node.id not in variables:
            raise _NotACall
        return variables[node.id]
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        raise _NotACall from None


def _python_call(
    call: ast.Call,
    tool_parameters: Mapping[str, Sequence[str]],
    variables: dict[str, Any],
) -> dict[str, Any]:
    if not isinstance(call.func, ast.Name) or call.func.id not in tool_parameters:
        raise _NotACall
    parameters = tool_parameters[call.func.id]
    if len(call.args) > len(parameters):
        raise _NotACall
    arguments: dict[str, Any] = {}
    for parameter, node in zip(parameters, call.args, strict=False):
        if isinstance(node, ast.Starred):
            raise _NotACall
        arguments[parameter] = _python_value(node, variables)
    for keyword in call.keywords:
        if keyword.arg is None or keyword.arg in arguments:
            raise _NotACall
        arguments[keyword.arg] = _python_value(keyword.value, variables)
    return _make_tool_call(call.func.id, arguments)


def _python_code_calls(
    code: str, tool_parameters: Mapping[str, Sequence[str]]
) -> list[dict[str, Any]] | None:
    """Appels d'outils de `code` s'il n'est fait que d'appels d'outils connus (résultat
    éventuellement affecté) et d'affectations de littéraux, sinon None. Le code n'est
    jamais exécuté : il est seulement lu par `ast`."""
    try:
        module = ast.parse(code)
    except (SyntaxError, ValueError, MemoryError, RecursionError):
        return None
    variables: dict[str, Any] = {}
    calls = []
    try:
        for statement in module.body:
            if isinstance(statement, ast.Expr) and isinstance(
                statement.value, ast.Call
            ):
                calls.append(_python_call(statement.value, tool_parameters, variables))
                continue
            if not (
                isinstance(statement, ast.Assign)
                and len(statement.targets) == 1
                and isinstance(statement.targets[0], ast.Name)
            ):
                return None
            name = statement.targets[0].id
            if isinstance(statement.value, ast.Call):
                calls.append(_python_call(statement.value, tool_parameters, variables))
                # Le résultat d'un outil n'est pas connu : la variable n'est plus utilisable.
                variables.pop(name, None)
            else:
                variables[name] = _python_value(statement.value, variables)
    except _NotACall:
        return None
    return calls or None


def parse_python_tool_calls(
    text: str, tool_parameters: Mapping[str, Sequence[str]]
) -> list[dict[str, Any]] | None:
    """Reconnaît des appels d'outils écrits en pseudo-code Python (`write_file("a", "b")`),
    la forme de `mistral` quand il a nos six outils (ADR 0023).

    Le message entier, ou chaque bloc de code sans langage ou en Python, doit n'être fait
    que d'appels d'outils connus dont les arguments sont des littéraux ou des variables
    affectées plus haut à des littéraux. Les blocs qui ne le sont pas sont ignorés ; les
    arguments positionnels suivent l'ordre de `tool_parameters`. Cette lecture accepte la
    prose autour des blocs : elle n'est activée que pour les modèles qui en ont besoin."""
    calls = _python_code_calls(text, tool_parameters)
    if calls is not None:
        return calls
    calls = []
    for language, code in _CODE_FENCE.findall(text):
        if language.lower() not in _PYTHON_FENCE_LANGUAGES:
            continue
        calls.extend(_python_code_calls(code, tool_parameters) or [])
    return calls or None


def _parse_json_fences(
    content: str, tool_names: Collection[str]
) -> list[dict[str, Any]] | None:
    blocks = _JSON_FENCE.findall(content)
    if not blocks:
        return None
    calls = []
    for block in blocks:
        block_calls = parse_tool_calls(block, tool_names)
        if block_calls is None:
            return None
        calls.extend(block_calls)
    return calls


def normalize_text_tool_call(
    response: BaseMessage,
    tool_names: Collection[str],
    *,
    python_tool_parameters: Mapping[str, Sequence[str]] | None = None,
) -> BaseMessage | MalformedToolCall:
    """Convertit un appel d'outil écrit dans le texte (JSON brut, bloc ```json ou balises
    <tool_call>) en vrai tool call ; sinon renvoie la réponse inchangée.

    Une balise `<tool_call>` illisible donne un `MalformedToolCall` : le texte brut ne
    doit pas devenir la réponse finale. Un JSON invalide hors balise reste du texte.
    `python_tool_parameters` (paramètres de chaque outil, dans l'ordre) active en dernier
    recours la lecture du pseudo-code Python (`parse_python_tool_calls`)."""
    if not isinstance(response, AIMessage) or response.tool_calls:
        return response
    if not isinstance(response.content, str):
        return response
    content = response.content
    truncated = response.response_metadata.get("done_reason") == "length"
    calls = _parse_tagged_tool_calls(content, truncated=truncated)
    if isinstance(calls, MalformedToolCall):
        return calls
    if calls is None:
        calls = parse_tool_calls(content, tool_names)
    if calls is None:
        calls = parse_named_tool_calls(content, tool_names)
    if calls is None:
        calls = _parse_json_fences(content, tool_names)
    if calls is None and python_tool_parameters is not None:
        calls = parse_python_tool_calls(content, python_tool_parameters)
    if calls is None:
        return response

    return AIMessage(
        content="",
        tool_calls=calls,
        id=response.id,
        response_metadata=response.response_metadata,
        additional_kwargs=response.additional_kwargs,
        usage_metadata=response.usage_metadata,
    )
