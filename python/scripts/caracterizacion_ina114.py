"""Characterize the INA114AP gain through the NI USB-6210.

The operator applies a known differential stimulus to SIG+/SIG- and enters its
measured Vpp. The script acquires the conditioned output on AI1 with AI9 as
the differential reference, then reports measured gain and error against the
theoretical gain. No configuration or measurement files are modified.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from nidaqmx import Task
from nidaqmx.constants import AcquisitionType, TerminalConfiguration


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "software" / "sensors_config.yaml"
DEFAULT_EXPECTED_GAIN = 501.0
INA114_SATURATION_LIMIT_V = 6.8


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Caracteriza la ganancia del INA114AP mediante AI1/AI9."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG,
        help="Configuración YAML (por defecto: software/sensors_config.yaml).",
    )
    parser.add_argument(
        "--channel-id",
        default="CH02",
        help="Canal del YAML asociado a J1 (por defecto: CH02).",
    )
    parser.add_argument(
        "--expected-gain",
        type=float,
        default=DEFAULT_EXPECTED_GAIN,
        help="Ganancia teórica contra la que comparar (por defecto: 501).",
    )
    parser.add_argument(
        "--rate",
        type=float,
        default=1000.0,
        help="Frecuencia de muestreo hardware en Hz (por defecto: 1000).",
    )
    parser.add_argument(
        "--samples",
        type=int,
        default=1000,
        help="Muestras por estímulo (por defecto: 1000).",
    )
    parser.add_argument(
        "--stimulus-vpp",
        type=float,
        nargs="+",
        required=True,
        help="Valores Vpp diferenciales aplicados a SIG+/SIG-.",
    )
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help="No solicitar confirmación antes de cada adquisición.",
    )
    return parser.parse_args()


def load_config(config_path: Path) -> dict[str, Any]:
    if not config_path.is_file():
        raise FileNotFoundError(f"No existe la configuración: {config_path}")
    with config_path.open("r", encoding="utf-8") as config_file:
        config = yaml.safe_load(config_file) or {}
    if not isinstance(config, dict):
        raise ValueError("La raíz del YAML debe ser un mapa.")
    return config


def find_channel(config: dict[str, Any], channel_id: str) -> dict[str, Any]:
    channels = config.get("channels")
    if not isinstance(channels, list):
        raise ValueError("El YAML no contiene una lista de canales.")
    for channel in channels:
        if isinstance(channel, dict) and channel.get("id") == channel_id:
            return channel
    raise ValueError(f"No se encontró '{channel_id}' en el YAML.")


def configure_task(
    device_name: str,
    channel: dict[str, Any],
    rate: float,
    samples: int,
) -> Task:
    if channel.get("terminal_config", "").upper() != "DIFFERENTIAL":
        raise ValueError("El canal de caracterización debe ser DIFFERENTIAL.")
    physical_name = channel.get("physical_name")
    voltage_range = channel.get("voltage_range")
    if not isinstance(physical_name, str) or not isinstance(voltage_range, list):
        raise ValueError("physical_name o voltage_range inválido en el YAML.")
    if len(voltage_range) != 2:
        raise ValueError("voltage_range debe tener dos límites.")
    if rate <= 0 or samples <= 1:
        raise ValueError("rate debe ser positivo y samples debe ser mayor que uno.")

    task = Task()
    task.ai_channels.add_ai_voltage_chan(
        physical_channel=f"{device_name}/{physical_name}",
        name_to_assign_to_channel=str(channel.get("id")),
        terminal_config=TerminalConfiguration.DIFF,
        min_val=float(voltage_range[0]),
        max_val=float(voltage_range[1]),
    )
    task.timing.cfg_samp_clk_timing(
        rate=rate,
        sample_mode=AcquisitionType.FINITE,
        samps_per_chan=samples,
    )
    return task


def acquire_output(
    device_name: str,
    channel: dict[str, Any],
    *,
    rate: float,
    samples: int,
) -> np.ndarray:
    task = configure_task(device_name, channel, rate, samples)
    try:
        task.start()
        values = np.asarray(
            task.read(
                number_of_samples_per_channel=samples,
                timeout=max(10.0, samples / rate + 5.0),
            ),
            dtype=float,
        )
    finally:
        task.close()

    if values.ndim != 1 or values.size != samples:
        raise ValueError(
            f"La lectura devolvió forma {values.shape}; se esperaba ({samples},)."
        )
    if not np.all(np.isfinite(values)):
        raise ValueError("La lectura contiene valores no finitos.")
    return values


def calculate_gain(
    input_vpp: float,
    output_samples: np.ndarray,
    expected_gain: float,
) -> tuple[float, float, float]:
    if input_vpp <= 0 or expected_gain <= 0:
        raise ValueError("input_vpp y expected_gain deben ser positivos.")
    output_vpp = float(np.ptp(output_samples))
    measured_gain = output_vpp / input_vpp
    error_percent = abs(measured_gain - expected_gain) / expected_gain * 100.0
    return output_vpp, measured_gain, error_percent


def print_yaml_recommendation(channel_id: str, measured_gain: float) -> None:
    print("\nRecomendación para sensors_config.yaml:")
    print(f"  - id: \"{channel_id}\"")
    print(f"    amplifier_gain: {measured_gain:.6g}")
    print("  Mantén este valor solo después de revisar todos los ensayos.")


def main() -> int:
    arguments = parse_arguments()
    try:
        if any(value <= 0 for value in arguments.stimulus_vpp):
            raise ValueError("Todos los estímulos Vpp deben ser positivos.")
        config = load_config(arguments.config)
        device_name = config.get("device_name")
        if not isinstance(device_name, str) or not device_name:
            raise ValueError("device_name no está definido en el YAML.")
        channel = find_channel(config, arguments.channel_id)

        results: list[tuple[float, float, float, float]] = []
        for input_vpp in arguments.stimulus_vpp:
            predicted_peak = input_vpp * arguments.expected_gain / 2.0
            if predicted_peak >= INA114_SATURATION_LIMIT_V:
                print(
                    f"ADVERTENCIA: {input_vpp:g} Vpp podría superar "
                    f"±{INA114_SATURATION_LIMIT_V:g} V en la salida.",
                    file=sys.stderr,
                )
            if not arguments.non_interactive:
                input(
                    f"Aplique {input_vpp:g} Vpp en SIG+/SIG- y pulse Enter "
                    "cuando la señal esté estable..."
                )
            output_samples = acquire_output(
                device_name,
                channel,
                rate=arguments.rate,
                samples=arguments.samples,
            )
            output_vpp, measured_gain, error_percent = calculate_gain(
                input_vpp,
                output_samples,
                arguments.expected_gain,
            )
            saturated = bool(
                np.any(np.abs(output_samples) >= INA114_SATURATION_LIMIT_V)
            )
            results.append((input_vpp, output_vpp, measured_gain, error_percent))
            print(
                f"Entrada={input_vpp:.9g} Vpp | Salida={output_vpp:.9g} Vpp | "
                f"G={measured_gain:.9g} V/V | Error={error_percent:.6f}% | "
                f"Saturación={'SÍ' if saturated else 'NO'}"
            )

        gains = np.asarray([result[2] for result in results], dtype=float)
        final_gain = float(np.mean(gains))
        mean_error = abs(final_gain - arguments.expected_gain) / arguments.expected_gain * 100.0
        print(f"\nGanancia media recomendada: {final_gain:.9g} V/V")
        print(f"Error medio contra {arguments.expected_gain:g}: {mean_error:.6f}%")
        print_yaml_recommendation(arguments.channel_id, final_gain)
    except (FileNotFoundError, ValueError, OSError, RuntimeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
