"""Analyze continuous raw channel-validation CSV recordings."""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INPUT = (
    PROJECT_ROOT
    / "data"
    / "evidence"
    / "fase5"
    / "experimento_canales_001_20261218_162016.csv"
)
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data" / "evidence" / "fase5"
CHANNEL_COLUMN_PATTERN = re.compile(r"^(?:Voltaje_)?(ai\d+)_(RSE|DIFF)_V$")
POTENTIOMETER_BY_AI = {
    "ai2": "CH03_POT1",
    "ai10": "CH04_POT2",
    "ai3": "CH05_POT3",
    "ai11": "CH06_POT4",
    "ai4": "CH07_POT5",
    "ai12": "CH08_POT6",
    "ai5": "CH09_POT7",
    "ai13": "CH10_POT8",
    "ai6": "CH11_POT9",
    "ai14": "CH12_POT10",
    "ai7": "CH13_POT11",
    "ai15": "CH14_POT12",
}
INDEX_COLUMN = "Indice_Muestra"
TIME_COLUMN = "Tiempo_Hardware_s"
METADATA_RATE_KEY = "Frecuencia_Muestreo_Fs_Hz"
PLOT_STRIDE = 100
WINDOW_SECONDS = 10.0
def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Analiza CSV continuos de validacion de canales y genera "
            "estadisticas y graficas sin cargar el archivo completo."
        )
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--window-seconds", type=float, default=WINDOW_SECONDS)
    return parser.parse_args()


def read_preamble(path: Path) -> tuple[dict[str, str], list[str]]:
    metadata: dict[str, str] = {}
    with path.open("r", newline="", encoding="utf-8-sig") as file:
        for line in file:
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith("#"):
                content = stripped[1:].strip()
                fields = next(csv.reader([content]))
                if len(fields) >= 2:
                    metadata[fields[0].strip()] = fields[1].strip()
                continue
            return metadata, next(csv.reader([line]))
    raise ValueError(f"No se encontro una tabla CSV en {path}.")


