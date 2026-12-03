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


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INPUT = PROJECT_ROOT / "data" / "raw_samples" / "potentiometer_calibration.csv"
DEFAULT_CONFIG = PROJECT_ROOT / "software" / "sensors_config.yaml"
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "evidence" / "potentiometer_calibration_results.json"


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Calcula pendiente, intercepto, R2 e histeresis."
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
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
        "max_absolute_residual_mm": float(np.max(np.abs(y - predicted))),
        "conforms": bool(
            r_squared >= 0.9995
            and (100.0 * hysteresis_mm / span if span > 0 else 0.0) < 0.5
        ),
    }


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
        report = {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "criteria": {"r_squared_min": 0.9995, "hysteresis_percent_max": 0.5},
            "results": results,
        }
        arguments.output.write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        if arguments.update_config:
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
