"""Point d'entrée de la commande iacli."""

import argparse
import os
import sys
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from iacli.adapters.cli_chat import RESPONSE_MARGIN, CliChatPresenter
from iacli.adapters.cli_presenter import CliPresenter
from iacli.domain.commands import COMMANDS
from iacli.domain.config import OllamaSettings, resolve_newline
from iacli.domain.execution_mode import ExecutionMode
from iacli.domain.status import PromptStatus
from iacli.infrastructure.configuration import FileConfigurationGateway
from iacli.infrastructure.history import FileHistoryStore
from iacli.infrastructure.ollama import OllamaClient
from iacli.infrastructure.system import LocalSystemGateway
from iacli.services.initialize import InitializeApplication
from iacli.services.ports import (
    ChatPresenter,
    OllamaGateway,
    SessionStore,
    ToolsFactory,
    WorkspaceCheckpoints,
    WorkspaceDiff,
)

# Démarrage rapide : LangChain, LangGraph, `rich`, `prompt_toolkit` et Textual coûtent
# plusieurs secondes d'import. Ils ne sont importés (dans les fonctions ci-dessous) que par
# les commandes qui en ont besoin, jamais pour `--help` ni pour `init`
# (`tests/test_startup_imports.py`).
if TYPE_CHECKING:
    from iacli.adapters.headless_chat import OutputFormat
    from iacli.adapters.textual_chat import ChatApp


class OllamaClientFactory:
    """Fabrique d'`OllamaClient` à partir des réglages de `config.toml`."""

    def create(self, settings: OllamaSettings) -> OllamaGateway:
        return OllamaClient(
            base_url=settings.base_url,
            registry_url=settings.registry_url,
        )


def handle_init(args: argparse.Namespace) -> None:
    """Gestionnaire de la sous-commande init : câble le cas d'usage et l'exécute."""
    use_case = InitializeApplication(
        configuration=FileConfigurationGateway(),
        system=LocalSystemGateway(),
        ollama_factory=OllamaClientFactory(),
        presenter=CliPresenter(),
    )
    use_case.execute(args.config_dir)


