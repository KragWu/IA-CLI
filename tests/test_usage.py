import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from iacli.services.usage import SessionUsage


def _record(usage, **metadata):
    message = AIMessage(content="ok", response_metadata=metadata)
    usage.on_llm_end(LLMResult(generations=[[ChatGeneration(message=message)]]))


@pytest.mark.parametrize("missing", [None, -1, False, "10"])
def test_partial_counts_are_identified_and_excluded(missing):
    usage = SessionUsage()
    _record(usage, prompt_eval_count=missing, eval_count=30, eval_duration=100)
    assert "aucune mesure" in usage.summary()

    _record(usage, prompt_eval_count=0, eval_count=5, eval_duration=2_000_000_000)
    assert "1/2" in usage.summary()
    assert usage.summary().splitlines()[-1].split() == ["0", "|", "5", "|", "2,50"]


@pytest.mark.parametrize("duration", [None, 0, -1])
def test_unknown_duration_keeps_counts_but_not_a_misleading_rate(duration):
    usage = SessionUsage()
    _record(usage, prompt_eval_count=2, eval_count=4, eval_duration=duration)
    _record(usage, prompt_eval_count=5, eval_count=6, eval_duration=1_000_000_000)
    assert usage.summary().splitlines()[-1].split() == [
        "7",
        "|",
        "10",
        "|",
        "indisponible",
    ]
