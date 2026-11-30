"""Description matérielle du benchmark (ADR 0017) : processeur, mémoire et cartes graphiques.

Les sorties des outils système (`nvidia-smi`, PowerShell, `lspci`, `system_profiler`) sont
analysées par des fonctions pures ; l'exécution des commandes est injectée."""

import json

import pytest

from iacli.infrastructure import hardware

MIB = 1024**2


def test_nvidia_smi_lists_each_card_with_its_memory():
    text = "NVIDIA GeForce RTX 3060, 12288\nNVIDIA RTX A2000, 6138\n"

    assert hardware.parse_nvidia_smi(text) == [
        {"name": "NVIDIA GeForce RTX 3060", "memory_bytes": 12288 * MIB},
        {"name": "NVIDIA RTX A2000", "memory_bytes": 6138 * MIB},
    ]


def test_nvidia_smi_memory_may_be_unavailable():
    assert hardware.parse_nvidia_smi("NVIDIA X, [N/A]\n\n") == [
        {"name": "NVIDIA X", "memory_bytes": None}
    ]


def test_windows_lists_a_single_controller():
    text = json.dumps(
        {"Name": "AMD Radeon(TM) Pro Graphics", "AdapterRAM": 2 * 1024**3}
    )

    assert hardware.parse_windows_video_controllers(text) == [
        {"name": "AMD Radeon(TM) Pro Graphics", "memory_bytes": 2 * 1024**3}
    ]


def test_windows_skips_virtual_adapters_and_capped_memory():
    # AdapterRAM est un entier 32 bits : au-delà de 4 Go, la valeur est plafonnée, donc
    # fausse ; mieux vaut « inconnue » qu'une mémoire inventée.
    text = json.dumps(
        [
            {"Name": "NVIDIA GeForce RTX 4090", "AdapterRAM": 4293918720},
            {"Name": "Microsoft Basic Display Adapter", "AdapterRAM": 0},
        ]
    )

    assert hardware.parse_windows_video_controllers(text) == [
        {"name": "NVIDIA GeForce RTX 4090", "memory_bytes": None}
    ]


@pytest.mark.parametrize("text", ["", "pas du JSON", "42"])
def test_windows_output_without_controller_gives_an_empty_list(text):
    assert hardware.parse_windows_video_controllers(text) == []


def test_lspci_keeps_only_display_devices():
    text = (
        "00:02.0 VGA compatible controller: Intel Corporation UHD Graphics 620 (rev 07)\n"
        "00:1f.3 Audio device: Intel Corporation Sunrise Point-LP HD Audio\n"
        "01:00.0 3D controller: NVIDIA Corporation GP108M [GeForce MX150] (rev a1)\n"
    )

    assert [gpu["name"] for gpu in hardware.parse_lspci(text)] == [
        "Intel Corporation UHD Graphics 620 (rev 07)",
        "NVIDIA Corporation GP108M [GeForce MX150] (rev a1)",
    ]


def test_system_profiler_lists_apple_graphics():
    text = json.dumps({"SPDisplaysDataType": [{"sppci_model": "Apple M2 Pro"}]})

    assert hardware.parse_system_profiler(text) == [
        {"name": "Apple M2 Pro", "memory_bytes": None}
    ]


def test_cpuinfo_gives_the_processor_name():
    text = "processor\t: 0\nmodel name\t: AMD Ryzen 7 5800X 8-Core Processor\n"

    assert hardware.parse_cpuinfo(text) == "AMD Ryzen 7 5800X 8-Core Processor"
    assert hardware.parse_cpuinfo("processor\t: 0\n") is None


def _runner(outputs):
    """Faux exécuteur : la sortie dépend du programme lancé, None s'il est absent."""
    commands = []

    def run(command):
        commands.append(command)
        return outputs.get(command[0])

    run.commands = commands
    return run


def test_windows_merges_nvidia_smi_and_the_integrated_card():
    run = _runner(
        {
            "nvidia-smi": "NVIDIA GeForce RTX 3060, 12288\n",
            "powershell": json.dumps(
                [
                    {"Name": "NVIDIA GeForce RTX 3060", "AdapterRAM": 4293918720},
                    {"Name": "Intel(R) UHD Graphics", "AdapterRAM": 1024**3},
                ]
            ),
        }
    )

    gpus, method = hardware.detect_gpus("Windows", run=run)

    assert gpus == [
        {"name": "NVIDIA GeForce RTX 3060", "memory_bytes": 12288 * MIB},
        {"name": "Intel(R) UHD Graphics", "memory_bytes": 1024**3},
    ]
    assert method == "nvidia-smi, windows"


def test_a_machine_without_graphics_card_says_so():
    gpus, method = hardware.detect_gpus("Windows", run=_runner({"powershell": ""}))

    assert gpus == []
    assert method == "windows", "la détection a eu lieu : « aucune » est une réponse"


def test_an_undetectable_graphics_card_is_not_reported_as_absent():
    gpus, method = hardware.detect_gpus("Linux", run=_runner({}))

    assert gpus == []
    assert method is None, "sans lspci ni nvidia-smi, on ne sait pas"


@pytest.mark.parametrize(
    ("system", "program"),
    [("Linux", "lspci"), ("Darwin", "system_profiler")],
)
def test_each_system_has_its_detection_tool(system, program):
    run = _runner({})

    hardware.detect_gpus(system, run=run)

    assert [command[0] for command in run.commands] == ["nvidia-smi", program]


def test_a_missing_program_gives_none():
    assert hardware.run_command(["programme-absent-iacli-0000"]) is None


def test_this_machine_reports_plausible_values():
    memory = hardware.memory_bytes()
    name = hardware.cpu_name()

    assert memory is None or memory > 0
    assert name is None or name.strip()
