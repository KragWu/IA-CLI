"""Mémoire et interruptions du benchmark (ADR 0017).

Mesure interrompue du 2026-12-05 : Ollama gardait le modèle précédent en mémoire, deux
modèles occupaient 12,2 Go sur 13,7, le benchmark a été tué et le rapport, écrit à la fin
seulement, perdu."""

import json

import pytest

from iacli.adapters.bench_presenter import BenchPresenter
from iacli.infrastructure import benchmark_runner, hardware
from iacli.infrastructure.ollama import OllamaClient
from iacli.services.benchmark import (
    build_report,
    model_sizes,
    models_short_of_memory,
    release_model,
)

GIB = 1024**3
URL = "http://ollama.test:11434"


def _client(fake_urlopen):
    return OllamaClient(base_url=URL, urlopen=fake_urlopen)


def test_the_client_unloads_a_model_with_a_zero_keep_alive(fake_urlopen):
    fake_urlopen.add_response(f"{URL}/api/generate", b'{"done_reason":"unload"}')

    _client(fake_urlopen).unload_model("qwen3:8b")

    request = fake_urlopen.requests[0][0]
    assert request.get_method() == "POST"
    assert json.loads(request.data) == {
        "model": "qwen3:8b",
        "keep_alive": 0,
        "stream": False,
    }


def test_the_client_gives_the_size_of_each_installed_model(fake_urlopen):
    body = {"models": [{"name": "a:1b", "size": 5}, {"name": "b:1b"}]}
    fake_urlopen.add_response(f"{URL}/api/tags", json.dumps(body).encode())

    assert _client(fake_urlopen).model_sizes() == {"a:1b": 5}


class FakeGateway:
    def __init__(self, loaded=(), error=None, sizes=None):
        self.loaded = list(loaded)
        self.unloaded = []
        self._error = error
        self._sizes = sizes or {}

    def running_models(self):
        if self._error is not None:
            raise self._error
        return [{"name": name} for name in self.loaded]

    def unload_model(self, model):
        self.unloaded.append(model)
        self.loaded.remove(model)

    def model_sizes(self):
        if self._error is not None:
            raise self._error
        return self._sizes


def test_a_loaded_model_is_released():
    gateway = FakeGateway(loaded=["qwen3:8b", "autre:1b"])

    assert release_model(gateway, "qwen3:8b") is True
    assert gateway.unloaded == ["qwen3:8b"], "les autres modèles ne sont pas touchés"


def test_a_model_that_is_not_loaded_is_left_alone():
    # Demander à Ollama de décharger un modèle absent pourrait le charger pour rien.
    gateway = FakeGateway()

    assert release_model(gateway, "qwen3:8b") is True
    assert gateway.unloaded == []


@pytest.mark.parametrize("error", [OSError("injoignable"), ValueError("invalide")])
def test_a_failed_release_is_reported_not_raised(error):
    assert release_model(FakeGateway(error=error), "qwen3:8b") is False
    assert model_sizes(FakeGateway(error=error)) == {}


def test_models_that_may_not_fit_in_free_memory_are_listed():
    sizes = {"petit": 2 * GIB, "gros": 5 * GIB}

    short = models_short_of_memory(sizes, ["petit", "gros", "inconnu"], 5 * GIB)

    # Chargé, un modèle prend plus que son fichier : contexte et tampons de calcul.
    assert short == [("gros", int(5 * GIB * 1.3))]


def test_unknown_free_memory_gives_no_warning():
    assert models_short_of_memory({"gros": 50 * GIB}, ["gros"], None) == []


def test_the_report_says_whether_the_benchmark_went_to_the_end():
    def report(**extra):
        return build_report(
            {},
            repeat=1,
            timeout=1.0,
            settings={},
            machine={},
            version="0",
            date="d",
            **extra,
        )

    assert report()["complete"] is True
    assert report(complete=False)["complete"] is False


def test_the_report_is_replaced_in_one_step(tmp_path):
    path = tmp_path / "rapport.json"

    benchmark_runner.write_report(path, {"n": 1})
    benchmark_runner.write_report(path, {"n": 2, "texte": "réussi"})

    assert json.loads(path.read_text(encoding="utf-8")) == {"n": 2, "texte": "réussi"}
    assert list(tmp_path.iterdir()) == [path], "aucun fichier temporaire ne reste"


def test_meminfo_gives_the_available_memory():
    text = "MemTotal:       14000000 kB\nMemAvailable:    5000000 kB\n"

    assert hardware.parse_meminfo(text) == 5000000 * 1024
    assert hardware.parse_meminfo("MemTotal: 1 kB\n") is None


def test_this_machine_reports_a_plausible_free_memory():
    free = hardware.available_memory_bytes()
    total = hardware.memory_bytes()

    assert free is None or 0 < free <= total


def test_the_free_memory_is_shown_and_a_shortage_is_explained():
    lines = []
    presenter = BenchPresenter(lines.append)

    presenter.show_machine(
        {"memory_bytes": 14 * GIB, "available_memory_bytes": 5 * GIB}, None
    )
    presenter.warn_memory("qwen3:8b", 7 * GIB, 5 * GIB)
    presenter.release_failed("qwen3:8b")

    text = "\n".join(lines)
    assert "14,0 Go de mémoire (5,0 Go libres)" in text
    assert "qwen3:8b" in text
    assert "7,0 Go" in text
    assert "processeur" in text
    assert "ollama stop qwen3:8b" in text
