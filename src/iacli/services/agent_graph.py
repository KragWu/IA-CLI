"""Orchestration LangGraph d'un agent qui appelle des outils (modèle et outils injectés)."""

from collections.abc import Callable, Sequence
from time import perf_counter
from typing import Annotated, Any, TypedDict

from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    BaseMessage,
    ToolMessage,
    message_chunk_to_message,
)
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from iacli.services.tool_call_parser import (
    MalformedToolCall,
    make_tool_call_feedback,
    normalize_text_tool_call,
    truncated_series_message,
)


class AgentState(TypedDict, total=False):
    """État partagé par les nœuds du graphe.

    `messages` : historique (les nouveaux messages sont ajoutés, pas remplacés) ;
    `tool_iterations` : exécutions d'outils déjà faites pendant ce tour ;
    `evaluation` : résultat de l'évaluateur ; `error` : exception qui arrête le tour (levée par l'évaluateur) ;
    `malformed_streak` : appels d'outil illisibles consécutifs (0 si le dernier
    appel du modèle était lisible) ; le modèle doit alors corriger son appel ;
    `malformed_truncated` : tous les appels illisibles de la série ont été coupés par
    la limite de tokens."""

    messages: Annotated[list[AnyMessage], add_messages]
    tool_iterations: int
    evaluation: object
    error: Exception
    malformed_streak: int
    malformed_truncated: bool


Evaluator = Callable[[AgentState], object]
AgentTimingCallback = Callable[[float], None]


def format_tool_error(error: Exception) -> str:
    """Texte d'erreur renvoyé au modèle pour qu'il puisse corriger son appel.

    L'entrée standard fermée n'est pas une erreur de l'appel : elle est relancée
    pour arrêter le tour, sinon le modèle réessaierait en boucle."""
    if isinstance(error, EOFError):
        raise error
    return f"Erreur de l'outil : {error}"


class MaxToolIterationsError(RuntimeError):
    """Levée quand le modèle demande encore un outil alors que la limite d'exécutions est atteinte."""


class EmptyAnswerError(RuntimeError):
    """Levée quand un modèle « thinking » s'arrête après sa réflexion, sans rien répondre."""


class MalformedToolCallsError(RuntimeError):
    """Levée quand le modèle n'arrive pas à corriger ses appels d'outil illisibles."""


