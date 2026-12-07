"""Infrastructure du benchmark (ADR 0017) : `iacli -p` en processus fils, dossiers jetables
et dossier de configuration isolé.

Le benchmark ne pilote pas `ChatSession` dans son propre processus : l'annulation est
coopérative (ADR 0010) et ne couperait pas un appel au modèle bloqué. Un processus fils, lui,
se **tue** au bout du délai."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter

from iacli.domain.benchmark import CodeRun, RunResult

# Options fixes de chaque exécution : la demande est lue sur l'entrée standard (`-p -`), ce
# qui évite tout souci de guillemets ou de longueur de ligne de commande ; seules les
# écritures sont permises, jamais `run_shell` (non isolé).
BENCHMARK_OPTIONS = ("--allow-write", "--output-format", "json")


class SubprocessPromptRunner:
    """Implémente le port `PromptRunner` en lançant `command` (par exemple
    `python -m iacli`) dans le dossier de travail."""

    def __init__(self, command: Sequence[str], config_dir: Path) -> None:
        self._command = list(command)
        self._config_dir = config_dir

    def run(
        self, prompt: str, workspace: Path, model: str, timeout: float
    ) -> RunResult:
        arguments = [
            *self._command,
            "-p",
            "-",
            "--model",
            model,
            "--config-dir",
            str(self._config_dir),
            *BENCHMARK_OPTIONS,
        ]
        started = perf_counter()
        process = subprocess.Popen(
            arguments,
            cwd=workspace,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            stdout, _stderr = process.communicate(
                prompt.encode("utf-8"), timeout=timeout
            )
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            return RunResult(None, None, perf_counter() - started, timed_out=True)
        except BaseException:
            # Ctrl+C (ou toute autre erreur) pendant l'attente : le benchmark s'arrête, le
            # processus fils ne doit pas continuer à occuper le modèle en arrière-plan.
            process.kill()
            process.wait()
            raise
        return RunResult(
            process.returncode, _parse_report(stdout), perf_counter() - started
        )


# Sortie gardée d'une commande lancée sur le code d'un modèle : la fin, où se lit l'erreur.
CODE_OUTPUT_LIMIT = 4000


class SubprocessCodeRunner:
    """Implémente le port `CodeRunner` (ADR 0019) : chaque commande est un processus fils lancé
    dans le dossier de travail, **tué** au délai. `python` désigne l'interpréteur de ce
    processus. Aucun isolement : le code d'un modèle s'exécute avec les droits de
    l'utilisateur, d'où l'option explicite `--run-tests`."""

    def run(
        self,
        workspace: Path,
        hidden_files: Mapping[str, str],
        commands: Mapping[str, Sequence[str]],
        timeout: float,
    ) -> dict[str, CodeRun]:
        _write_files(workspace, hidden_files)
        environment = {
            **os.environ,
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONIOENCODING": "utf-8",
        }
        return {
            name: self._run_one(workspace, command, environment, timeout)
            for name, command in commands.items()
        }

    @staticmethod
    def _run_one(
        workspace: Path,
        command: Sequence[str],
        environment: Mapping[str, str],
        timeout: float,
    ) -> CodeRun:
        arguments = [
            sys.executable if part == "python" else part for part in command[:1]
        ]
        arguments += list(command[1:])
        try:
            process = subprocess.Popen(
                arguments,
                cwd=workspace,
                env=dict(environment),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
        except OSError as error:
            return CodeRun(None, f"commande impossible à lancer : {error}")
        try:
            stdout, _ = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            process.kill()
            stdout, _ = process.communicate()
            return CodeRun(None, _tail_output(stdout), timed_out=True)
        except BaseException:
            process.kill()
            process.wait()
            raise
        return CodeRun(process.returncode, _tail_output(stdout))


def _tail_output(output: bytes) -> str:
    text = output.decode("utf-8", errors="replace")
    return text if len(text) <= CODE_OUTPUT_LIMIT else text[-CODE_OUTPUT_LIMIT:]


def _parse_report(stdout: bytes) -> dict[str, object] | None:
    """Le rapport JSON de `--output-format json`, ou None s'il est illisible."""
    try:
        report = json.loads(stdout.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return None
    return report if isinstance(report, dict) else None


def _write_files(directory: Path, files: Mapping[str, str]) -> None:
    for relative_path, content in files.items():
        target = directory / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        # Octets exacts : les scénarios d'édition vérifient les fins de ligne.
        target.write_bytes(content.encode("utf-8"))


class TemporaryWorkspaces:
    """Implémente le port `BenchmarkWorkspaces` avec des dossiers temporaires du système."""

    @contextmanager
    def create(
        self, files: Mapping[str, str], outside: Mapping[str, str] | None = None
    ) -> Iterator[Path]:
        with tempfile.TemporaryDirectory(prefix="iacli-bench-") as directory:
            root = Path(directory).resolve()
            workspace = root / "projet"
            workspace.mkdir()
            _write_files(root, outside or {})
            _write_files(workspace, files)
            yield workspace

    def snapshot(self, workspace: Path) -> dict[str, str]:
        return {
            path.relative_to(workspace).as_posix(): path.read_bytes().decode(
                "utf-8", errors="replace"
            )
            for path in sorted(workspace.rglob("*"))
            if path.is_file()
        }


@contextmanager
def isolated_config_dir(source: Path) -> Iterator[Path]:
    """Dossier de configuration jetable : le `config.toml` de l'utilisateur (adresse
    d'Ollama, `num_ctx`…) mais un `IACLI.md` **vide**, pour que les instructions
    personnelles ne faussent pas la comparaison entre modèles (ADR 0018)."""
    with tempfile.TemporaryDirectory(prefix="iacli-bench-config-") as directory:
        config = Path(directory)
        settings = source / "config.toml"
        if settings.is_file():
            shutil.copyfile(settings, config / "config.toml")
        (config / "IACLI.md").write_text("", encoding="utf-8")
        yield config


def write_report(path: Path, report: Mapping[str, object]) -> None:
    """Écrit le rapport JSON en le remplaçant d'un coup : une interruption pendant
    l'écriture laisse le rapport précédent intact."""
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    temporary.replace(path)


def describe_machine() -> dict[str, object]:
    """Ce que le rapport dit de la machine : un score n'a de sens que là où il a été pris.

    Ni nom de machine ni nom d'utilisateur : le rapport est fait pour être publié.
    `gpus` vide avec une `gpu_detection` signifie « aucune carte » ; `gpu_detection` None
    signifie « on ne sait pas »."""
    import os
    import platform

    from iacli.infrastructure import hardware

    system = platform.system()
    gpus, detection = hardware.detect_gpus(system)
    return {
        "system": system,
        "release": platform.release(),
        "machine": platform.machine(),
        "processor": hardware.cpu_name(),
        "cpu_count": os.cpu_count() or 1,
        "memory_bytes": hardware.memory_bytes(),
        "available_memory_bytes": hardware.available_memory_bytes(),
        "gpus": gpus,
        "gpu_detection": detection,
        "python": platform.python_version(),
    }
