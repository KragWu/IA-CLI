"""Ce que le benchmark dit de l'environnement (ADR 0017) : version d'Ollama, taille et
quantification de chaque modèle, et surtout la part du modèle chargée sur la carte
graphique, sans laquelle deux machines ne se comparent pas."""

import json

import pytest

from iacli.adapters.bench_presenter import BenchPresenter
from iacli.domain.benchmark import describe_placement
from iacli.domain.models import ModelInfo
from iacli.infrastructure.ollama import OllamaClient
from iacli.services.benchmark import build_report, model_details, ollama_version

GIB = 1024**3


@pytest.mark.parametrize(
    ("size", "size_vram", "expected"),
    [
        (5 * GIB, 0, "100 % CPU"),
        (5 * GIB, 5 * GIB, "100 % GPU"),
        (1000, 380, "62 % CPU / 38 % GPU"),
        (None, 0, None),
        (0, 0, None),
        (1000, None, None),
    ],
)
def test_the_placement_reads_like_ollama_ps(size, size_vram, expected):
    assert describe_placement(size, size_vram) == expected


# --- Client Ollama ------------------------------------------------------------------


def _client(fake_urlopen):
    return OllamaClient(base_url="http://ollama.test:11434", urlopen=fake_urlopen)


def test_the_client_reads_the_ollama_version(fake_urlopen):
    fake_urlopen.add_response(
        "http://ollama.test:11434/api/version", b'{"version":"0.40.19"}'
    )
    fake_urlopen.add_response("http://ollama.test:11434/api/version", b"{}")

    assert _client(fake_urlopen).version() == "0.40.19"
    with pytest.raises(ValueError):
        _client(fake_urlopen).version()


def test_the_client_lists_the_running_models(fake_urlopen):
    running = {"name": "qwen3:8b", "size": 6 * GIB, "size_vram": 0}
    fake_urlopen.add_response(
        "http://ollama.test:11434/api/ps", json.dumps({"models": [running]}).encode()
    )

    assert _client(fake_urlopen).running_models() == [running]


def test_model_info_reads_the_size_and_the_quantization(fake_urlopen):
    fake_urlopen.add_response(
        "http://ollama.test:11434/api/show",
        b'{"details":{"parameter_size":"8.2B","quantization_level":"Q4_K_M"}}',
    )

    info = _client(fake_urlopen).model_info("qwen3:8b")

    assert info.parameter_size == "8.2B"
    assert info.quantization == "Q4_K_M"


# --- Service --------------------------------------------------------------------------


class FakeGateway:
    def __init__(self, *, running=(), info=None, error=None, version="0.40.19"):
        self._running = list(running)
        self._info = info or ModelInfo()
        self._error = error
        self._version = version

    def _check(self):
        if self._error is not None:
            raise self._error

    def version(self):
        self._check()
        return self._version

    def running_models(self):
        self._check()
        return self._running

    def model_info(self, model):
        self._check()
        return self._info


def test_model_details_say_where_the_model_was_loaded():
    gateway = FakeGateway(
        running=[
            {"name": "autre:1b", "size": 1, "size_vram": 1},
            {
                "name": "qwen2.5-coder:7b",
                "size": 5069917388,
                "size_vram": 0,
                "context_length": 8000,
            },
        ],
        info=ModelInfo(parameter_size="7.6B", quantization="Q4_K_M"),
    )

    assert model_details(gateway, "qwen2.5-coder:7b") == {
        "parameter_size": "7.6B",
        "quantization": "Q4_K_M",
        "size_bytes": 5069917388,
        "vram_bytes": 0,
        "placement": "100 % CPU",
        "context_length": 8000,
    }


def test_an_unloaded_model_has_an_unknown_placement():
    details = model_details(FakeGateway(), "qwen3:8b")

    assert details["placement"] is None
    assert details["size_bytes"] is None


@pytest.mark.parametrize("error", [OSError("injoignable"), ValueError("invalide")])
def test_details_never_stop_the_benchmark(error):
    # Après une heure de mesures, Ollama arrêté ne doit pas faire perdre le rapport.
    gateway = FakeGateway(error=error)

    assert set(model_details(gateway, "qwen3:8b").values()) == {None}
    assert ollama_version(gateway) is None


def test_the_report_carries_the_ollama_version_and_the_model_details():
    report = build_report(
        {"qwen3:8b": []},
        repeat=3,
        timeout=600.0,
        settings={},
        machine={},
        version="0.1.0",
        date="2026-11-30T10:00:00",
        ollama="0.40.19",
        model_details={"qwen3:8b": {"placement": "100 % CPU"}},
    )

    assert report["ollama"] == "0.40.19"
    assert report["models"][0]["details"] == {"placement": "100 % CPU"}


# --- Affichage --------------------------------------------------------------------------


def _lines(action):
    lines = []
    action(BenchPresenter(lines.append))
    return "\n".join(lines)


def _machine(gpus, detection="windows"):
    return {
        "processor": "AMD Ryzen 7 PRO 4750U with Radeon Graphics",
        "cpu_count": 16,
        "memory_bytes": 32 * GIB,
        "gpus": gpus,
        "gpu_detection": detection,
    }


def test_the_machine_is_shown_with_its_graphics_card():
    gpu = {"name": "AMD Radeon(TM) Pro Graphics", "memory_bytes": 2 * GIB}

    text = _lines(lambda presenter: presenter.show_machine(_machine([gpu]), "0.40.19"))

    assert "AMD Ryzen 7 PRO 4750U" in text
    assert "16 cœurs logiques" in text
    assert "32,0 Go" in text
    assert "AMD Radeon(TM) Pro Graphics (2,0 Go)" in text
    assert "Ollama 0.40.19" in text


@pytest.mark.parametrize(
    ("detection", "expected"),
    [("windows", "aucune détectée"), (None, "non détectée")],
)
def test_no_graphics_card_and_unknown_are_told_apart(detection, expected):
    text = _lines(
        lambda presenter: presenter.show_machine(_machine([], detection), None)
    )

    assert f"carte graphique : {expected}" in text


def test_the_model_details_are_shown_after_its_runs():
    details = {
        "parameter_size": "7.6B",
        "quantization": "Q4_K_M",
        "size_bytes": 5 * GIB,
        "placement": "100 % CPU",
    }

    text = _lines(lambda presenter: presenter.show_model_details("coder:7b", details))

    assert "coder:7b" in text
    assert "7.6B" in text
    assert "Q4_K_M" in text
    assert "100 % CPU" in text
    assert "5,0 Go" in text


def test_an_unknown_placement_is_explained():
    text = _lines(
        lambda presenter: presenter.show_model_details("m", {"placement": None})
    )

    assert "inconnu" in text
