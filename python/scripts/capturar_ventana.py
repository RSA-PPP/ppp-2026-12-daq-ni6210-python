"""Capture a configurable raw-sample window from one configured channel."""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from nidaqmx import Task
from nidaqmx.constants import AcquisitionType, TerminalConfiguration


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "software" / "sensors_config.yaml"
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "raw_samples" / "point_measurement_windows.csv"
TERMINALS = {
    "RSE": TerminalConfiguration.RSE,
    "NRSE": TerminalConfiguration.NRSE,
    "DIFFERENTIAL": TerminalConfiguration.DIFF,
}


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Captura una ventana de muestras crudas de un canal."
    )
    parser.add_argument("--channel-id", required=True, help="ID definido en el YAML.")
    parser.add_argument(
        "--rate",
        type=float,
        default=None,
        help="Hz; si se omite, usa sampling_rate_hz del YAML.",
    )
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def load_channel(
    config_path: Path, channel_id: str
) -> tuple[str, dict[str, Any], float]:
    if not config_path.is_file():
        raise FileNotFoundError(f"No existe la configuración: {config_path}")

    with config_path.open("r", encoding="utf-8") as file:
        configuration = yaml.safe_load(file) or {}

    device_name = configuration.get("device_name")
    channels = configuration.get("channels")
    configured_rate = configuration.get("sampling_rate_hz")
    if (
        not isinstance(device_name, str)
        or not device_name
        or not isinstance(channels, list)
        or not isinstance(configured_rate, (int, float))
    ):
        raise ValueError("Configuración incompleta: se requieren dispositivo, canales y tasa.")

    for channel in channels:
        if isinstance(channel, dict) and channel.get("id") == channel_id:
            return device_name, channel, float(configured_rate)
    raise ValueError(f"No se encontró el canal {channel_id}.")


def acquire_window(
    device_name: str,
    channel: dict[str, Any],
    *,
    rate: float,
    samples: int,
) -> np.ndarray:
    terminal_name = str(channel.get("terminal_config", "")).upper()
    if terminal_name not in TERMINALS:
        raise ValueError(f"Terminal no soportado: {terminal_name}")

    physical_name = channel.get("physical_name")
    voltage_range = channel.get("voltage_range")
    if not isinstance(physical_name, str) or not physical_name:
        raise ValueError("physical_name inválido en el YAML.")
    if (
        not isinstance(voltage_range, list)
        or len(voltage_range) != 2
        or float(voltage_range[0]) >= float(voltage_range[1])
    ):
        raise ValueError("voltage_range inválido en el YAML.")

    with Task() as task:
        task.ai_channels.add_ai_voltage_chan(
            physical_channel=f"{device_name}/{physical_name}",
            name_to_assign_to_channel=str(channel["id"]),
            terminal_config=TERMINALS[terminal_name],
            min_val=float(voltage_range[0]),
            max_val=float(voltage_range[1]),
        )
        task.timing.cfg_samp_clk_timing(
            rate=rate,
            sample_mode=AcquisitionType.FINITE,
            samps_per_chan=samples,
        )
        task.start()
        raw_data = task.read(
            number_of_samples_per_channel=samples,
            timeout=max(5.0, samples / rate + 2.0),
        )

    values = np.asarray(raw_data, dtype=float)
    if values.ndim != 1 or values.size != samples:
        raise ValueError(
            f"La lectura devolvió forma {values.shape}; se esperaba ({samples},)."
        )
    if not np.all(np.isfinite(values)):
        raise ValueError("La lectura contiene datos no finitos.")
    return values


def append_window(
    output: Path,
    *,
    channel: dict[str, Any],
    rate: float,
    values: np.ndarray,
) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).isoformat()
    exists = output.exists() and output.stat().st_size > 0
    with output.open("a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=(
                "timestamp_utc",
                "channel_id",
                "sensor_type",
                "physical_name",
                "terminal_config",
                "sampling_rate_hz",
                "window_samples",
                "sample_index",
                "voltage_v",
            ),
        )
        if not exists:
            writer.writeheader()
        for sample_index, value in enumerate(values):
            writer.writerow(
                {
                    "timestamp_utc": timestamp,
                    "channel_id": channel["id"],
                    "sensor_type": channel.get("sensor_type", ""),
                    "physical_name": channel["physical_name"],
                    "terminal_config": channel["terminal_config"],
                    "sampling_rate_hz": f"{rate:.12g}",
                    "window_samples": values.size,
                    "sample_index": sample_index,
                    "voltage_v": f"{value:.12g}",
                }
            )


def main() -> int:
    arguments = parse_arguments()
    try:
        if (
            arguments.rate is not None
            and arguments.rate <= 0
        ) or arguments.samples <= 1:
            raise ValueError("--rate debe ser positivo y --samples mayor que uno.")
        device_name, channel, configured_rate = load_channel(
            arguments.config, arguments.channel_id
        )
        rate = float(
            arguments.rate if arguments.rate is not None else configured_rate
        )
        if rate <= 0:
            raise ValueError("La frecuencia de muestreo debe ser positiva.")
        values = acquire_window(
            device_name,
            channel,
            rate=rate,
            samples=arguments.samples,
        )
        append_window(
            arguments.output,
            channel=channel,
            rate=rate,
            values=values,
        )
        print(
            f"OK: {channel['id']}, {values.size} muestras a {rate:g} Hz; "
            f"datos crudos guardados en {arguments.output}"
        )
    except (FileNotFoundError, OSError, ValueError, RuntimeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