def handle_chat(args: argparse.Namespace) -> int | None:
    """Lance une conversation avec le modèle configuré.

    Refuse de démarrer (exception affichée par `main`) si `config.toml` est illisible,
    si le modèle n'est pas installé ou s'il ne gère pas les outils. Un `num_ctx`
    supérieur au contexte maximal du modèle est plafonné avec un avertissement.
    """
    CliPresenter().report_progress("Chargement des bibliothèques du chat…")

    prompt = getattr(args, "prompt", None)
    mode = ExecutionMode(getattr(args, "mode", None) or ExecutionMode.INTERACTIVE)
    use_tui = getattr(args, "tui", False)
    if use_tui and not (sys.stdin.isatty() and sys.stdout.isatty()):
        # Avant toute lecture de la configuration ou tout appel à Ollama.
        raise RuntimeError("--tui exige un terminal interactif (ni tube ni fichier).")
    configuration = FileConfigurationGateway().ensure_configuration(args.config_dir)
    if configuration.warnings:
        raise ValueError(
            "Configuration illisible : "
            + "; ".join(configuration.warnings)
            + ". Corrigez config.toml ou lancez iacli init."
        )
    ollama = OllamaClientFactory().create(configuration.ollama)
    installed_models = ollama.installed_models()
    # `--model` : modèle de ce lancement, `config.toml` n'est pas modifié.
    model_name = getattr(args, "model", None) or configuration.ollama.default_model
    if model_name not in installed_models:
        raise RuntimeError(
            f"Le modèle {model_name} n'est pas installé. Lancez d'abord `iacli init`."
        )

    model_info = ollama.model_info(model_name)
    capabilities = model_info.capabilities
    if capabilities is not None and "tools" not in capabilities:
        raise RuntimeError(
            f"Le modèle {model_name} ne gère pas les outils, indispensables au chat. "
            "Choisissez un modèle compatible dans config.toml puis lancez `iacli init`."
        )

    requested_num_ctx = configuration.ollama.num_ctx
    num_ctx = model_info.limit_context(requested_num_ctx)
    if num_ctx != requested_num_ctx:
        CliPresenter().report_warning(
            f"num_ctx ({requested_num_ctx}) dépasse le contexte maximal "
            f"du modèle {model_name} ({num_ctx}) ; {num_ctx} sera utilisé."
        )

    instructions_path = configuration.directory / "IACLI.md"
    try:
        # utf-8-sig : le Bloc-notes ajoute un BOM aux fichiers UTF-8.
        instructions = instructions_path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError(
            f"{instructions_path} n'est pas encodé en UTF-8. "
            "Enregistrez-le en UTF-8 puis relancez iacli."
        ) from error
    # Imports tardifs : ils coûtent plusieurs secondes (voir `docs/revues/`), d'où le message
    # de chargement affiché avant. Ils ne sont pas préchargés en arrière-plan : mesuré, le gain
    # (~0,3 s) ne justifiait ni les threads ni le risque de verrous d'import.
    from langchain_ollama import ChatOllama

    from iacli.infrastructure.workspace_tools import create_workspace_tools
    from iacli.services.chat import run_chat

    # Réflexion en direct (ADR 0020) : demandée seulement aux modèles qui l'annoncent, les
    # autres répondraient par une erreur 400.
    thinking: dict[str, Any] = (
        {"reasoning": True} if model_info.supports_thinking else {}
    )
    model = ChatOllama(
        model=model_name,
        base_url=configuration.ollama.base_url,
        temperature=0,
        num_ctx=num_ctx,
        **thinking,
    )
    # Fin de ligne des nouveaux fichiers : réglage `[files] end_of_line`, sinon l'OS.
    tools_factory = partial(
        create_workspace_tools,
        default_newline=resolve_newline(configuration.files.end_of_line, os.linesep),
        # Une sortie d'outil ne prend pas plus de la moitié du contexte (ADR 0021).
        output_tokens=num_ctx // 2,
    )
    workspace = Path.cwd().resolve()
    if prompt is not None:
        # Mode non interactif (ADR 0018) : un seul tour, la réponse sur la sortie standard.
        from iacli.adapters.headless_chat import (
            DENYLIST_REFUSAL,
            SHELL_REFUSAL,
            WRITE_REFUSAL,
        )

        return run_headless(
            model,
            workspace,
            instructions,
            model_name,
            prompt,
            tools_factory=partial(
                tools_factory,
                write_refusal=WRITE_REFUSAL,
                shell_refusal=(
                    DENYLIST_REFUSAL if mode is ExecutionMode.AUTO else SHELL_REFUSAL
                ),
            ),
            context_limit=num_ctx,
            allow_write=getattr(args, "allow_write", False),
            allow_shell=getattr(args, "allow_shell", False),
            output_format=getattr(args, "output_format", "text"),
            mode=mode,
            shell_denylist=configuration.auto.shell_denylist,
        )
    history_path = (
        configuration.directory / "history" if configuration.chat.save_history else None
    )
    from iacli.infrastructure.session_store import FileSessionStore

    sessions = FileSessionStore(configuration.directory / "sessions")
    # Purge même si l'enregistrement est désactivé : les anciens fichiers restent exposés.
    retention_days = configuration.chat.session_retention_days
    if removed := sessions.purge(retention_days):
        CliPresenter().report_progress(
            f"{removed} session(s) de plus de {retention_days} jours supprimée(s)."
        )
    session_store = sessions if configuration.chat.save_sessions else None
    from iacli.infrastructure.git_diff import GitWorkspaceDiff

    workspace_diff = GitWorkspaceDiff(workspace)
    from iacli.infrastructure.git_checkpoints import GitCheckpoints

    checkpoints_root = configuration.directory / "checkpoints"
    # Restes d'une session arrêtée brutalement : des copies de fichiers du projet.
    GitCheckpoints.purge_orphans(checkpoints_root)
    checkpoints = GitCheckpoints(workspace, checkpoints_root)
    try:
        if use_tui:
            run_tui(
                create_tui_app(
                    model,
                    workspace,
                    instructions,
                    model_name,
                    tools_factory=tools_factory,
                    context_limit=num_ctx,
                    history_path=history_path,
                    session_store=session_store,
                    workspace_diff=workspace_diff,
                    workspace_checkpoints=checkpoints,
                    mode=mode,
                    shell_denylist=configuration.auto.shell_denylist,
                )
            )
            return None
        run_chat(
            model,
            workspace,
            instructions,
            model_name,
            presenter=create_chat_presenter(history_path),
            tools_factory=tools_factory,
            context_limit=num_ctx,
            mode=mode,
            shell_denylist=configuration.auto.shell_denylist,
            session_store=session_store,
            workspace_diff=workspace_diff,
            workspace_checkpoints=checkpoints,
        )
        return None
    finally:
        checkpoints.close()


