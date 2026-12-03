"""Acquire, assess, and register one point measurement."""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "software" / "sensors_config.yaml"
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "evidence" / "point_measurements.csv"

try:
    from python.scripts.capturar_ventana import acquire_window, load_channel
except ModuleNotFoundError as error:
    if error.name != "python":
        raise
    sys.path.insert(0, str(PROJECT_ROOT))
    from python.scripts.capturar_ventana import acquire_window, load_channel


OUTPUT_FIELDS = (
    "timestamp_utc",
    "channel_id",
    "sensor_type",
    "physical_name",
    "engineering_unit",
    "sampling_rate_hz",
    "window_samples",
    "window_duration_s",
    "estimator",
    "final_value_raw_v",
    "final_value_v",
    "final_value_engineering",
    "iqr_v",
    "sem_v",
    "std_v",
    "range_v",
    "trend_v_per_s",
    "min_v",
    "max_v",
    "max_std_v",
    "max_range_v",
    "max_trend_v_per_s",
    "max_iqr_v",
    "max_dt_relative_error",
    "max_dt_s",
    "dt_nominal_s",
    "dropped_samples",
    "continuous",
    "stable",
    "status",
    "reason",
)
ESTIMATORS = (
    "mean",
    "median",
    "trimmed_mean",
    "iqr_filtered_mean",
    "mad_filtered_mean",
    "mode",
)


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Realiza y registra una medición puntual con estabilidad."
    )
    parser.add_argument("--channel-id", required=True)
    parser.add_argument("--rate", type=float, default=None)
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--estimator", choices=ESTIMATORS, default="mean")
    parser.add_argument("--max-std-v", type=float, required=True)
    parser.add_argument("--max-range-v", type=float, required=True)
    parser.add_argument("--max-trend-v-per-s", type=float, required=True)
    parser.add_argument("--max-iqr-v", type=float, default=None)
    parser.add_argument("--max-dt-relative-error", type=float, default=0.25)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def estimate_value(values: np.ndarray, estimator: str) -> float:
    """Estimate a window's central value with a selectable robust method."""
    data = np.asarray(values, dtype=float)
    if data.ndim != 1 or data.size == 0 or not np.all(np.isfinite(data)):
        raise ValueError("values debe ser un vector no vacío de datos finitos.")
    if estimator not in ESTIMATORS:
        raise ValueError(f"Estimador no soportado: {estimator}.")

    if estimator == "mean":
        return float(np.mean(data))
    if estimator == "median":
        return float(np.median(data))
    if estimator == "trimmed_mean":
        ordered = np.sort(data)
        trim_count = int(np.floor(ordered.size * 0.1))
        trimmed = (
            ordered[trim_count:-trim_count]
            if trim_count and ordered.size - 2 * trim_count > 0
            else ordered
        )
        return float(np.mean(trimmed))
    if estimator == "iqr_filtered_mean":
        q1, q3 = np.quantile(data, (0.25, 0.75))
        spread = q3 - q1
        retained = data[
            (data >= q1 - 1.5 * spread) & (data <= q3 + 1.5 * spread)
        ]
        return float(np.mean(retained)) if retained.size else float(np.median(data))
    if estimator == "mad_filtered_mean":
        center = float(np.median(data))
        mad = float(np.median(np.abs(data - center)))
        if mad == 0:
            retained = data[data == center]
        else:
            limit = 3.0 * 1.4826 * mad
            retained = data[np.abs(data - center) <= limit]
        return float(np.mean(retained)) if retained.size else center

    q1, q3 = np.quantile(data, (0.25, 0.75))
    bin_width = 2.0 * (q3 - q1) / np.cbrt(data.size)
    if not np.isfinite(bin_width) or bin_width <= 0:
        bin_count = max(1, int(np.ceil(np.log2(data.size) + 1)))
    else:
        bin_count = max(1, int(np.ceil(np.ptp(data) / bin_width)))
    counts, edges = np.histogram(data, bins=bin_count)
    mode_bin = int(np.argmax(counts))
    return float((edges[mode_bin] + edges[mode_bin + 1]) / 2.0)


