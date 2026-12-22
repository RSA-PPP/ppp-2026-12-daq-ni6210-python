"""Fit potentiometer calibration curves and optionally update the YAML."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INPUT = PROJECT_ROOT / "data" / "raw_samples" / "potentiometer_calibration.csv"
DEFAULT_CONFIG = PROJECT_ROOT / "software" / "sensors_config.yaml"
DEFAULT_EVIDENCE_DIR = PROJECT_ROOT / "data" / "evidence" / "fase5"
DEFAULT_OUTPUT = DEFAULT_EVIDENCE_DIR / "potentiometer_calibration_results.json"
DEFAULT_CSV_OUTPUT = DEFAULT_EVIDENCE_DIR / "potentiometer_calibration_summary.csv"
DEFAULT_POINTS_OUTPUT = DEFAULT_EVIDENCE_DIR / "potentiometer_calibration_points.csv"


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Calcula pendiente, intercepto, R2 e histeresis."
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--csv-output", type=Path, default=DEFAULT_CSV_OUTPUT)
    parser.add_argument("--points-output", type=Path, default=DEFAULT_POINTS_OUTPUT)
    parser.add_argument("--plot-dir", type=Path, default=DEFAULT_EVIDENCE_DIR)
    parser.add_argument("--channel-id", help="Procesa solo este canal.")
    parser.add_argument(
        "--update-config",
        action="store_true",
        help="Actualiza solo slope_mm_per_v e intercept_mm, con respaldo.",
    )
    return parser.parse_args()


def fit_channel(rows: pd.DataFrame, channel_id: str) -> dict[str, Any]:
    subset = rows[rows["channel_id"] == channel_id].copy()
    required = {"displacement_mm", "voltage_mean_v", "direction"}
    if len(subset) < 3 or not required.issubset(subset.columns):
        raise ValueError(f"{channel_id}: faltan columnas o puntos de calibracion.")
    subset = subset.dropna(subset=list(required))
    if subset["voltage_mean_v"].nunique() < 2:
        raise ValueError(f"{channel_id}: se requieren al menos dos voltajes distintos.")

    x = subset["voltage_mean_v"].to_numpy(dtype=float)
    y = subset["displacement_mm"].to_numpy(dtype=float)
    if not np.all(np.isfinite(x)) or not np.all(np.isfinite(y)):
        raise ValueError(f"{channel_id}: hay valores no finitos.")
    slope, intercept = np.polyfit(x, y, 1)
    predicted = slope * x + intercept
    ss_res = float(np.sum((y - predicted) ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    r_squared = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0

    grouped = subset.groupby("displacement_mm")["voltage_mean_v"].mean()
    hysteresis_mm = 0.0
    for displacement in grouped.index:
        up = subset[
            (subset["displacement_mm"] == displacement)
            & (subset["direction"] == "up")
        ]["voltage_mean_v"]
        down = subset[
            (subset["displacement_mm"] == displacement)
            & (subset["direction"] == "down")
        ]["voltage_mean_v"]
        if not up.empty and not down.empty:
            hysteresis_mm = max(
                hysteresis_mm,
                abs(float(slope) * (float(up.mean()) - float(down.mean()))),
            )
    span = float(y.max() - y.min())
    residuals = y - predicted
    repeated_groups = []
    for _, group in subset.groupby(["displacement_mm", "direction"]):
        if len(group) < 2:
            continue
        estimated_positions = (
            float(slope) * group["voltage_mean_v"].to_numpy(dtype=float)
            + float(intercept)
        )
        repeated_groups.append(
            {
                "std_mm": float(np.std(estimated_positions, ddof=1)),
                "range_mm": float(np.ptp(estimated_positions)),
            }
        )
    repeatability_std_mm = (
        max(group["std_mm"] for group in repeated_groups)
        if repeated_groups
        else None
    )
    repeatability_range_mm = (
        max(group["range_mm"] for group in repeated_groups)
        if repeated_groups
        else None
    )
    return {
        "channel_id": channel_id,
        "points": int(len(subset)),
        "slope_mm_per_v": float(slope),
        "intercept_mm": float(intercept),
        "r_squared": float(r_squared),
        "hysteresis_mm": float(hysteresis_mm),
        "hysteresis_percent_full_scale": float(
            100.0 * hysteresis_mm / span if span > 0 else 0.0
        ),
        "max_absolute_residual_mm": float(np.max(np.abs(residuals))),
        "nonlinearity_percent_full_scale": float(
            100.0 * np.max(np.abs(residuals)) / span if span > 0 else 0.0
        ),
        "repeatability_groups": len(repeated_groups),
        "repeatability_std_mm": repeatability_std_mm,
        "repeatability_range_mm": repeatability_range_mm,
        "repeatability_evaluated": bool(repeated_groups),
        "conforms": bool(
            r_squared >= 0.9995
            and (100.0 * hysteresis_mm / span if span > 0 else 0.0) < 0.5
        ),
    }


def plot_channel(
    rows: pd.DataFrame, result: dict[str, Any], output: Path
) -> pd.DataFrame:
    subset = rows[rows["channel_id"] == result["channel_id"]].copy()
    voltage = subset["voltage_mean_v"].to_numpy(dtype=float)
    displacement = subset["displacement_mm"].to_numpy(dtype=float)
    fitted = result["slope_mm_per_v"] * voltage + result["intercept_mm"]
    subset["fitted_displacement_mm"] = fitted
    subset["residual_mm"] = displacement - fitted

    output.parent.mkdir(parents=True, exist_ok=True)
    figure, (axis, residual_axis) = plt.subplots(
        2, 1, figsize=(9, 8), sharex=True, gridspec_kw={"height_ratios": [3, 1]}
    )
    for direction, marker, color in (
        ("up", "o", "tab:blue"),
        ("down", "s", "tab:orange"),
    ):
        directional = subset[subset["direction"] == direction]
        if directional.empty:
            continue
        x = directional["voltage_mean_v"].to_numpy(dtype=float)
        y = directional["displacement_mm"].to_numpy(dtype=float)
        xerr = (
            pd.to_numeric(directional["voltage_std_v"], errors="coerce").to_numpy(
                dtype=float
            )
            if "voltage_std_v" in directional
            else None
        )
        axis.errorbar(
            x,
            y,
            xerr=xerr,
            fmt=marker,
            color=color,
            capsize=3,
            label=f"Recorrido {direction}",
        )
        residual_axis.scatter(
            x,
            directional["residual_mm"].to_numpy(dtype=float),
            marker=marker,
            color=color,
            label=direction,
        )

    x_fit = np.linspace(float(np.min(voltage)), float(np.max(voltage)), 200)
    axis.plot(
        x_fit,
        result["slope_mm_per_v"] * x_fit + result["intercept_mm"],
        color="black",
        label="Ajuste lineal",
    )
    axis.set_title(
        f"{result['channel_id']}: k={result['slope_mm_per_v']:.6g} mm/V, "
        f"R²={result['r_squared']:.6f}"
    )
    axis.set_ylabel("Desplazamiento de referencia (mm)")
    axis.grid(True, alpha=0.3)
    axis.legend()
    residual_axis.axhline(0.0, color="black", linewidth=0.8)
    residual_axis.set_xlabel("Voltaje medio (V)")
    residual_axis.set_ylabel("Residuo (mm)")
    residual_axis.grid(True, alpha=0.3)
    figure.tight_layout()
    figure.savefig(output, dpi=300)
    plt.close(figure)
    return subset


def update_config(config_path: Path, results: list[dict[str, Any]]) -> Path:
    with config_path.open("r", encoding="utf-8") as file:
        configuration = yaml.safe_load(file) or {}
    result_by_id = {result["channel_id"]: result for result in results}
    for channel in configuration.get("channels", []):
        if isinstance(channel, dict) and channel.get("id") in result_by_id:
            result = result_by_id[channel["id"]]
            calibration = channel.setdefault("calibration", {})
            calibration["slope_mm_per_v"] = result["slope_mm_per_v"]
            calibration["intercept_mm"] = result["intercept_mm"]
    backup = config_path.with_suffix(config_path.suffix + ".bak")
    shutil.copy2(config_path, backup)
    temporary = config_path.with_suffix(config_path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as file:
        yaml.safe_dump(configuration, file, sort_keys=False, allow_unicode=False)
    temporary.replace(config_path)
    return backup


def main() -> int:
    arguments = parse_arguments()
    try:
        frame = pd.read_csv(arguments.input)
        if "channel_id" not in frame.columns:
            raise ValueError("El CSV no contiene channel_id.")
        channel_ids = (
            [arguments.channel_id]
            if arguments.channel_id
            else sorted(frame["channel_id"].dropna().unique())
        )
        results = [fit_channel(frame, channel_id) for channel_id in channel_ids]
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.csv_output.parent.mkdir(parents=True, exist_ok=True)
        arguments.points_output.parent.mkdir(parents=True, exist_ok=True)
        arguments.plot_dir.mkdir(parents=True, exist_ok=True)
        point_frames = []
        for result in results:
            point_frames.append(
                plot_channel(
                    frame,
                    result,
                    arguments.plot_dir
                    / f"{result['channel_id'].lower()}_calibracion.png",
                )
            )
        pd.DataFrame(results).to_csv(arguments.csv_output, index=False)
        pd.concat(point_frames, ignore_index=True).to_csv(
            arguments.points_output, index=False
        )
        report = {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "criteria": {
                "r_squared_min": 0.9995,
                "hysteresis_percent_max": 0.5,
                "repeatability": (
                    "Se reporta solo cuando existen mediciones repetidas en la misma "
                    "posicion y sentido; no se aplica umbral automatico."
                ),
            },
            "results": results,
        }
        arguments.output.write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        if arguments.update_config:
            rejected = [
                result["channel_id"]
                for result in results
                if not result["conforms"]
            ]
            if rejected:
                raise ValueError(
                    "No se actualizo la configuracion: canales no conformes: "
                    + ", ".join(rejected)
                )
            backup = update_config(arguments.config, results)
            print(f"Configuracion actualizada. Respaldo: {backup}")
        for result in results:
            print(
                f"{result['channel_id']}: k={result['slope_mm_per_v']:.9g}, "
                f"b={result['intercept_mm']:.9g}, R2={result['r_squared']:.6f}, "
                f"histeresis={result['hysteresis_percent_full_scale']:.4f}% "
                f"({'CONFORME' if result['conforms'] else 'NO CONFORME'})"
            )
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