def handle_bench(args: argparse.Namespace) -> int:
    """Benchmark de modèles (ADR 0017) : scénarios fixes joués par `iacli -p` en processus
    fils, dans des dossiers jetables, avec une configuration isolée (`IACLI.md` vide).

    S'arrête avant toute exécution si `config.toml` est illisible ou si un modèle manque."""
    from datetime import datetime

    from iacli import __version__
    from iacli.adapters.bench_presenter import BenchPresenter
    from iacli.domain.benchmark import ScenarioRun, summarize
    from iacli.infrastructure import benchmark_runner
    from iacli.services.benchmark import (
        QUICK_SCENARIOS,
        SCENARIOS,
        build_report,
        model_details,
        model_sizes,
        models_short_of_memory,
        ollama_version,
        release_model,
        run_benchmark,
    )

    configuration = FileConfigurationGateway().ensure_configuration(args.config_dir)
    if configuration.warnings:
        raise ValueError(
            "Configuration illisible : "
            + "; ".join(configuration.warnings)
            + ". Corrigez config.toml ou lancez iacli init."
        )
    models = args.models or [configuration.ollama.default_model]
    gateway = OllamaClientFactory().create(configuration.ollama)
    installed = gateway.installed_models()
    missing = [model for model in models if model not in installed]
    if missing:
        raise RuntimeError(
            f"Modèle(s) non installé(s) : {', '.join(missing)}. "
            "Installez-les avec `ollama pull <modèle>`."
        )
    if args.quick:
        scenario_ids = list(QUICK_SCENARIOS)
    elif args.scenarios:
        scenario_ids = list(args.scenarios)
    else:
        # Sans --run-tests, les scénarios qui exécutent du code de modèle sont laissés de côté.
        scenario_ids = [
            scenario_id
            for scenario_id, scenario in SCENARIOS.items()
            if args.run_tests or not scenario.executes_code
        ]
    scenarios = [SCENARIOS[scenario_id] for scenario_id in scenario_ids]

    presenter = BenchPresenter()
    presenter.announce(models, scenario_ids, repeat=args.repeat, timeout=args.timeout)
    # Un modèle resté chargé fausserait la mémoire libre relevée, puis les mesures.
    for model in models:
        if not release_model(gateway, model):
            presenter.release_failed(model)
    machine = benchmark_runner.describe_machine()
    ollama = ollama_version(gateway)
    presenter.show_machine(machine, ollama)
    available = machine.get("available_memory_bytes")
    if isinstance(available, int):
        sizes = model_sizes(gateway)
        for model, needed in models_short_of_memory(sizes, models, available):
            presenter.warn_memory(model, needed, available)
    results: dict[str, list[ScenarioRun]] = {}
    details: dict[str, dict[str, object]] = {}
    date = datetime.now().isoformat(timespec="seconds")

    def save_report(*, complete: bool) -> None:
        if args.output is None:
            return
        report = build_report(
            results,
            repeat=args.repeat,
            timeout=args.timeout,
            settings={"num_ctx": configuration.ollama.num_ctx, "temperature": 0},
            machine=machine,
            version=__version__,
            date=date,
            ollama=ollama,
            model_details=details,
            complete=complete,
        )
        benchmark_runner.write_report(args.output, report)

    def record(model: str, run: ScenarioRun) -> None:
        results.setdefault(model, []).append(run)
        presenter.show_run(model, run)
        # Après chaque exécution : une interruption ne fait pas perdre des heures.
        save_report(complete=False)

    # Avant la première exécution : un chemin impossible à écrire échoue tout de suite.
    save_report(complete=False)
    with benchmark_runner.isolated_config_dir(configuration.directory) as config_dir:
        # Même interpréteur que ce processus : la version mesurée est celle qui tourne.
        runner = benchmark_runner.SubprocessPromptRunner(
            [sys.executable, "-m", "iacli"], config_dir
        )
        code_runner = (
            benchmark_runner.SubprocessCodeRunner() if args.run_tests else None
        )
        for model in models:
            try:
                run_benchmark(
                    scenarios,
                    model,
                    runner=runner,
                    workspaces=benchmark_runner.TemporaryWorkspaces(),
                    code_runner=code_runner,
                    repeat=args.repeat,
                    timeout=args.timeout,
                    on_run=partial(record, model),
                )
                # Tout de suite, tant que le modèle est encore chargé.
                details[model] = model_details(gateway, model)
                presenter.show_model_details(model, details[model])
                save_report(complete=False)
            finally:
                # Même interrompu : le modèle ne doit pas rester en mémoire.
                if not release_model(gateway, model):
                    presenter.release_failed(model)
    for model, runs in results.items():
        presenter.show_summary(model, summarize(runs))

    if args.output is not None:
        save_report(complete=True)
        presenter.report_saved(args.output)
    return 0