def estimate_standard_error(values: np.ndarray, estimator: str) -> float:
    """Estimate the sampling error for a selected location estimator."""
    data = np.asarray(values, dtype=float)
    if data.ndim != 1 or data.size < 2 or not np.all(np.isfinite(data)):
        raise ValueError("values debe contener al menos dos muestras finitas.")
    if estimator not in ESTIMATORS:
        raise ValueError(f"Estimador no soportado: {estimator}.")
    if estimator == "median":
        robust_scale = 1.4826 * float(
            np.median(np.abs(data - np.median(data)))
        )
        return float(1.2533 * robust_scale / np.sqrt(data.size))
    if estimator == "trimmed_mean":
        ordered = np.sort(data)
        trim_count = int(np.floor(ordered.size * 0.1))
        retained = (
            ordered[trim_count:-trim_count]
            if trim_count and ordered.size - 2 * trim_count > 1
            else ordered
        )
    elif estimator == "iqr_filtered_mean":
        q1, q3 = np.quantile(data, (0.25, 0.75))
        spread = q3 - q1
        retained = data[
            (data >= q1 - 1.5 * spread) & (data <= q3 + 1.5 * spread)
        ]
    elif estimator == "mad_filtered_mean":
        center = float(np.median(data))
        mad = float(np.median(np.abs(data - center)))
        limit = 3.0 * 1.4826 * mad
        retained = (
            data[data == center]
            if mad == 0
            else data[np.abs(data - center) <= limit]
        )
    else:
        retained = data
    if retained.size < 2:
        return 0.0
    return float(np.std(retained, ddof=1) / np.sqrt(retained.size))


def convert_raw_voltage(
    raw_voltage_v: float,
    channel: dict[str, Any],
) -> tuple[float, str]:
    """Convert a raw ADC voltage using calibration stored in channel config."""
    raw_voltage_v = float(raw_voltage_v)
    if not np.isfinite(raw_voltage_v):
        raise ValueError("El voltaje crudo debe ser finito.")
    sensor_type = channel.get("sensor_type")
    if sensor_type == "strain_gauge_bridge":
        gain = float(channel["amplifier_gain"])
        excitation = float(channel["excitation_voltage_v"])
        gauge_factor = float(channel["gauge_factor"])
        offset = float(channel.get("amplifier_offset_v", 0.0))
        if (
            not np.all(np.isfinite([gain, excitation, gauge_factor, offset]))
            or min(gain, excitation, gauge_factor) <= 0
        ):
            raise ValueError("La calibración del puente debe ser positiva.")
        microstrain = (
            4.0
            * (raw_voltage_v - offset)
            / (excitation * gain * gauge_factor)
            * 1e6
        )
        return float(microstrain), str(channel.get("engineering_unit", "ue"))
    if sensor_type == "potentiometer_displacement":
        calibration = channel.get("calibration")
        if not isinstance(calibration, dict):
            raise ValueError("Falta la calibración del potenciómetro.")
        slope = float(calibration["slope_mm_per_v"])
        intercept = float(calibration["intercept_mm"])
        if not np.all(np.isfinite([slope, intercept])):
            raise ValueError("La calibración del potenciómetro debe ser finita.")
        displacement = (
            raw_voltage_v * slope + intercept
        )
        return float(displacement), str(channel.get("engineering_unit", "mm"))
    raise ValueError(f"Tipo de sensor no soportado: {sensor_type}.")


def assess_stability(
    values: np.ndarray,
    *,
    rate: float,
    estimator: str,
    max_std_v: float,
    max_range_v: float,
    max_trend_v_per_s: float,
    max_iqr_v: float | None = None,
    max_dt_relative_error: float = 0.25,
    sample_times_s: np.ndarray | None = None,
    dropped_samples: int = 0,
) -> dict[str, Any]:
    values = np.asarray(values, dtype=float)
    if values.ndim != 1 or values.size < 2 or not np.all(np.isfinite(values)):
        raise ValueError("La ventana debe contener al menos dos muestras finitas.")
    if not np.isfinite(rate) or rate <= 0:
        raise ValueError("La frecuencia de muestreo debe ser positiva.")
    thresholds = [max_std_v, max_range_v, max_trend_v_per_s]
    if max_iqr_v is not None:
        thresholds.append(max_iqr_v)
    if (
        not np.all(np.isfinite(thresholds))
        or max_std_v < 0
        or max_range_v < 0
        or max_trend_v_per_s < 0
        or (max_iqr_v is not None and max_iqr_v < 0)
        or not 0 <= max_dt_relative_error < 1
    ):
        raise ValueError("Los umbrales no pueden ser negativos.")
    if dropped_samples < 0:
        raise ValueError("dropped_samples no puede ser negativo.")

    expected_dt = 1.0 / rate
    sample_times = (
        np.arange(values.size, dtype=float) / rate
        if sample_times_s is None
        else np.asarray(sample_times_s, dtype=float)
    )
    if (
        sample_times.ndim != 1
        or sample_times.size != values.size
        or not np.all(np.isfinite(sample_times))
        or np.any(np.diff(sample_times) <= 0)
    ):
        raise ValueError("sample_times_s debe ser creciente y coincidir con values.")
    intervals = np.diff(sample_times)
    max_dt = float(np.max(intervals))
    max_dt_error = float(np.max(np.abs(intervals - expected_dt) / expected_dt))
    trend_v_per_s = float(np.polyfit(sample_times - sample_times[0], values, 1)[0])
    std_v = float(np.std(values, ddof=1))
    q1, q3 = np.quantile(values, (0.25, 0.75))
    iqr_v = float(q3 - q1)
    sem_v = estimate_standard_error(values, estimator)
    range_v = float(np.ptp(values))
    final_value = estimate_value(values, estimator)
    failures = []
    if std_v > max_std_v:
        failures.append("std_excede_umbral")
    if range_v > max_range_v:
        failures.append("rango_excede_umbral")
    if max_iqr_v is not None and iqr_v > max_iqr_v:
        failures.append("iqr_excede_umbral")
    if abs(trend_v_per_s) > max_trend_v_per_s:
        failures.append("deriva_excede_umbral")
    if max_dt_error > max_dt_relative_error:
        failures.append("hueco_temporal_excede_tolerancia")
    if dropped_samples:
        failures.append("muestras_descartadas_en_buffer")

    return {
        "final_value_v": final_value,
        "iqr_v": iqr_v,
        "sem_v": float(sem_v),
        "std_v": std_v,
        "range_v": range_v,
        "trend_v_per_s": trend_v_per_s,
        "max_dt_s": max_dt,
        "dt_nominal_s": expected_dt,
        "max_dt_relative_error": max_dt_error,
        "dropped_samples": int(dropped_samples),
        "continuous": max_dt_error <= max_dt_relative_error and dropped_samples == 0,
        "stable": not failures,
        "min_v": float(np.min(values)),
        "max_v": float(np.max(values)),
        "status": "accepted" if not failures else "rejected",
        "reason": "ok" if not failures else ";".join(failures),
    }


