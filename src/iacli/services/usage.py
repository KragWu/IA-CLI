"""Consommation mesurée sur les réponses d'Ollama, sans conserver le texte."""

from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import ChatGeneration, LLMResult


def _counter(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


class SessionUsage(BaseCallbackHandler):
    """Un seul relevé par réponse terminée, y compris dans une boucle d'outils."""

    def __init__(self) -> None:
        self.calls = 0
        self.measured = 0
        self.inputs = 0
        self.outputs = 0
        self.duration_ns: int | None = 0

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        for group in response.generations:
            for generation in group:
                if not isinstance(generation, ChatGeneration):
                    continue
                self.calls += 1
                meta = generation.message.response_metadata
                prompt = _counter(meta.get("prompt_eval_count"))
                output = _counter(meta.get("eval_count"))
                if prompt is None or output is None:
                    continue
                self.measured += 1
                self.inputs += prompt
                self.outputs += output
                duration = _counter(meta.get("eval_duration"))
                if duration and self.duration_ns is not None:
                    self.duration_ns += duration
                else:
                    self.duration_ns = None

    def summary(self) -> str:
        if not self.measured:
            return "usage> aucune mesure disponible"
        rate = "indisponible"
        if self.duration_ns:
            rate = f"{self.outputs * 1_000_000_000 / self.duration_ns:.2f}".replace(
                ".", ","
            )
        return (
            f"usage> réponses mesurées : {self.measured}/{self.calls}\n"
            "Entrée (tokens) | Sortie (tokens) | Débit (tok/s)\n"
            f"{self.inputs:>15} | {self.outputs:>15} | {rate:>13}"
        )
