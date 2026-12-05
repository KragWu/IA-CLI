"""Description matérielle de la machine pour le benchmark (ADR 0017).

Un score n'a de sens que sur la machine qui l'a produit : le processeur, la mémoire et
surtout la **carte graphique** expliquent l'essentiel des écarts de durée. Aucune
dépendance : on interroge les outils du système (`nvidia-smi`, PowerShell, `lspci`,
`system_profiler`) et on analyse leur sortie avec des fonctions pures.

Trois réponses sont possibles pour la carte graphique, et elles ne se confondent pas :
une liste de cartes, une liste vide (détection faite, **aucune** carte) ou une méthode de
détection None (on **ne sait pas**)."""

import json
import os
import platform
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

Gpu = dict[str, object]
CommandRunner = Callable[[Sequence[str]], str | None]

MIB = 1024**2
# `AdapterRAM` (Windows) est un entier 32 bits : au-delà de 4 Go la valeur est plafonnée.
_ADAPTER_RAM_CEILING = 2**32 - MIB
_DISPLAY_CLASSES = ("VGA compatible controller", "3D controller", "Display controller")


def run_command(command: Sequence[str]) -> str | None:
    """Sortie standard de la commande, ou None si elle est absente ou échoue."""
    try:
        completed = subprocess.run(
            list(command), capture_output=True, timeout=15, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.decode("utf-8", errors="replace")


def parse_nvidia_smi(text: str) -> list[Gpu]:
    """`nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits`."""
    gpus: list[Gpu] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        name, _, memory = line.rpartition(",")
        if not name:
            name, memory = memory, ""
        megabytes = memory.strip()
        gpus.append(
            {
                "name": name.strip(),
                "memory_bytes": int(megabytes) * MIB if megabytes.isdigit() else None,
            }
        )
    return gpus


def parse_windows_video_controllers(text: str) -> list[Gpu]:
    """`Get-CimInstance Win32_VideoController | ConvertTo-Json` : un objet seul ou une
    liste. Les adaptateurs virtuels de Microsoft (affichage de base, bureau à distance)
    ne sont pas des cartes graphiques."""
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return []
    controllers = payload if isinstance(payload, list) else [payload]
    gpus: list[Gpu] = []
    for controller in controllers:
        if not isinstance(controller, dict):
            continue
        name = controller.get("Name")
        if not isinstance(name, str) or not name.strip() or "Microsoft" in name:
            continue
        memory = controller.get("AdapterRAM")
        known = isinstance(memory, int) and 0 < memory < _ADAPTER_RAM_CEILING
        gpus.append({"name": name.strip(), "memory_bytes": memory if known else None})
    return gpus


def parse_lspci(text: str) -> list[Gpu]:
    """`lspci` : seules les lignes des contrôleurs d'affichage."""
    gpus: list[Gpu] = []
    for line in text.splitlines():
        _slot, _, rest = line.partition(" ")
        device_class, _, name = rest.partition(": ")
        if device_class in _DISPLAY_CLASSES and name.strip():
            gpus.append({"name": name.strip(), "memory_bytes": None})
    return gpus


def parse_system_profiler(text: str) -> list[Gpu]:
    """`system_profiler SPDisplaysDataType -json` (macOS). Sur Apple Silicon, la mémoire
    est partagée avec le processeur : elle n'a pas de taille propre."""
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return []
    displays = payload.get("SPDisplaysDataType") if isinstance(payload, dict) else None
    if not isinstance(displays, list):
        return []
    return [
        {"name": display["sppci_model"].strip(), "memory_bytes": None}
        for display in displays
        if isinstance(display, dict) and isinstance(display.get("sppci_model"), str)
    ]


_NVIDIA_SMI = (
    "nvidia-smi",
    "--query-gpu=name,memory.total",
    "--format=csv,noheader,nounits",
)
_SYSTEM_TOOLS: dict[str, tuple[str, tuple[str, ...], Callable[[str], list[Gpu]]]] = {
    "Windows": (
        "windows",
        (
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "Get-CimInstance Win32_VideoController | "
            "Select-Object Name,AdapterRAM | ConvertTo-Json -Compress",
        ),
        parse_windows_video_controllers,
    ),
    "Linux": ("lspci", ("lspci",), parse_lspci),
    "Darwin": (
        "macos",
        ("system_profiler", "SPDisplaysDataType", "-json"),
        parse_system_profiler,
    ),
}


def detect_gpus(
    system: str | None = None, *, run: CommandRunner | None = None
) -> tuple[list[Gpu], str | None]:
    """Cartes graphiques et méthodes de détection utilisées (None : on ne sait pas).

    `nvidia-smi` donne la mémoire exacte des cartes NVIDIA ; l'outil du système ajoute les
    autres cartes (intégrées, AMD, Intel, Apple)."""
    run = run or run_command
    system = system or platform.system()
    gpus: list[Gpu] = []
    methods: list[str] = []

    nvidia = run(_NVIDIA_SMI)
    if nvidia is not None:
        gpus.extend(parse_nvidia_smi(nvidia))
        methods.append("nvidia-smi")

    tool = _SYSTEM_TOOLS.get(system)
    if tool is not None:
        method, command, parse = tool
        output = run(command)
        if output is not None:
            known = {str(gpu["name"]).casefold() for gpu in gpus}
            gpus.extend(
                gpu for gpu in parse(output) if str(gpu["name"]).casefold() not in known
            )
            methods.append(method)
    return gpus, ", ".join(methods) or None


def parse_cpuinfo(text: str) -> str | None:
    """Nom du processeur dans `/proc/cpuinfo` (Linux)."""
    for line in text.splitlines():
        key, _, value = line.partition(":")
        if key.strip() == "model name" and value.strip():
            return value.strip()
    return None


def cpu_name() -> str | None:
    """Nom commercial du processeur (`platform.processor()` ne donne sous Windows qu'une
    famille et un modèle chiffrés)."""
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            ) as key:
                value, _kind = winreg.QueryValueEx(key, "ProcessorNameString")
            if isinstance(value, str) and value.strip():
                return value.strip()
        except OSError:
            pass
    elif sys.platform == "darwin":
        name = run_command(["sysctl", "-n", "machdep.cpu.brand_string"])
        if name and name.strip():
            return name.strip()
    else:
        try:
            name = parse_cpuinfo(Path("/proc/cpuinfo").read_text(encoding="utf-8"))
        except OSError:
            name = None
        if name:
            return name
    return platform.processor() or None


