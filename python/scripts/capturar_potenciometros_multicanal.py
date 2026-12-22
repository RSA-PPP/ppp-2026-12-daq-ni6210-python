"""Capture all configured potentiometers during guided cross-talk trials."""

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
DEFAULT_OUTPUT = (
    PROJECT_ROOT
    / "data"
    / "raw_samples"
    / "potentiometers_multichannel_crosstalk.csv"
)
TERMINALS = {
    "RSE": TerminalConfiguration.RSE,
    "NRSE": TerminalConfiguration.NRSE,
}


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Captura simultaneamente los 12 potenciometros en una prueba guiada "
            "de diafonia."
        )
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--source-ids", nargs="+", default=None)
    parser.add_argument(
        "--victim-ids",
        nargs="*",
        default=None,
        help="Victimas que se mantendran fijas; por defecto, todas las demas.",
    )
    parser.add_argument("--rate", type=float, default=None)
    parser.add_argument("--baseline-seconds", type=float, default=3.0)
    parser.add_argument("--movement-seconds", type=float, default=10.0)
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Reemplaza el archivo de salida; por defecto agrega una nueva sesion.",
    )
    return parser.parse_args()


def load_potentiometers(
    config_path: Path,
) -> tuple[str, float, list[dict[str, Any]]]:
    with config_path.open("r", encoding="utf-8") as file:
        configuration = yaml.safe_load(file) or {}
    device_name = configuration.get("device_name")
    default_rate = float(configuration.get("sampling_rate_hz", 0))
    channels = configuration.get("channels")
    if not isinstance(device_name, str) or not isinstance(channels, list):
        raise ValueError("Configuracion YAML incompleta.")
    if not np.isfinite(default_rate) or default_rate <= 0:
        raise ValueError("sampling_rate_hz debe ser positivo y finito.")

    potentiometers = [
        channel
        for channel in channels
        if isinstance(channel, dict)
        and channel.get("sensor_type") == "potentiometer_displacement"
    ]
    if len(potentiometers) != 12:
        raise ValueError(
            f"Se esperaban 12 canales potenciometricos; se encontraron "
            f"{len(potentiometers)}."
        )
    ids = [channel.get("id") for channel in potentiometers]
    physical_names = [channel.get("physical_name") for channel in potentiometers]
    if any(not isinstance(value, str) for value in (*ids, *physical_names)):
        raise ValueError("Cada potenciometro debe tener id y physical_name.")
    if len(set(ids)) != len(ids) or len(set(physical_names)) != len(physical_names):
        raise ValueError("Hay IDs o canales fisicos potenciometricos duplicados.")
    return device_name, default_rate, potentiometers


def validate_matrix(raw_data: Any, channel_count: int, sample_count: int) -> np.ndarray:
    values = np.asarray(raw_data, dtype=float)
    expected_shape = (channel_count, sample_count)
    if values.shape != expected_shape:
        raise ValueError(
            f"Forma de lectura inesperada: {values.shape}; se esperaba "
            f"{expected_shape}."
        )
    if not np.all(np.isfinite(values)):
        raise ValueError("La adquisicion contiene voltajes no finitos.")
    return values


def capture_phase(
    device_name: str,
    channels: list[dict[str, Any]],
    rate: float,
    sample_count: int,
) -> np.ndarray:
    with Task() as task:
        for channel in channels:
            terminal_name = str(channel.get("terminal_config", "")).upper()
            if terminal_name not in TERMINALS:
                raise ValueError(
                    f"Terminal no soportado en {channel.get('id')}: {terminal_name}"
                )
            voltage_range = channel.get("voltage_range")
            if not isinstance(voltage_range, list) or len(voltage_range) != 2:
                raise ValueError(f"voltage_range invalido en {channel.get('id')}.")
            task.ai_channels.add_ai_voltage_chan(
                physical_channel=f"{device_name}/{channel['physical_name']}",
                name_to_assign_to_channel=str(channel["id"]),
                terminal_config=TERMINALS[terminal_name],
                min_val=float(voltage_range[0]),
                max_val=float(voltage_range[1]),
            )
        task.timing.cfg_samp_clk_timing(
            rate=rate,
            sample_mode=AcquisitionType.FINITE,
            samps_per_chan=sample_count,
        )
        raw_data = task.read(
            number_of_samples_per_channel=sample_count,
            timeout=max(10.0, sample_count / rate + 5.0),
        )
    return validate_matrix(raw_data, len(channels), sample_count)


def csv_fields(channel_ids: list[str]) -> list[str]:
    return [
        "run_id",
        "trial_index",
        "source_channel",
        "victim_channel_ids",
        "phase",
        "phase_started_utc",
        "sampling_rate_hz",
        "sample_index",
        "time_s",
        *[f"{channel_id}_V" for channel_id in channel_ids],
    ]


