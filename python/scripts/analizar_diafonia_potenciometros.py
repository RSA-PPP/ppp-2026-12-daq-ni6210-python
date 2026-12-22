"""Summarize and plot simultaneous potentiometer cross-talk captures."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INPUT = (
    PROJECT_ROOT
    / "data"
    / "raw_samples"
    / "potentiometers_multichannel_crosstalk.csv"
)
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data" / "evidence" / "fase5"
CHANNEL_COLUMN_PATTERN = re.compile(r"^(CH\d+_POT\d+)_V$")


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Analiza capturas simultaneas de diafonia de potenciometros."
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    return parser.parse_args()


def discover_channel_columns(frame: pd.DataFrame) -> dict[str, str]:
    result = {
        match.group(1): column
        for column in frame.columns
        if (match := CHANNEL_COLUMN_PATTERN.fullmatch(column))
    }
    if len(result) != 12:
        raise ValueError(
            f"El CSV debe contener 12 columnas de voltaje CHxx_POTx_V; "
            f"se encontraron {len(result)}."
        )
    return result


def _numeric_values(frame: pd.DataFrame, column: str, label: str) -> np.ndarray:
    values = pd.to_numeric(frame[column], errors="coerce").to_numpy(dtype=float)
    if values.size < 2 or not np.all(np.isfinite(values)):
        raise ValueError(f"{label}: se requieren al menos dos muestras finitas.")
    return values


def analyze_trial(
    trial: pd.DataFrame, channel_columns: dict[str, str]
) -> list[dict[str, object]]:
    required = {
        "run_id",
        "trial_index",
        "source_channel",
        "victim_channel_ids",
        "phase",
        "sampling_rate_hz",
        "sample_index",
        "time_s",
    }
    if not required.issubset(trial.columns):
        raise ValueError(
            "Faltan columnas de metadatos: "
            + ", ".join(sorted(required - set(trial.columns)))
        )
    source_id = str(trial["source_channel"].iloc[0])
    if source_id not in channel_columns:
        raise ValueError(f"Fuente desconocida en la captura: {source_id}.")
    baseline = trial[trial["phase"] == "baseline"]
    movement = trial[trial["phase"] == "movement"]
    if baseline.empty or movement.empty:
        raise ValueError(
            f"Ensayo {source_id} incompleto: se requieren baseline y movement."
        )
    victim_ids = [
        item
        for item in str(trial["victim_channel_ids"].iloc[0]).split(";")
        if item
    ]
    if not victim_ids:
        victim_ids = [item for item in channel_columns if item != source_id]
    unknown_victims = sorted(set(victim_ids) - set(channel_columns))
    if unknown_victims:
        raise ValueError(f"Victimas desconocidas: {', '.join(unknown_victims)}.")

    source_values = _numeric_values(
        movement, channel_columns[source_id], f"{source_id}/movement"
    )
    source_range = float(np.ptp(source_values))
    if source_range <= np.finfo(float).eps:
        raise ValueError(f"{source_id}: la fuente no vario durante la fase movement.")

    rows = []
    for victim_id in victim_ids:
        base_values = _numeric_values(
            baseline, channel_columns[victim_id], f"{victim_id}/baseline"
        )
        movement_values = _numeric_values(
            movement, channel_columns[victim_id], f"{victim_id}/movement"
        )
        if movement_values.size != source_values.size:
            raise ValueError(
                f"{victim_id}: longitud distinta a la captura de la fuente."
            )
        slope, intercept = np.polyfit(source_values, movement_values, 1)
        fitted = slope * source_values + intercept
        residual_sum = float(np.sum((movement_values - fitted) ** 2))
        total_sum = float(
            np.sum((movement_values - np.mean(movement_values)) ** 2)
        )
        r_squared = (
            1.0 - residual_sum / total_sum if total_sum > 0 else None
        )
        coupling_db = (
            20.0 * math.log10(abs(float(slope)))
            if abs(float(slope)) > np.finfo(float).tiny
            else None
        )
        rows.append(
            {
                "run_id": str(trial["run_id"].iloc[0]),
                "trial_index": int(trial["trial_index"].iloc[0]),
                "source_channel": source_id,
                "victim_channel": victim_id,
                "sampling_rate_hz": float(
                    pd.to_numeric(trial["sampling_rate_hz"]).iloc[0]
                ),
                "baseline_samples": int(len(baseline)),
                "movement_samples": int(len(movement)),
                "source_range_v": source_range,
                "victim_baseline_mean_v": float(np.mean(base_values)),
                "victim_baseline_std_v": float(np.std(base_values, ddof=1)),
                "victim_movement_mean_v": float(np.mean(movement_values)),
                "victim_movement_std_v": float(np.std(movement_values, ddof=1)),
                "victim_movement_range_v": float(np.ptp(movement_values)),
                "victim_mean_change_v": float(
                    np.mean(movement_values) - np.mean(base_values)
                ),
                "coupling_slope_v_per_v": float(slope),
                "coupling_db": coupling_db,
                "coupling_r_squared": r_squared,
            }
        )
    return rows


def plot_trial(
    trial: pd.DataFrame,
    channel_columns: dict[str, str],
    output: Path,
) -> None:
    source_id = str(trial["source_channel"].iloc[0])
    baseline = trial[trial["phase"] == "baseline"]
    movement = trial[trial["phase"] == "movement"]
    channel_ids = list(channel_columns)
    figure, axes = plt.subplots(4, 3, figsize=(15, 11), sharex=True)
    for axis, channel_id in zip(axes.flat, channel_ids):
        column = channel_columns[channel_id]
        for phase_frame, label, color in (
            (baseline, "Linea base", "tab:blue"),
            (movement, "Movimiento", "tab:orange"),
        ):
            times = pd.to_numeric(phase_frame["time_s"]).to_numpy(dtype=float)
            values = pd.to_numeric(phase_frame[column]).to_numpy(dtype=float)
            axis.plot(times, values, label=label, color=color, linewidth=0.8)
        axis.set_title(channel_id)
        axis.set_ylabel("V")
        axis.grid(True, alpha=0.25)
    for axis in axes[-1, :]:
        axis.set_xlabel("Tiempo dentro de fase (s)")
    axes.flat[0].legend(fontsize="small")
    figure.suptitle(
        f"Captura simultanea de potenciometros; fuente movil: {source_id}"
    )
    figure.tight_layout()
    output.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output, dpi=300)
    plt.close(figure)


def plot_coupling_heatmap(
    summary: pd.DataFrame,
    channel_ids: list[str],
    run_id: str,
    output: Path,
) -> None:
    matrix = np.full((len(channel_ids), len(channel_ids)), np.nan, dtype=float)
    indexes = {channel_id: index for index, channel_id in enumerate(channel_ids)}
    for row in summary[summary["run_id"] == run_id].itertuples():
        value = row.coupling_db
        if pd.notna(value):
            matrix[indexes[row.source_channel], indexes[row.victim_channel]] = float(
                value
            )
    figure, axis = plt.subplots(figsize=(11, 9))
    image = axis.imshow(matrix, cmap="viridis", aspect="auto")
    axis.set_xticks(range(len(channel_ids)), channel_ids, rotation=45, ha="right")
    axis.set_yticks(range(len(channel_ids)), channel_ids)
    axis.set_xlabel("Canal victima")
    axis.set_ylabel("Canal fuente")
    axis.set_title(
        f"Pendiente de acoplamiento fuente-victima (dB), sesion {run_id}"
    )
    figure.colorbar(image, ax=axis, label="20 log10(|pendiente V/V|)")
    figure.tight_layout()
    figure.savefig(output, dpi=300)
    plt.close(figure)


def run_analysis(input_path: Path, output_dir: Path) -> dict[str, object]:
    frame = pd.read_csv(input_path)
    channel_columns = discover_channel_columns(frame)
    if not {"run_id", "trial_index", "source_channel", "phase"}.issubset(
        frame.columns
    ):
        raise ValueError("El CSV no contiene identificadores de sesion/ensayo/fase.")
    output_dir.mkdir(parents=True, exist_ok=True)
    all_rows = []
    for keys, trial in frame.groupby(
        ["run_id", "trial_index", "source_channel"], sort=False
    ):
        rows = analyze_trial(trial, channel_columns)
        all_rows.extend(rows)
        run_id, trial_index, source_id = keys
        plot_trial(
            trial,
            channel_columns,
            output_dir
            / f"{str(run_id)}_{str(source_id).lower()}_ensayo{int(trial_index)}.png",
        )
    summary = pd.DataFrame(all_rows)
    summary.to_csv(output_dir / "fase5_diafonia_resumen.csv", index=False)
    for run_id in summary["run_id"].unique():
        plot_coupling_heatmap(
            summary,
            list(channel_columns),
            str(run_id),
            output_dir / f"{run_id}_diafonia_acoplamiento.png",
        )
    return {
        "trials_analyzed": int(
            summary[["run_id", "trial_index", "source_channel"]]
            .drop_duplicates()
            .shape[0]
        ),
        "source_victim_pairs": len(summary),
        "summary_csv": str(output_dir / "fase5_diafonia_resumen.csv"),
        "evidence_dir": str(output_dir),
    }


def main() -> int:
    arguments = parse_arguments()
    try:
        result = run_analysis(arguments.input, arguments.output_dir)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