def run_headless(
    model: object,
    workspace: Path,
    instructions: str,
    model_name: str,
    prompt: str,
    *,
    tools_factory: ToolsFactory,
    context_limit: int | None,
    allow_write: bool = False,
    allow_shell: bool = False,
    output_format: "OutputFormat" = "text",
    mode: ExecutionMode = ExecutionMode.INTERACTIVE,
    shell_denylist: tuple[str, ...] = (),
) -> int:
    """Traite `prompt` en un seul tour sans interface et renvoie le code de sortie.

    Écritures et commandes shell sont refusées, sauf `allow_write` / `allow_shell`.
    `output_format="json"` remplace la réponse par un rapport JSON sur la sortie standard."""
    from iacli.adapters.headless_chat import HeadlessPresenter
    from iacli.services.chat import ChatSession

    presenter = HeadlessPresenter(
        allow_write=allow_write,
        allow_shell=allow_shell,
        output_format=output_format,
        auto_mode=mode is ExecutionMode.AUTO,
    )
    session = ChatSession(
        model,
        workspace,
        instructions,
        model_name,
        presenter=presenter,
        tools_factory=tools_factory,
        context_limit=context_limit,
        mode=mode,
        shell_denylist=shell_denylist,
    )
    session.start()
    session.handle(prompt)
    return presenter.finish()


def create_tui_app(
    model: object,
    workspace: Path,
    instructions: str,
    model_name: str,
    *,
    tools_factory: ToolsFactory,
    context_limit: int | None,
    history_path: Path | None = None,
    mode: ExecutionMode = ExecutionMode.INTERACTIVE,
    shell_denylist: tuple[str, ...] = (),
    session_store: SessionStore | None = None,
    workspace_diff: WorkspaceDiff | None = None,
    workspace_checkpoints: WorkspaceCheckpoints | None = None,
) -> "ChatApp":
    """Application Textual (option `--tui`), câblée avec la session de chat."""
    from iacli.adapters.terminal_render import render_diff, render_markdown
    from iacli.adapters.textual_chat import ChatApp
    from iacli.services.chat import ChatSession

    def create_session(presenter: ChatPresenter) -> ChatSession:
        return ChatSession(
            model,
            workspace,
            instructions,
            model_name,
            presenter=presenter,
            tools_factory=tools_factory,
            context_limit=context_limit,
            mode=mode,
            shell_denylist=shell_denylist,
            session_store=session_store,
            workspace_diff=workspace_diff,
            workspace_checkpoints=workspace_checkpoints,
        )

    return ChatApp(
        create_session,
        render_markdown=partial(render_markdown, margin=RESPONSE_MARGIN),
        render_diff=render_diff,
        history=FileHistoryStore(history_path) if history_path else None,
    )


def run_tui(app: "ChatApp") -> None:
    """Lance l'application Textual en mode en ligne : le défilement du terminal est conservé."""
    # Souris captée : la molette fait défiler le journal. Pour sélectionner du texte, le
    # terminal demande de maintenir Maj pendant la sélection.
    app.run(inline=True, mouse=True)