def build_control_graph(
    model: Any,
    tools: Sequence[BaseTool],
    evaluator: Evaluator,
    *,
    max_iterations: int = 25,
    max_malformed_retries: int = 3,
    on_agent_timing: AgentTimingCallback | None = None,
    on_thinking: Callable[[str], None] | None = None,
    on_thinking_end: Callable[[], None] | None = None,
    python_tool_calls: bool = False,
    tool_refusal: Callable[[str], str | None] | None = None,
):
    """Construit un graphe qui alterne entre le modèle (nœud `agent`) et ses outils (nœud `action`).

    `model` doit fournir `bind_tools` et `invoke`. Quand le modèle répond sans appel
    d'outil, le nœud `evaluator` appelle `evaluator(state)` : une exception de sa part
    fait échouer le tour. Au-delà de `max_iterations` exécutions d'outils, la
    demande suivante d'outil arrête le tour avec `MaxToolIterationsError`. Un appel
    d'outil illisible est renvoyé au modèle pour correction, sans compter parmi les
    exécutions ; après `max_malformed_retries` réessais consécutifs, le tour s'arrête
    avec `MalformedToolCallsError`.
    `on_agent_timing` reçoit la durée (en secondes) de chaque appel au modèle.

    Un modèle créé avec `reasoning=True` (capacité `thinking`, ADR 0020) est appelé en
    streaming : sa réflexion est transmise morceau par morceau à `on_thinking`, puis
    `on_thinking_end` ferme le bloc. Elle n'est pas conservée dans les messages.

    `python_tool_calls` : lire aussi les appels écrits en pseudo-code Python, forme
    propre à certains modèles (ADR 0023) ; désactivé par défaut.

    `tool_refusal(nom)` est interrogé avant chaque exécution d'outil : un message non nul
    remplace l'exécution et il est renvoyé au modèle (modes d'exécution, ADR 0025).
    """
    if max_iterations < 1:
        raise ValueError("max_iterations doit être supérieur ou égal à 1.")
    if max_malformed_retries < 1:
        raise ValueError("max_malformed_retries doit être supérieur ou égal à 1.")

    agent_model = model.bind_tools(tools)
    tool_names = {tool.name for tool in tools}

    def guard_tool_call(request: Any, execute: Callable[[Any], Any]) -> Any:
        call = request.tool_call
        refusal = (
            tool_refusal(call["name"])
            if tool_refusal is not None and call["name"] in tool_names
            else None
        )
        if refusal is None:
            return execute(request)
        return ToolMessage(
            content=refusal,
            name=call["name"],
            tool_call_id=call["id"],
            status="error",
        )

    action_node = ToolNode(
        tools, handle_tool_errors=format_tool_error, wrap_tool_call=guard_tool_call
    )
    python_tool_parameters = (
        {tool.name: list(tool.args) for tool in tools} if python_tool_calls else None
    )

    streams_thinking = (
        on_thinking is not None and getattr(model, "reasoning", None) is True
    )

    def stream_call(messages: list[AnyMessage]) -> tuple[BaseMessage, bool]:
        """Réponse reconstituée du flux, et vrai si le modèle a réfléchi."""
        total: Any = None
        thought = thinking_open = False

        def close_thinking() -> None:
            nonlocal thinking_open
            if thinking_open and on_thinking_end is not None:
                on_thinking_end()
            thinking_open = False

        try:
            for chunk in agent_model.stream(messages):
                total = chunk if total is None else total + chunk
                delta = chunk.additional_kwargs.get("reasoning_content")
                if delta and on_thinking is not None:
                    thought = thinking_open = True
                    on_thinking(delta)
                if chunk.content or getattr(chunk, "tool_call_chunks", None):
                    close_thinking()
        finally:
            close_thinking()
        if total is None:
            raise RuntimeError("Le modèle n'a rien renvoyé.")
        message = message_chunk_to_message(total)
        # La réflexion a été montrée ; la rejouer au modèle remplirait le contexte.
        kwargs = {
            key: value
            for key, value in message.additional_kwargs.items()
            if key != "reasoning_content"
        }
        return message.model_copy(update={"additional_kwargs": kwargs}), thought

    def agent(state: AgentState) -> dict[str, Any]:
        started = perf_counter()
        thought = False
        try:
            raw_response: BaseMessage
            if streams_thinking:
                raw_response, thought = stream_call(state["messages"])
            else:
                raw_response = agent_model.invoke(state["messages"])
        finally:
            if on_agent_timing is not None:
                on_agent_timing(perf_counter() - started)
        response = normalize_text_tool_call(
            raw_response, tool_names, python_tool_parameters=python_tool_parameters
        )
        iterations = state.get("tool_iterations", 0)

        if isinstance(response, MalformedToolCall):
            # Le modèle voit son appel raté et l'erreur, puis réessaie (borné par
            # `max_malformed_retries` pour ne pas boucler indéfiniment).
            streak = state.get("malformed_streak", 0) + 1
            all_truncated = response.truncated and (
                streak == 1 or state.get("malformed_truncated", False)
            )
            updates: dict[str, Any] = {
                "messages": [raw_response, make_tool_call_feedback(response.error)],
                "tool_iterations": iterations,
                "malformed_streak": streak,
                "malformed_truncated": all_truncated,
            }
            if streak > max_malformed_retries:
                updates["error"] = MalformedToolCallsError(
                    truncated_series_message(streak)
                    if all_truncated
                    else f"Le modèle a produit {streak} appels d'outil illisibles de suite."
                )
            return updates

        updates = {
            "messages": [response],
            "tool_iterations": iterations,
            "malformed_streak": 0,
            "malformed_truncated": False,
        }
        if (
            thought
            and isinstance(response, AIMessage)
            and not response.tool_calls
            and not response.content
        ):
            updates["error"] = EmptyAnswerError(
                "Le modèle n'a pas formulé de réponse : il s'est arrêté après sa "
                "réflexion, affichée ci-dessus."
            )
        if (
            isinstance(response, AIMessage)
            and response.tool_calls
            and iterations >= max_iterations
        ):
            updates["error"] = MaxToolIterationsError(
                f"Limite de {max_iterations} exécutions d'outils atteinte."
            )
        return updates

    def route_after_agent(state: AgentState) -> str:
        """Aiguillage : vers les outils si le modèle en demande (et que la limite n'est pas dépassée), sinon vers l'évaluateur."""
        if state.get("error"):
            return "evaluator"
        if state.get("malformed_streak"):
            return "agent"
        last_message = state["messages"][-1]
        if isinstance(last_message, AIMessage) and last_message.tool_calls:
            return "action"
        return "evaluator"

    def action(state: AgentState) -> dict[str, Any]:
        result = action_node.invoke(state)
        return {
            **result,
            "tool_iterations": state.get("tool_iterations", 0) + 1,
        }

    def evaluate(state: AgentState) -> dict[str, Any]:
        if error := state.get("error"):
            raise error
        return {"evaluation": evaluator(state)}

    graph = StateGraph(AgentState)
    graph.add_node("agent", agent)
    graph.add_node("action", action)
    graph.add_node("evaluator", evaluate)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges(
        "agent",
        route_after_agent,
        {"action": "action", "agent": "agent", "evaluator": "evaluator"},
    )
    graph.add_edge("action", "agent")
    graph.add_edge("evaluator", END)
    return graph.compile()