def append_measurement(
    output: Path,
    *,
    channel: dict[str, Any],
    rate: float,
    values: np.ndarray,
    estimator: str,
    thresholds: dict[str, float],
    result: dict[str, Any],
) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    exists = output.exists() and output.stat().st_size > 0
    row = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "channel_id": channel["id"],
        "sensor_type": channel.get("sensor_type", ""),
        "physical_name": channel["physical_name"],
        "engineering_unit": channel.get("engineering_unit", "V"),
        "sampling_rate_hz": rate,
        "window_samples": values.size,
        "window_duration_s": values.size / rate,
        "estimator": estimator,
        "final_value_raw_v": result["final_value_v"],
        "final_value_engineering": convert_raw_voltage(
            result["final_value_v"], channel
        )[0],
        "max_std_v": thresholds["max_std_v"],
        "max_range_v": thresholds["max_range_v"],
        "max_trend_v_per_s": thresholds["max_trend_v_per_s"],
        "max_iqr_v": thresholds.get("max_iqr_v"),
        "max_dt_relative_error": thresholds.get("max_dt_relative_error", 0.25),
        **result,
    }
    with output.open("a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=OUTPUT_FIELDS)
        if not exists:
            writer.writeheader()
        writer.writerow(row)


def main() -> int:
    arguments = parse_arguments()
    try:
        if arguments.samples <= 1:
            raise ValueError("--samples debe ser mayor que uno.")
        if arguments.rate is not None and arguments.rate <= 0:
            raise ValueError("--rate debe ser positiva.")
        device_name, channel, configured_rate = load_channel(
            arguments.config, arguments.channel_id
        )
        rate = (
            float(arguments.rate)
            if arguments.rate is not None
            else configured_rate
        )
        values = acquire_window(
            device_name,
            channel,
            rate=rate,
            samples=arguments.samples,
        )
        result = assess_stability(
            values,
            rate=rate,
            estimator=arguments.estimator,
            max_std_v=arguments.max_std_v,
            max_range_v=arguments.max_range_v,
            max_trend_v_per_s=arguments.max_trend_v_per_s,
            max_iqr_v=arguments.max_iqr_v,
            max_dt_relative_error=arguments.max_dt_relative_error,
        )
        append_measurement(
            arguments.output,
            channel=channel,
            rate=rate,
            values=values,
            estimator=arguments.estimator,
            thresholds={
                "max_std_v": arguments.max_std_v,
                "max_range_v": arguments.max_range_v,
                "max_trend_v_per_s": arguments.max_trend_v_per_s,
                "max_iqr_v": arguments.max_iqr_v,
                "max_dt_relative_error": arguments.max_dt_relative_error,
            },
            result=result,
        )
        print(
            f"{result['status'].upper()}: {channel['id']} = "
            f"{result['final_value_v']:.9g} V ({result['reason']})"
        )
    except (FileNotFoundError, OSError, ValueError, RuntimeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