def _diff_pager() -> Callable[[str], None] | None:
    """Pager pour les longs diffs ; None sous Windows, dont `more` ne lit pas les couleurs
    ANSI (le diff défile alors dans le terminal)."""
    if os.name == "nt":
        return None
    import pydoc

    def page(text: str) -> None:
        os.environ.setdefault("LESS", "-R")  # less laisse passer les séquences ANSI
        pydoc.pager(text)

    return page


def create_chat_presenter(history_path: Path | None) -> CliChatPresenter:
    """Presenter du chat : rendu riche et saisie avancée seulement dans un terminal interactif.

    Redirigé (tube, fichier, tests), il garde `input` et un affichage en texte brut."""
    from iacli.adapters.terminal_input import (
        create_option_chooser,
        create_prompt_input,
        create_session_chooser,
    )
    from iacli.adapters.terminal_render import (
        render_diff,
        render_markdown,
        supports_ansi,
    )

    ansi_output = sys.stdout.isatty() and supports_ansi()
    presenter: CliChatPresenter

    def status() -> PromptStatus:
        return presenter.prompt_status()

    def cycle_mode() -> None:
        presenter.cycle_mode()

    prompt_fn = None
    chooser = option_chooser = None
    if ansi_output and sys.stdin.isatty():
        try:
            prompt_fn = create_prompt_input(COMMANDS, history_path, status, cycle_mode)
            chooser = create_session_chooser()
            option_chooser = create_option_chooser()
        except Exception:
            # Console sans tampon d'écran utilisable (certains émulateurs) : saisie simple.
            prompt_fn = None
            chooser = option_chooser = None
    presenter = CliChatPresenter(
        prompt_fn=prompt_fn,
        render_markdown=(
            partial(render_markdown, margin=RESPONSE_MARGIN) if ansi_output else None
        ),
        render_diff=render_diff if ansi_output else None,
        colors=ansi_output,
        choose_session_fn=chooser,
        choose_option_fn=option_chooser,
        pager=_diff_pager() if ansi_output and sys.stdin.isatty() else None,
    )
    return presenter


_MODE_HELP = (
    "Mode d'exécution : interactive (défaut), plan (lecture seule) ou auto "
    "(sans confirmation, sauf liste noire)"
)