def prepare_output(path: Path, fields: list[str], replace: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if replace or not path.exists() or path.stat().st_size == 0:
        with path.open("w", newline="", encoding="utf-8") as file:
            csv.writer(file).writerow(fields)
        return
    with path.open("r", newline="", encoding="utf-8") as file:
        existing_fields = next(csv.reader(file), [])
    if existing_fields != fields:
        raise ValueError(
            f"{path} tiene un encabezado distinto; use --replace o especifique "
            "otro archivo."
        )


def append_phase(
    path: Path,
    fields: list[str],
    channel_ids: list[str],
    values: np.ndarray,
    *,
    run_id: str,
    trial_index: int,
    source_id: str,
    victim_ids: list[str],
    phase: str,
    rate: float,
) -> None:
    timestamp = datetime.now(timezone.utc).isoformat()
    with path.open("a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        for sample_index in range(values.shape[1]):
            row = {
                "run_id": run_id,
                "trial_index": trial_index,
                "source_channel": source_id,
                "victim_channel_ids": ";".join(victim_ids),
                "phase": phase,
                "phase_started_utc": timestamp,
                "sampling_rate_hz": f"{rate:.9g}",
                "sample_index": sample_index,
                "time_s": f"{sample_index / rate:.9g}",
            }
            row.update(
                {
                    f"{channel_id}_V": f"{values[channel_index, sample_index]:.12g}"
                    for channel_index, channel_id in enumerate(channel_ids)
                }
            )
            writer.writerow(row)


def main() -> int:
    arguments = parse_arguments()
    try:
        device_name, configured_rate, channels = load_potentiometers(arguments.config)
        channel_ids = [str(channel["id"]) for channel in channels]
        source_ids = arguments.source_ids or channel_ids
        unknown_sources = sorted(set(source_ids) - set(channel_ids))
        if unknown_sources:
            raise ValueError(f"Fuentes no configuradas: {', '.join(unknown_sources)}.")
        if len(set(source_ids)) != len(source_ids):
            raise ValueError("No repita IDs en --source-ids.")
        victim_ids = arguments.victim_ids
        if victim_ids is not None:
            unknown_victims = sorted(set(victim_ids) - set(channel_ids))
            if unknown_victims:
                raise ValueError(
                    f"Victimas no configuradas: {', '.join(unknown_victims)}."
                )
        rate = arguments.rate if arguments.rate is not None else configured_rate
        if not np.isfinite(rate) or rate <= 0:
            raise ValueError("--rate debe ser positivo y finito.")
        if (
            not np.isfinite(arguments.baseline_seconds)
            or arguments.baseline_seconds <= 0
            or not np.isfinite(arguments.movement_seconds)
            or arguments.movement_seconds <= 0
        ):
            raise ValueError("Las duraciones deben ser positivas y finitas.")
        baseline_count = max(2, int(round(arguments.baseline_seconds * rate)))
        movement_count = max(2, int(round(arguments.movement_seconds * rate)))
        fields = csv_fields(channel_ids)
        prepare_output(arguments.output, fields, arguments.replace)
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")

        for trial_index, source_id in enumerate(source_ids, start=1):
            current_victims = (
                [item for item in channel_ids if item != source_id]
                if victim_ids is None
                else [item for item in victim_ids if item != source_id]
            )
            if not current_victims:
                raise ValueError(
                    f"No hay canales victima distintos de la fuente {source_id}."
                )
            print(
                f"\nEnsayo {trial_index}/{len(source_ids)}: fuente={source_id}; "
                f"victimas fijas={', '.join(current_victims)}."
            )
            input(
                "Ajuste los canales victima, deje los demas potenciómetros fijos "
                "y pulse ENTER para registrar la linea base..."
            )
            baseline = capture_phase(
                device_name, channels, rate, baseline_count
            )
            append_phase(
                arguments.output,
                fields,
                channel_ids,
                baseline,
                run_id=run_id,
                trial_index=trial_index,
                source_id=source_id,
                victim_ids=current_victims,
                phase="baseline",
                rate=rate,
            )
            input(
                f"Mueva solo {source_id} lentamente durante "
                f"{arguments.movement_seconds:g} s; mantenga fijos los demas "
                "canales y pulse ENTER para iniciar..."
            )
            movement = capture_phase(
                device_name, channels, rate, movement_count
            )
            append_phase(
                arguments.output,
                fields,
                channel_ids,
                movement,
                run_id=run_id,
                trial_index=trial_index,
                source_id=source_id,
                victim_ids=current_victims,
                phase="movement",
                rate=rate,
            )
            print(
                f"Guardadas {baseline_count + movement_count} muestras "
                f"simultaneas por canal para {source_id}."
            )

        print(f"CSV crudo guardado en: {arguments.output}")
        print(f"ID de sesion: {run_id}")
    except (OSError, ValueError, RuntimeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
