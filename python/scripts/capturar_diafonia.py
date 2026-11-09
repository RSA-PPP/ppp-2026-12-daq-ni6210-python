"""Capture simultaneous source/victim channels for a cross-talk test."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from nidaqmx import Task
from nidaqmx.constants import AcquisitionType, TerminalConfiguration


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "software" / "sensors_config.yaml"
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "raw_samples" / "CH14_POT12_crosstalk.csv"
TERMINALS = {
    "RSE": TerminalConfiguration.RSE,
    "NRSE": TerminalConfiguration.NRSE,
    "DIFFERENTIAL": TerminalConfiguration.DIFF,
}


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Captura diafonia con una fase baja y otra fase alta."
    )
    parser.add_argument("--source-id", default="CH14_POT12")
    parser.add_argument(
        "--victim-ids",
        nargs="+",
        default=["CH12_POT10", "CH13_POT11"],
        help="Canales que se observaran como victimas.",
    )
    parser.add_argument("--samples", type=int, default=200)
    parser.add_argument("--rate", type=float, default=100.0)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def load_channels(
    config_path: Path, channel_ids: list[str]
) -> tuple[str, list[dict[str, Any]]]:
    with config_path.open("r", encoding="utf-8") as file:
        configuration = yaml.safe_load(file) or {}
    channels = configuration.get("channels")
    device_name = configuration.get("device_name")
    if not isinstance(device_name, str) or not isinstance(channels, list):
        raise ValueError("Configuracion YAML incompleta.")
    by_id = {
        channel.get("id"): channel
        for channel in channels
        if isinstance(channel, dict) and isinstance(channel.get("id"), str)
    }
    selected = []
    for channel_id in channel_ids:
        channel = by_id.get(channel_id)
        if channel is None:
            raise ValueError(f"No se encontro el canal {channel_id}.")
        if channel.get("sensor_type") != "potentiometer_displacement":
            raise ValueError(f"{channel_id} no es un canal potenciometrico.")
        selected.append(channel)
    return device_name, selected


def configure_task(
    task: Any, device_name: str, channels: list[dict[str, Any]]
) -> None:
    for channel in channels:
        terminal_name = str(channel.get("terminal_config", "")).upper()
        if terminal_name not in TERMINALS:
            raise ValueError(f"Terminal no soportado: {terminal_name}")
        voltage_range = channel.get("voltage_range")
        if not isinstance(voltage_range, list) or len(voltage_range) != 2:
            raise ValueError(f"voltage_range invalido en {channel['id']}.")
        task.ai_channels.add_ai_voltage_chan(
            physical_channel=f"{device_name}/{channel['physical_name']}",
            name_to_assign_to_channel=channel["id"],
            terminal_config=TERMINALS[terminal_name],
            min_val=float(voltage_range[0]),
            max_val=float(voltage_range[1]),
        )


def capture_phase(task: Any, samples: int, rate: float) -> np.ndarray:
    raw_data = task.read(
        number_of_samples_per_channel=samples,
        timeout=max(10.0, samples / rate + 5.0),
    )
    values = np.asarray(raw_data, dtype=float)
    if values.ndim == 1:
        values = values.reshape(1, -1)
    if values.shape != (len(task.ai_channels), samples):
        raise ValueError(f"Forma inesperada en la lectura: {values.shape}.")
    if not np.all(np.isfinite(values)):
        raise ValueError("La lectura contiene valores no finitos.")
    return values


def write_capture(
    output: Path,
    channel_ids: list[str],
    phases: list[tuple[str, np.ndarray]],
) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as file:
        fieldnames = ["phase", "sample_index", *channel_ids]
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for phase, values in phases:
            for sample_index in range(values.shape[1]):
                row = {
                    "phase": phase,
                    "sample_index": sample_index,
                }
                row.update(
                    {
                        channel_ids[channel_index]: f"{values[channel_index, sample_index]:.12g}"
                        for channel_index in range(values.shape[0])
                    }
                )
                writer.writerow(row)


def main() -> int:
    arguments = parse_arguments()
    try:
        if arguments.samples <= 1 or arguments.rate <= 0:
            raise ValueError("samples y rate deben ser positivos.")
        channel_ids = [arguments.source_id, *arguments.victim_ids]
        if len(set(channel_ids)) != len(channel_ids):
            raise ValueError("Los canales no pueden repetirse.")
        device_name, channels = load_channels(arguments.config, channel_ids)
        with Task() as task:
            configure_task(task, device_name, channels)
            task.timing.cfg_samp_clk_timing(
                rate=arguments.rate,
                sample_mode=AcquisitionType.FINITE,
                samps_per_chan=arguments.samples,
            )
            input(
                "Coloque CH14_POT12 en el nivel bajo de referencia y pulse ENTER..."
            )
            task.start()
            low_values = capture_phase(task, arguments.samples, arguments.rate)
            task.stop()
            input(
                "Ahora coloque CH14_POT12 cerca de 4.8 V, espere estabilidad "
                "y pulse ENTER..."
            )
            task.start()
            high_values = capture_phase(task, arguments.samples, arguments.rate)
        write_capture(
            arguments.output,
            channel_ids,
            [("low", low_values), ("high", high_values)],
        )
        print(f"OK: captura guardada en {arguments.output}")
        print(
            f"Fuente {arguments.source_id}: "
            f"{np.mean(low_values[0]):.6f} V -> {np.mean(high_values[0]):.6f} V"
        )
    except (OSError, ValueError, RuntimeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