def parse_meminfo(text: str) -> int | None:
    """Mémoire disponible (`MemAvailable`) dans `/proc/meminfo` (Linux)."""
    for line in text.splitlines():
        key, _, value = line.partition(":")
        fields = value.split()
        if key == "MemAvailable" and fields and fields[0].isdigit():
            return int(fields[0]) * 1024
    return None


def _windows_memory() -> tuple[int, int] | None:
    """Mémoire vive totale et disponible selon `GlobalMemoryStatusEx`."""
    if sys.platform != "win32":
        return None
    import ctypes

    class _MemoryStatus(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    status = _MemoryStatus()
    status.dwLength = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return int(status.ullTotalPhys), int(status.ullAvailPhys)


def memory_bytes() -> int | None:
    """Mémoire vive totale, None si le système ne la donne pas."""
    if sys.platform == "win32":
        status = _windows_memory()
        return status[0] if status else None
    else:
        try:
            total = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
        except (ValueError, OSError):
            return None
        return total if total > 0 else None


def available_memory_bytes() -> int | None:
    """Mémoire vive disponible, None si le système ne la donne pas simplement (macOS)."""
    if sys.platform == "win32":
        status = _windows_memory()
        return status[1] if status else None
    else:
        try:
            return parse_meminfo(Path("/proc/meminfo").read_text(encoding="utf-8"))
        except OSError:
            return None