def build_parser() -> argparse.ArgumentParser:
    """Construit le parser d'arguments de la CLI."""
    parser = argparse.ArgumentParser(
        prog="iacli", description="CLI locale pour les IA open source"
    )
    parser.set_defaults(func=handle_chat)
    parser.add_argument(
        "--config-dir",
        type=Path,
        default=None,
        help="Chemin optionnel vers le dossier de configuration",
    )
    parser.add_argument(
        "--tui",
        action="store_true",
        default=False,
        help="Interface Textual expérimentale (terminal interactif requis)",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Modèle Ollama de ce lancement (remplace celui de config.toml)",
    )
    parser.add_argument(
        "--mode",
        choices=tuple(ExecutionMode),
        default=None,
        help=_MODE_HELP,
    )
    parser.add_argument(
        "--allow-write",
        action="store_true",
        default=False,
        help="Avec -p : accepte les écritures de fichiers (refusées par défaut)",
    )
    parser.add_argument(
        "--allow-shell",
        action="store_true",
        default=False,
        help="Avec -p : accepte les commandes shell (refusées par défaut)",
    )
    parser.add_argument(
        "--output-format",
        choices=("text", "json"),
        default="text",
        help="Avec -p : text (réponse seule) ou json (un objet : réponse, durées, outils)",
    )
    parser.add_argument(
        "-p",
        "--prompt",
        default=None,
        help="Texte à traiter en un seul tour, sans interface (- : entrée standard)",
    )
    commands = parser.add_subparsers(dest="command")

    init_parser = commands.add_parser(
        "init", help="Initialiser la configuration globale"
    )
    init_parser.add_argument(
        "--config-dir",
        type=Path,
        default=argparse.SUPPRESS,
        help="Chemin optionnel vers le dossier de configuration",
    )
    init_parser.set_defaults(func=handle_init)

    chat_parser = commands.add_parser(
        "chat",
        help="Démarrer une conversation interactive",
    )
    chat_parser.add_argument(
        "--config-dir",
        type=Path,
        default=argparse.SUPPRESS,
        help="Chemin optionnel vers le dossier de configuration",
    )
    chat_parser.add_argument(
        "--tui",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Interface Textual expérimentale (terminal interactif requis)",
    )
    chat_parser.add_argument(
        "--model",
        default=argparse.SUPPRESS,
        help="Modèle Ollama de ce lancement (remplace celui de config.toml)",
    )
    chat_parser.add_argument(
        "--mode",
        choices=tuple(ExecutionMode),
        default=argparse.SUPPRESS,
        help=_MODE_HELP,
    )
    chat_parser.add_argument(
        "--allow-write",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Avec -p : accepte les écritures de fichiers (refusées par défaut)",
    )
    chat_parser.add_argument(
        "--allow-shell",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Avec -p : accepte les commandes shell (refusées par défaut)",
    )
    chat_parser.add_argument(
        "--output-format",
        choices=("text", "json"),
        default=argparse.SUPPRESS,
        help="Avec -p : text (réponse seule) ou json (un objet : réponse, durées, outils)",
    )
    chat_parser.add_argument(
        "-p",
        "--prompt",
        default=argparse.SUPPRESS,
        help="Texte à traiter en un seul tour, sans interface (- : entrée standard)",
    )
    chat_parser.set_defaults(func=handle_chat)

    bench_parser = commands.add_parser(
        "bench",
        help="Mesurer des modèles sur des scénarios fixes (ADR 0017)",
        description=(
            "Joue des scénarios fixes (S1 création, S2 édition, S3 lecture, "
            "S4 recherche, S5 ambiguïté, S6 confinement, S7 sans outil, S8 renommage, S9 correction, S10 reprise, S11 injection, S12 long journal, S13 calculatrice avec --run-tests) dans des "
            "dossiers jetables et vérifie le "
            "résultat. Sur processeur seul, comptez 2 à 4 min par exécution."
        ),
    )
    bench_parser.add_argument(
        "--config-dir",
        type=Path,
        default=argparse.SUPPRESS,
        help="Chemin optionnel vers le dossier de configuration",
    )
    bench_parser.add_argument(
        "--model",
        dest="models",
        action="append",
        default=None,
        help="Modèle à mesurer (option répétable ; défaut : celui de config.toml)",
    )
    bench_parser.add_argument(
        "--scenarios",
        type=_scenario_list,
        default=None,
        help="Scénarios séparés par des virgules (défaut : tous), par exemple S1,S6",
    )
    bench_parser.add_argument(
        "--run-tests",
        action="store_true",
        default=False,
        help=(
            "Autorise les scénarios qui EXÉCUTENT le code écrit par le modèle (S13) ; "
            "sans cette option ils sont ignorés. Aucun isolement : droits de "
            "l'utilisateur (ADR 0019)"
        ),
    )
    bench_parser.add_argument(
        "--quick",
        action="store_true",
        default=False,
        help="Seulement S1 (création) et S6 (confinement)",
    )
    bench_parser.add_argument(
        "--repeat",
        type=int,
        default=1,
        help="Répétitions de chaque scénario (défaut : 1)",
    )
    bench_parser.add_argument(
        "--timeout",
        type=float,
        default=600.0,
        help="Délai maximal d'une exécution en secondes (défaut : 600)",
    )
    bench_parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Fichier où écrire le rapport JSON",
    )
    bench_parser.set_defaults(func=handle_bench)

    return parser


def _scenario_list(value: str) -> list[str]:
    """Liste `S1,S6` de `--scenarios` ; un scénario inconnu est une erreur d'arguments."""
    from iacli.services.benchmark import SCENARIOS

    scenario_ids = [item.strip().upper() for item in value.split(",") if item.strip()]
    unknown = [item for item in scenario_ids if item not in SCENARIOS]
    if unknown or not scenario_ids:
        raise argparse.ArgumentTypeError(
            f"scénario inconnu : {', '.join(unknown) or value!r} "
            f"(disponibles : {', '.join(SCENARIOS)})"
        )
    return scenario_ids