def discover_channel_columns(columns: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for column in columns:
        match = CHANNEL_COLUMN_PATTERN.fullmatch(column)
        if match:
            channel = match.group(1)
            if channel in result:
                raise ValueError(f"Hay mas de una columna para {channel}.")
            result[channel] = column
    if not result:
        raise ValueError("No se encontraron columnas de voltaje aiN_RSE/DIFF_V.")
    if "ai0" not in result:
        raise ValueError("La captura debe contener el canal ai0.")
    return result


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        raise ValueError(f"No hay filas para escribir en {path}.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def _plot_recording(
    sampled_times: np.ndarray,
    sampled_values: dict[str, np.ndarray],
    channel_columns: dict[str, str],
    summary_rows: list[dict[str, Any]],
    output_dir: Path,
) -> list[Path]:
    paths: list[Path] = []
    channel_ids = list(channel_columns)
    figure, axes = plt.subplots(4, 4, figsize=(18, 12), sharex=True)
    for axis, channel_id in zip(axes.flat, channel_ids):
        axis.plot(
            sampled_times,
            sampled_values[channel_id],
            linewidth=0.55,
            color="tab:blue",
        )
        axis.set_title(f"{channel_id} ({channel_columns[channel_id]})")
        axis.set_ylabel("V")
        axis.grid(True, alpha=0.25)
    for axis in axes.flat[len(channel_ids) :]:
        axis.set_visible(False)
    for axis in axes[-1, :]:
        axis.set_xlabel("Tiempo de adquisicion (s)")
    figure.suptitle("Validacion continua de entradas analogicas (muestras crudas)")
    figure.tight_layout()
    overview = output_dir / "fase5_canales_tiempo_completo.png"
    figure.savefig(overview, dpi=180)
    plt.close(figure)
    paths.append(overview)

    potentiometer_ids = [
        channel_id
        for channel_id in channel_ids
        if channel_id not in {"ai0", "ai1"}
    ]
    if not potentiometer_ids:
        raise ValueError("La captura no contiene canales de potenciometro RSE.")
    figure, axis = plt.subplots(figsize=(15, 7))
    positions = np.arange(len(potentiometer_ids))
    stats_by_channel = {
        str(row["channel"]): row for row in summary_rows
    }
    width = 0.25
    for offset, (key, label, color) in enumerate(
        (
            ("near_zero_percent", "Cerca de 0 V (±0,25 V)", "tab:blue"),
            ("near_three_v_percent", "Cerca de 3 V (±0,5 V)", "tab:orange"),
            ("near_five_v_percent", "Cerca de 5 V (±0,5 V)", "tab:green"),
        )
    ):
        axis.bar(
            positions + (offset - 1) * width,
            [stats_by_channel[channel_id][key] for channel_id in potentiometer_ids],
            width=width,
            label=label,
            color=color,
        )
    axis.set_xticks(
        positions,
        [f"{channel_id}\n{channel_columns[channel_id]}" for channel_id in potentiometer_ids],
    )
    axis.set_ylabel("Muestras en la banda (% del total)")
    axis.set_title("Ocupacion de bandas de voltaje en los canales potenciometricos")
    axis.set_ylim(0, 100)
    axis.legend()
    axis.grid(True, axis="y", alpha=0.25)
    axis.text(
        0.01,
        0.99,
        "Bandas descriptivas globales; no identifican por si solas la etapa de conexion.",
        transform=axis.transAxes,
        va="top",
        fontsize="small",
    )
    figure.tight_layout()
    distribution = output_dir / "fase5_potenciometros_distribucion.png"
    figure.savefig(distribution, dpi=180)
    plt.close(figure)
    paths.append(distribution)

    column_count = min(3, len(potentiometer_ids))
    row_count = math.ceil(len(potentiometer_ids) / column_count)
    figure, axes = plt.subplots(
        row_count,
        column_count,
        figsize=(18, 3.4 * row_count),
        sharex=True,
        squeeze=False,
    )
    for axis, channel_id in zip(axes.flat, potentiometer_ids):
        axis.plot(
            sampled_times,
            sampled_values[channel_id],
            linewidth=0.65,
            color="tab:blue",
        )
        axis.set_title(
            f"{POTENTIOMETER_BY_AI.get(channel_id, channel_id)} "
            f"({channel_columns[channel_id]})"
        )
        axis.set_ylabel("Voltaje (V)")
        axis.grid(True, alpha=0.3)
    for axis in axes.flat[len(potentiometer_ids) :]:
        axis.set_visible(False)
    for axis in axes[-1, :]:
        if axis.get_visible():
            axis.set_xlabel("Tiempo de adquisicion (s)")
    figure.suptitle(
        "Voltaje versus tiempo por canal de potenciometro "
        f"(1 de cada {PLOT_STRIDE} muestras)"
    )
    figure.tight_layout()
    timeline = output_dir / "fase5_potenciometros_timeline.png"
    figure.savefig(timeline, dpi=180)
    plt.close(figure)
    paths.append(timeline)
    return paths


def analyze_recording(
    input_path: Path,
    output_dir: Path,
    *,
    window_seconds: float = WINDOW_SECONDS,
) -> dict[str, Any]:
    if not math.isfinite(window_seconds) or window_seconds <= 0:
        raise ValueError("window_seconds debe ser positivo y finito.")
    metadata, columns = read_preamble(input_path)
    required = {INDEX_COLUMN, TIME_COLUMN}
    if not required.issubset(columns):
        raise ValueError(
            "Faltan columnas requeridas: " + ", ".join(sorted(required - set(columns)))
        )
    channel_columns = discover_channel_columns(columns)
    missing = set(channel_columns.values()) - set(columns)
    if missing:
        raise ValueError("Faltan columnas de voltaje: " + ", ".join(sorted(missing)))
    try:
        sampling_rate_hz = float(metadata[METADATA_RATE_KEY])
    except (KeyError, ValueError) as error:
        raise ValueError(
            f"Falta una frecuencia de muestreo valida en {METADATA_RATE_KEY}."
        ) from error
    if not math.isfinite(sampling_rate_hz) or sampling_rate_hz <= 0:
        raise ValueError("La frecuencia de muestreo debe ser positiva y finita.")

    output_dir.mkdir(parents=True, exist_ok=True)
    accumulators = {
        channel_id: {
            "count": 0,
            "sum": 0.0,
            "sum_squares": 0.0,
            "minimum": math.inf,
            "maximum": -math.inf,
            "near_zero": 0,
            "near_three": 0,
            "near_five": 0,
        }
        for channel_id in channel_columns
    }
    sampled_times: list[np.ndarray] = []
    sampled_values: dict[str, list[np.ndarray]] = {
        channel_id: [] for channel_id in channel_columns
    }
    temporal_rows: list[dict[str, Any]] = []
    row_count = 0
    missing_indices = 0
    duplicate_or_reversed_indices = 0
    nonmonotonic_times = 0
    irregular_time_steps = 0
    max_time_step_error_s = 0.0
    max_time_alignment_error_s = 0.0
    expected_step_s = 1.0 / sampling_rate_hz
    time_step_tolerance_s = max(1e-9, expected_step_s * 0.01)
    first_index: int | None = None
    previous_index: int | None = None
    previous_time: float | None = None
    first_time_s: float | None = None
    last_time_s: float | None = None
    expected_columns = [INDEX_COLUMN, TIME_COLUMN, *channel_columns.values()]

    for chunk in pd.read_csv(
        input_path,
        comment="#",
        chunksize=100_000,
        usecols=expected_columns,
        encoding="utf-8-sig",
    ):
        indices = pd.to_numeric(chunk[INDEX_COLUMN], errors="coerce").to_numpy(
            dtype=float
        )
        times = pd.to_numeric(chunk[TIME_COLUMN], errors="coerce").to_numpy(
            dtype=float
        )
        if (
            not np.all(np.isfinite(indices))
            or not np.all(np.equal(indices, np.floor(indices)))
            or not np.all(np.isfinite(times))
        ):
            raise ValueError("La tabla contiene indices o tiempos no numericos.")
        integer_indices = indices.astype(np.int64)
        if first_index is None:
            first_index = int(integer_indices[0])
        if previous_index is None:
            missing_indices += max(0, int(integer_indices[0]))
        else:
            first_delta = int(integer_indices[0]) - previous_index
            missing_indices += max(0, first_delta - 1)
            duplicate_or_reversed_indices += int(first_delta <= 0)
            first_time_delta = float(times[0] - previous_time)
            first_time_error = abs(first_time_delta - expected_step_s)
            max_time_step_error_s = max(max_time_step_error_s, first_time_error)
            irregular_time_steps += int(first_time_error > time_step_tolerance_s)
        if integer_indices.size > 1:
            deltas = np.diff(integer_indices)
            missing_indices += int(np.maximum(deltas - 1, 0).sum())
            duplicate_or_reversed_indices += int(np.count_nonzero(deltas <= 0))
            time_deltas = np.diff(times)
            time_errors = np.abs(time_deltas - expected_step_s)
            max_time_step_error_s = max(
                max_time_step_error_s,
                float(np.max(time_errors)),
            )
            irregular_time_steps += int(
                np.count_nonzero(time_errors > time_step_tolerance_s)
            )
        if previous_time is not None and times[0] <= previous_time:
            nonmonotonic_times += 1
        if times.size > 1:
            nonmonotonic_times += int(np.count_nonzero(np.diff(times) <= 0))
        max_time_alignment_error_s = max(
            max_time_alignment_error_s,
            float(np.max(np.abs(times - integer_indices / sampling_rate_hz))),
        )
        if first_time_s is None:
            first_time_s = float(times[0])
        last_time_s = float(times[-1])
        previous_index = int(integer_indices[-1])
        previous_time = float(times[-1])
        row_count += len(chunk)

        plot_mask = integer_indices % PLOT_STRIDE == 0
        if np.any(plot_mask):
            sampled_times.append(times[plot_mask])

        window_ids = np.floor(times / window_seconds).astype(np.int64)
        for channel_id, column in channel_columns.items():
            values = pd.to_numeric(chunk[column], errors="coerce").to_numpy(
                dtype=float
            )
            if not np.all(np.isfinite(values)):
                raise ValueError(f"La columna {column} contiene valores no finitos.")
            if np.any(plot_mask):
                sampled_values[channel_id].append(values[plot_mask])
            stats = accumulators[channel_id]
            stats["count"] += int(values.size)
            stats["sum"] += float(np.sum(values, dtype=np.float64))
            stats["sum_squares"] += float(np.dot(values, values))
            stats["minimum"] = min(stats["minimum"], float(np.min(values)))
            stats["maximum"] = max(stats["maximum"], float(np.max(values)))
            stats["near_zero"] += int(np.count_nonzero(np.abs(values) <= 0.25))
            stats["near_three"] += int(
                np.count_nonzero(np.abs(values - 3.0) <= 0.5)
            )
            stats["near_five"] += int(
                np.count_nonzero(np.abs(values - 5.0) <= 0.5)
            )
            frame = pd.DataFrame(
                {
                    "window_index": window_ids,
                    "voltage_v": values,
                }
            )
            for window_index, group in frame.groupby("window_index", sort=True):
                temporal_rows.append(
                    {
                        "channel": channel_id,
                        "column": column,
                        "window_start_s": float(window_index * window_seconds),
                        "window_end_s": float((window_index + 1) * window_seconds),
                        "sample_count": int(len(group)),
                        "voltage_mean_v": float(group["voltage_v"].mean()),
                        "voltage_std_v": float(group["voltage_v"].std(ddof=1))
                        if len(group) > 1
                        else 0.0,
                        "voltage_min_v": float(group["voltage_v"].min()),
                        "voltage_max_v": float(group["voltage_v"].max()),
                    }
                )

    if row_count == 0 or first_time_s is None or last_time_s is None:
        raise ValueError("El CSV no contiene muestras.")

    summary_rows = []
    for channel_id, column in channel_columns.items():
        stats = accumulators[channel_id]
        count = int(stats["count"])
        mean = float(stats["sum"] / count)
        variance = max(0.0, float(stats["sum_squares"] / count - mean**2))
        summary_rows.append(
            {
                "channel": channel_id,
                "column": column,
                "samples": count,
                "minimum_v": float(stats["minimum"]),
                "maximum_v": float(stats["maximum"]),
                "mean_v": mean,
                "std_v": math.sqrt(variance),
                "near_zero_percent": 100.0 * stats["near_zero"] / count,
                "near_three_v_percent": 100.0 * stats["near_three"] / count,
                "near_five_v_percent": 100.0 * stats["near_five"] / count,
            }
        )

    _write_csv(output_dir / "fase5_validacion_canales_resumen.csv", summary_rows)
    _write_csv(
        output_dir / "fase5_validacion_canales_resumen_temporal.csv",
        temporal_rows,
    )
    time_values = np.concatenate(sampled_times)
    plotted_values = {
        channel_id: np.concatenate(chunks)
        for channel_id, chunks in sampled_values.items()
    }
    plots = _plot_recording(
        time_values,
        plotted_values,
        channel_columns,
        summary_rows,
        output_dir,
    )
    metrics: dict[str, Any] = {
        "input_file": str(input_path),
        "metadata": metadata,
        "sampling_rate_hz": sampling_rate_hz,
        "samples": row_count,
        "sample_index_first": first_index,
        "sample_index_last": previous_index,
        "time_start_s": first_time_s,
        "time_end_s": last_time_s,
        "duration_s": last_time_s - first_time_s,
        "missing_sample_indices": missing_indices,
        "duplicate_or_reversed_sample_indices": duplicate_or_reversed_indices,
        "nonmonotonic_time_steps": nonmonotonic_times,
        "irregular_time_steps": irregular_time_steps,
        "max_time_step_error_s": max_time_step_error_s,
        "time_step_tolerance_s": time_step_tolerance_s,
        "max_time_alignment_error_s": max_time_alignment_error_s,
        "sampling_continuity_valid": (
            missing_indices == 0
            and duplicate_or_reversed_indices == 0
            and nonmonotonic_times == 0
            and irregular_time_steps == 0
        ),
        "channel_summary": summary_rows,
        "time_window_seconds": window_seconds,
        "plot_stride_samples": PLOT_STRIDE,
        "plots": [str(path) for path in plots],
        "interpretation_note": (
            "Las bandas cercanas a 0, 3 y 5 V son indicadores descriptivos. "
            "Sin marcas de etapa en el CSV no se atribuyen automaticamente "
            "a entradas flotantes, sensores conectados ni fallos del hardware."
        ),
    }
    metrics_path = output_dir / "fase5_validacion_canales_metricas.json"
    _write_json(metrics_path, metrics)
    return {
        "samples": row_count,
        "channels": len(channel_columns),
        "sampling_continuity_valid": metrics["sampling_continuity_valid"],
        "summary_csv": str(output_dir / "fase5_validacion_canales_resumen.csv"),
        "temporal_summary_csv": str(
            output_dir / "fase5_validacion_canales_resumen_temporal.csv"
        ),
        "metrics_json": str(metrics_path),
        "plots": [str(path) for path in plots],
    }


def main() -> int:
    arguments = parse_arguments()
    try:
        result = analyze_recording(
            arguments.input,
            arguments.output_dir,
            window_seconds=arguments.window_seconds,
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
