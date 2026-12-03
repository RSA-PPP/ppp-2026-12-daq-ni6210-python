"""Capture one calibration point from a single potentiometer channel."""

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
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "raw_samples" / "potentiometer_calibration.csv"
TERMINALS = {
    "RSE": TerminalConfiguration.RSE,
    "NRSE": TerminalConfiguration.NRSE,
    "DIFFERENTIAL": TerminalConfiguration.DIFF,
}


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Adquiere un punto de calibracion de un potenciometro."
    )
    parser.add_argument("--channel-id", required=True, help="Ejemplo: CH03_POT1")
    parser.add_argument("--displacement-mm", required=True, type=float)
    parser.add_argument("--direction", choices=("up", "down"), required=True)
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def load_channel(config_path: Path, channel_id: str) -> tuple[str, dict[str, Any]]:
    with config_path.open("r", encoding="utf-8") as file:
        configuration = yaml.safe_load(file) or {}
    channels = configuration.get("channels")
    if not isinstance(configuration.get("device_name"), str) or not isinstance(
        channels, list
    ):
        raise ValueError("Configuracion YAML incompleta.")
    for channel in channels:
        if isinstance(channel, dict) and channel.get("id") == channel_id:
            if channel.get("sensor_type") != "potentiometer_displacement":
                raise ValueError(f"{channel_id} no es un canal potenciometrico.")
            return configuration["device_name"], channel
    raise ValueError(f"No se encontro el canal {channel_id}.")


def acquire(
    device_name: str, channel: dict[str, Any], samples: int
) -> np.ndarray:
    if samples <= 1:
        raise ValueError("--samples debe ser mayor que uno.")
    terminal_name = str(channel.get("terminal_config", "")).upper()
    if terminal_name not in TERMINALS:
        raise ValueError(f"Terminal no soportado: {terminal_name}")
    voltage_range = channel.get("voltage_range")
    if not isinstance(voltage_range, list) or len(voltage_range) != 2:
        raise ValueError("voltage_range invalido.")

    with Task() as task:
        task.ai_channels.add_ai_voltage_chan(
            physical_channel=f"{device_name}/{channel['physical_name']}",
            terminal_config=TERMINALS[terminal_name],
            min_val=float(voltage_range[0]),
            max_val=float(voltage_range[1]),
        )
        task.timing.cfg_samp_clk_timing(
            rate=100.0,
            sample_mode=AcquisitionType.FINITE,
            samps_per_chan=samples,
        )
        values = np.asarray(
            task.read(
                number_of_samples_per_channel=samples,
                timeout=max(5.0, samples / 100.0 + 2.0),
            ),
            dtype=float,
        )
    if values.ndim != 1 or values.size != samples or not np.all(np.isfinite(values)):
        raise ValueError("La adquisicion devolvio datos invalidos.")
    return values


def append_record(
    output: Path,
    channel_id: str,
    displacement_mm: float,
    direction: str,
    values: np.ndarray,
) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    exists = output.exists() and output.stat().st_size > 0
    with output.open("a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=(
                "timestamp_utc",
                "channel_id",
                "direction",
                "displacement_mm",
                "sample_count",
                "voltage_mean_v",
                "voltage_std_v",
                "voltage_min_v",
                "voltage_max_v",
            ),
        )
        if not exists:
            writer.writeheader()
        writer.writerow(
            {
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "channel_id": channel_id,
                "direction": direction,
                "displacement_mm": f"{displacement_mm:.9g}",
                "sample_count": values.size,
                "voltage_mean_v": f"{np.mean(values):.12g}",
                "voltage_std_v": f"{np.std(values, ddof=1):.12g}",
                "voltage_min_v": f"{np.min(values):.12g}",
                "voltage_max_v": f"{np.max(values):.12g}",
            }
        )


def main() -> int:
    arguments = parse_arguments()
    try:
        if not np.isfinite(arguments.displacement_mm):
            raise ValueError("--displacement-mm debe ser finito.")
        device_name, channel = load_channel(arguments.config, arguments.channel_id)
        values = acquire(device_name, channel, arguments.samples)
        append_record(
            arguments.output,
            arguments.channel_id,
            arguments.displacement_mm,
            arguments.direction,
            values,
        )
        print(
            f"OK: {arguments.channel_id}, {arguments.direction}, "
            f"{arguments.displacement_mm:g} mm, "
            f"{np.mean(values):.9f} V +/- {np.std(values, ddof=1):.9f} V"
        )
    except (OSError, ValueError, RuntimeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