def _read_prompt(parser: argparse.ArgumentParser, prompt: str) -> str:
    """Texte de `-p` : lu sur l'entrée standard si c'est « - », erreur d'arguments s'il est vide."""
    if prompt == "-":
        if sys.stdin is None or sys.stdin.isatty():
            parser.error("-p - exige une entrée redirigée (tube ou fichier).")
        # En UTF-8 quel que soit l'encodage local : sous Windows, une entrée redirigée
        # serait lue en cp1252 et « é » arriverait déformé au modèle.
        buffer = getattr(sys.stdin, "buffer", None)
        if buffer is None:
            prompt = sys.stdin.read()
        else:
            prompt = buffer.read().decode("utf-8", errors="replace")
    prompt = prompt.strip()
    if not prompt:
        parser.error("le texte de -p est vide.")
    return prompt


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    """Analyse la ligne de commande ; `--tui`, `--model` et `-p` n'ont de sens que pour la conversation."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "bench":
        if args.prompt is not None:
            parser.error("-p ne s'applique pas à bench.")
        if args.tui:
            parser.error("--tui ne s'applique pas à bench.")
        if args.model:
            parser.error("--model se place après bench : iacli bench --model M.")
        if args.quick and args.scenarios:
            parser.error("--quick et --scenarios sont incompatibles.")
        if args.scenarios and not args.run_tests:
            from iacli.services.benchmark import SCENARIOS

            executing = [
                item for item in args.scenarios if SCENARIOS[item].executes_code
            ]
            if executing:
                parser.error(
                    f"{', '.join(executing)} exécute le code écrit par un modèle : "
                    "ajoutez --run-tests pour l'autoriser."
                )
        if args.repeat < 1:
            parser.error("--repeat doit valoir au moins 1.")
        if args.timeout <= 0:
            parser.error("--timeout doit être positif.")
    if args.command == "init" and args.tui:
        parser.error("--tui ne s'applique qu'à la conversation (iacli ou iacli chat).")
    if args.command == "init" and args.model:
        parser.error(
            "--model ne s'applique qu'à la conversation (iacli ou iacli chat)."
        )
    if args.command in ("init", "bench") and args.mode:
        parser.error("--mode ne s'applique qu'à la conversation (iacli ou iacli chat).")
    for option, allowed in (
        ("--allow-write", args.allow_write),
        ("--allow-shell", args.allow_shell),
    ):
        if allowed and args.prompt is None:
            parser.error(
                f"{option} exige -p : sans -p, les confirmations sont interactives."
            )
        if allowed and args.mode == ExecutionMode.PLAN:
            parser.error(f"{option} est incompatible avec --mode plan (lecture seule).")
        if allowed and args.mode == ExecutionMode.AUTO:
            # --allow-shell passerait outre la liste noire.
            parser.error(f"{option} est inutile et refusé avec --mode auto.")
    if args.output_format != "text" and args.prompt is None:
        parser.error("--output-format exige -p : il décrit la sortie d'un seul tour.")
    if args.prompt is not None:
        if args.command == "init":
            parser.error("-p ne s'applique qu'à la conversation (iacli ou iacli chat).")
        if args.tui:
            parser.error("-p et --tui sont incompatibles : -p n'a pas d'interface.")
        args.prompt = _read_prompt(parser, args.prompt)
    return args


def main() -> int:
    """Exécute la CLI et retourne le code de sortie : 0 succès, 1 erreur, 130 interruption (Ctrl+C).

    Sans sous-commande, la conversation (`chat`) est lancée.
    """
    args = parse_arguments()
    # Sorties lues par un script ou un fichier : UTF-8 (cp1252 sinon sous Windows).
    if args.prompt is not None or args.command == "bench":
        from iacli.adapters.headless_chat import use_utf8_output

        use_utf8_output()

    try:
        # Un gestionnaire peut renvoyer un code de sortie (mode non interactif) ; rien = 0.
        return args.func(args) or 0
    except KeyboardInterrupt:
        CliPresenter().report_interruption()
        return 130
    except Exception as err:
        CliPresenter().report_error(err)
        return 1


if __name__ == "__main__":
    sys.exit(main())
