"""Single configurable entry point for phase 4 point measurements."""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
import time
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "software" / "sensors_config.yaml"
DEFAULT_PROFILE = PROJECT_ROOT / "data" / "evidence" / "fase4_profile.yaml"
DEFAULT_RAW = PROJECT_ROOT / "data" / "raw_samples" / "fase4_windows.csv"
DEFAULT_RESULTS = PROJECT_ROOT / "data" / "evidence" / "fase4_results.csv"
DEFAULT_PLOTS = PROJECT_ROOT / "data" / "evidence"
DEFAULT_POINT_WINDOWS = PROJECT_ROOT / "data" / "raw_samples" / "point_measurement_windows.csv"
DEFAULT_STABILITY_DIR = PROJECT_ROOT / "data" / "raw_samples" / "fase4_estabilidad_temporal"
DEFAULT_EVIDENCE_DIR = PROJECT_ROOT / "data" / "evidence" / "fase4"
DEFAULT_WINDOW_SIZES = (50, 100, 250, 500, 1000, 2000, 5000)
CHANNEL_COLUMNS = {
    "CH01": "Voltaje_ai0_DIFF_V",
    "CH02": "ai1_DIFF_V",
    "CH03_POT1": "ai2_RSE_V",
}

try:
    from python.scripts.capturar_ventana import load_channel
    from python.scripts.medir_puntual import (
        ESTIMATORS,
        assess_stability,
        convert_raw_voltage,
        estimate_value,
        estimate_standard_error,
    )
    from software.daq_core.config_loader import ConfigLoader
    from software.daq_core.data_engine import DataEngine
    from software.daq_core.device_manager import DeviceManager
    from software.daq_core.raw_csv_io import read_raw_csv
except ModuleNotFoundError as error:
    if error.name not in {"python", "software"}:
        raise
    sys.path.insert(0, str(PROJECT_ROOT))
    from python.scripts.capturar_ventana import load_channel
    from python.scripts.medir_puntual import (
        ESTIMATORS,
        assess_stability,
        convert_raw_voltage,
        estimate_value,
        estimate_standard_error,
    )
    from software.daq_core.config_loader import ConfigLoader
    from software.daq_core.data_engine import DataEngine
    from software.daq_core.device_manager import DeviceManager
    from software.daq_core.raw_csv_io import read_raw_csv


RAW_FIELDS = (
    "run_id",
    "timestamp_utc",
    "channel_id",
    "sensor_type",
    "physical_name",
    "sampling_rate_hz",
    "window_samples",
    "sample_index",
    "voltage_v",
)
RESULT_FIELDS = (
    "run_id",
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
    "reference_displacement_mm",
    "reference_error_mm",
    "dispersion_std_v",
    "dispersion_iqr_v",
    "dispersion_std_engineering",
    "dispersion_iqr_engineering",
    "sem_v",
    "trend_v_per_s",
    "max_dt_s",
    "dt_nominal_s",
    "max_dt_relative_error",
    "continuous",
    "dropped_samples",
    "stable",
    "reason",
    "std_v",
    "range_v",
    "iqr_v",
    "min_v",
    "max_v",
    "max_std_v",
    "max_range_v",
    "max_trend_v_per_s",
    "max_iqr_v",
    "max_dt_relative_error_allowed",
    "status",
    "potentiometer_subject",
    "random_seed",
)


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ejecuta la medición puntual consolidada de la fase 4."
    )
    parser.add_argument("--mode", choices=("live", "analyze"), default="live")
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument(
        "--pot-channel",
        default=None,
        help="random o ID de un potenciometro configurado.",
    )
    parser.add_argument("--rate", type=float, default=None)
    parser.add_argument("--samples", type=int, default=None)
    parser.add_argument("--samples-per-read", type=int, default=None)
    parser.add_argument("--read-timeout-s", type=float, default=None)
    parser.add_argument("--estimator", choices=ESTIMATORS, default=None)
    parser.add_argument(
        "--reference-displacement-mm",
        type=float,
        default=None,
        help="Desplazamiento independiente de referencia para validar el potenciómetro.",
    )
    parser.add_argument("--max-std-v", type=float, default=None)
    parser.add_argument("--max-range-v", type=float, default=None)
    parser.add_argument("--max-trend-v-per-s", type=float, default=None)
    parser.add_argument("--max-iqr-v", type=float, default=None)
    parser.add_argument("--max-dt-relative-error", type=float, default=None)
    parser.add_argument("--random-seed", type=int, default=None)
    parser.add_argument("--data-mode", choices=("append", "replace"), default=None)
    parser.add_argument(
        "--save-profile",
        action="store_true",
        help="Guarda los parámetros resueltos en el perfil YAML.",
    )
    parser.add_argument("--raw-output", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--results-output", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--plot-dir", type=Path, default=DEFAULT_PLOTS)
    parser.add_argument("--point-input", type=Path, default=DEFAULT_POINT_WINDOWS)
    parser.add_argument("--stability-dir", type=Path, default=DEFAULT_STABILITY_DIR)
    parser.add_argument("--evidence-dir", type=Path, default=DEFAULT_EVIDENCE_DIR)
    parser.add_argument(
        "--update-profile",
        action="store_true",
        help="Actualiza el perfil con el método y la ventana elegidos por la evidencia.",
    )
    return parser.parse_args()


def load_profile(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    with path.open("r", encoding="utf-8") as file:
        profile = yaml.safe_load(file) or {}
    if not isinstance(profile, dict):
        raise ValueError("El perfil YAML debe contener un mapa de parámetros.")
    return profile


def resolve_parameters(arguments: argparse.Namespace, profile: dict[str, Any]) -> dict[str, Any]:
    def value(name: str, default: Any = None) -> Any:
        argument = getattr(arguments, name)
        return argument if argument is not None else profile.get(name, default)

    strain_channels = profile.get("strain_channels", ["CH01", "CH02"])
    if (
        not isinstance(strain_channels, list)
        or len(strain_channels) != 2
        or not all(isinstance(channel_id, str) for channel_id in strain_channels)
    ):
        raise ValueError("strain_channels debe contener exactamente dos IDs.")

    criteria = profile.get("stability", {})
    if not isinstance(criteria, dict):
        raise ValueError("stability debe ser un mapa de umbrales.")

    def threshold(name: str, legacy_name: str | None = None) -> Any:
        argument = getattr(arguments, name)
        if argument is not None:
            return argument
        if name in criteria:
            return criteria[name]
        if legacy_name and legacy_name in profile:
            return profile[legacy_name]
        return None

    parameters = {
        "strain_channels": strain_channels,
        "pot_channel": value("pot_channel", "random"),
        "rate": value("rate"),
        "samples": value("samples"),
        "estimator": value("estimator", "mean"),
        "samples_per_read": value("samples_per_read"),
        "read_timeout_s": value("read_timeout_s"),
        "max_std_v": threshold("max_std_v"),
        "max_range_v": threshold("max_range_v"),
        "max_trend_v_per_s": threshold("max_trend_v_per_s"),
        "max_iqr_v": threshold("max_iqr_v"),
        "max_dt_relative_error": threshold("max_dt_relative_error"),
        "random_seed": value("random_seed"),
        "data_mode": value("data_mode", "append"),
    }
    if parameters["rate"] is not None and (
        not np.isfinite(float(parameters["rate"]))
        or float(parameters["rate"]) <= 0
    ):
        raise ValueError("rate debe ser positiva y finita.")
    if parameters["samples"] is None or int(parameters["samples"]) <= 1:
        raise ValueError("samples debe ser mayor que uno.")
    if parameters["estimator"] not in ESTIMATORS:
        raise ValueError("estimator debe ser uno de los métodos soportados.")
    if parameters["samples_per_read"] is not None and int(
        parameters["samples_per_read"]
    ) <= 0:
        raise ValueError("samples_per_read debe ser positivo.")
    if parameters["read_timeout_s"] is not None and float(
        parameters["read_timeout_s"]
    ) <= 0:
        raise ValueError("read_timeout_s debe ser positivo.")
    for name in (
        "max_std_v",
        "max_range_v",
        "max_trend_v_per_s",
        "max_iqr_v",
        "max_dt_relative_error",
    ):
        if (
            parameters[name] is None
            or not np.isfinite(float(parameters[name]))
            or float(parameters[name]) < 0
        ):
            raise ValueError(f"{name} debe definirse y no puede ser negativo.")
    if float(parameters["max_dt_relative_error"]) >= 1:
        raise ValueError("max_dt_relative_error debe ser menor que uno.")
    if parameters["pot_channel"] != "random" and not isinstance(
        parameters["pot_channel"], str
    ):
        raise ValueError("pot_channel debe ser 'random' o un ID de potenciometro.")
    return parameters


def choose_potentiometer(
    config_path: Path, selection: str, seed: int | None
) -> tuple[str, int | None]:
    with config_path.open("r", encoding="utf-8") as file:
        configuration = yaml.safe_load(file) or {}
    potentiometers = [
        channel["id"]
        for channel in configuration.get("channels", [])
        if isinstance(channel, dict)
        and channel.get("sensor_type") == "potentiometer_displacement"
    ]
    if not potentiometers:
        raise ValueError("No hay canales potenciométricos configurados.")
    if selection == "random":
        generator = random.Random(seed)
        return generator.choice(potentiometers), seed
    if selection not in potentiometers:
        raise ValueError(f"{selection} no es un canal potenciométrico configurado.")
    return selection, seed


def write_rows(path: Path, fields: tuple[str, ...], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def append_rows(
    path: Path, fields: tuple[str, ...], rows: list[dict[str, Any]], mode: str
) -> None:
    if mode == "replace" or not path.exists():
        write_rows(path, fields, rows)
        return
    with path.open("a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writerows(rows)


def save_profile(path: Path, parameters: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(parameters, sort_keys=False, allow_unicode=False),
        encoding="utf-8",
    )


def plot_run(
    path: Path,
    run_id: str,
    traces: list[tuple[str, np.ndarray]],
    rate: float,
    results: list[dict[str, Any]],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    time_axis = np.arange(traces[0][1].size, dtype=float) / rate
    figure, axis = plt.subplots(figsize=(11, 6))
    for channel_id, values in traces:
        axis.plot(time_axis, values, label=channel_id, linewidth=0.9)
    axis.set_title(f"Fase 4 - medición puntual - {run_id}")
    axis.set_xlabel("Tiempo (s)")
    axis.set_ylabel("Voltaje (V)")
    axis.grid(True)
    axis.legend()
    figure.tight_layout()
    figure.savefig(path, dpi=300)
    plt.close(figure)


def acquire_data_engine_window(
    config_path: Path,
    channel_ids: list[str],
    *,
    rate: float,
    samples: int,
    samples_per_read: int,
    read_timeout_s: float,
) -> tuple[dict[str, np.ndarray], int]:
    if samples_per_read <= 0 or read_timeout_s <= 0:
        raise ValueError("samples_per_read y read_timeout_s deben ser positivos.")
    loader = ConfigLoader(str(config_path))
    manager = DeviceManager(
        config_loader=loader,
        samples_per_channel=samples_per_read,
        sampling_rate_hz=rate,
    )
    engine = DataEngine(
        manager,
        buffer_capacity=max(samples * 2, samples_per_read * 2),
        samples_per_read=samples_per_read,
        read_timeout=read_timeout_s,
    )
    engine.start()
    try:
        configured_ids = [channel.id for channel in loader.channels]
        missing = [channel_id for channel_id in channel_ids if channel_id not in configured_ids]
        if missing:
            raise ValueError(f"Canales no configurados: {', '.join(missing)}.")
        timeout = max(read_timeout_s * 3.0, samples / rate * 4.0)
        deadline = time.monotonic() + timeout
        while engine.buffer.available_samples < samples:
            engine.raise_if_failed()
            if engine.buffer.dropped_samples:
                raise RuntimeError("DataEngine descartó muestras antes de completar la ventana.")
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"No se recibieron {samples} muestras en {timeout:.2f} s."
                )
            time.sleep(min(0.01, 1.0 / rate))
        engine.raise_if_failed()
        channel_data = engine.read(samples)
        if channel_data.shape != (len(configured_ids), samples):
            raise RuntimeError(
                f"DataEngine devolvió forma {channel_data.shape}; "
                f"se esperaba ({len(configured_ids)}, {samples})."
            )
        dropped_samples = engine.buffer.dropped_samples
        indices = {channel_id: index for index, channel_id in enumerate(configured_ids)}
        return {
            channel_id: channel_data[indices[channel_id]].copy()
            for channel_id in channel_ids
        }, dropped_samples
    finally:
        engine.close()


def build_measurement_record(
    channel_id: str,
    channel: dict[str, Any],
    values: np.ndarray,
    *,
    rate: float,
    estimator: str,
    criteria: dict[str, float],
    sample_times_s: np.ndarray | None = None,
    dropped_samples: int = 0,
) -> dict[str, Any]:
    result = assess_stability(
        values,
        rate=rate,
        estimator=estimator,
        max_std_v=criteria["max_std_v"],
        max_range_v=criteria["max_range_v"],
        max_trend_v_per_s=criteria["max_trend_v_per_s"],
        max_iqr_v=criteria["max_iqr_v"],
        max_dt_relative_error=criteria["max_dt_relative_error"],
        sample_times_s=sample_times_s,
        dropped_samples=dropped_samples,
    )
    engineering_value, engineering_unit = convert_raw_voltage(
        result["final_value_v"],
        channel,
    )
    if channel.get("sensor_type") == "strain_gauge_bridge":
        engineering_scale = (
            4.0e6
            / (
                float(channel["excitation_voltage_v"])
                * float(channel["amplifier_gain"])
                * float(channel["gauge_factor"])
            )
        )
    elif channel.get("sensor_type") == "potentiometer_displacement":
        engineering_scale = float(channel["calibration"]["slope_mm_per_v"])
    else:
        engineering_scale = 1.0
    return {
        "channel_id": channel_id,
        "sensor_type": channel.get("sensor_type", ""),
        "physical_name": channel.get("physical_name", ""),
        "engineering_unit": engineering_unit,
        "sampling_rate_hz": rate,
        "window_samples": int(values.size),
        "window_duration_s": float(values.size / rate),
        "estimator": estimator,
        "final_value_raw_v": result["final_value_v"],
        "final_value_v": result["final_value_v"],
        "final_value_engineering": engineering_value,
        "dispersion_std_v": result["std_v"],
        "dispersion_iqr_v": result["iqr_v"],
        "dispersion_std_engineering": result["std_v"] * abs(engineering_scale),
        "dispersion_iqr_engineering": result["iqr_v"] * abs(engineering_scale),
        "sem_v": result["sem_v"],
        "trend_v_per_s": result["trend_v_per_s"],
        "max_dt_s": result["max_dt_s"],
        "dt_nominal_s": result["dt_nominal_s"],
        "max_dt_relative_error": result["max_dt_relative_error"],
        "dropped_samples": result["dropped_samples"],
        "continuous": result["continuous"],
        "stable": result["stable"],
        "reason": result["reason"],
        "std_v": result["std_v"],
        "range_v": result["range_v"],
        "iqr_v": result["iqr_v"],
        "min_v": result["min_v"],
        "max_v": result["max_v"],
        "max_std_v": criteria["max_std_v"],
        "max_range_v": criteria["max_range_v"],
        "max_trend_v_per_s": criteria["max_trend_v_per_s"],
        "max_iqr_v": criteria["max_iqr_v"],
        "max_dt_relative_error_allowed": criteria["max_dt_relative_error"],
        "status": result["status"],
        "potentiometer_subject": "",
        "random_seed": "",
    }


def add_reference_comparison(
    result: dict[str, Any], reference_displacement_mm: float | None
) -> dict[str, Any]:
    if result["sensor_type"] != "potentiometer_displacement":
        result["reference_displacement_mm"] = ""
        result["reference_error_mm"] = ""
    elif reference_displacement_mm is None:
        result["reference_displacement_mm"] = ""
        result["reference_error_mm"] = ""
    else:
        if not np.isfinite(reference_displacement_mm):
            raise ValueError("El desplazamiento de referencia debe ser finito.")
        result["reference_displacement_mm"] = float(reference_displacement_mm)
        result["reference_error_mm"] = float(
            result["final_value_engineering"] - reference_displacement_mm
        )
    return result


def load_offline_records(
    point_input: Path,
    stability_dir: Path,
    *,
    default_rate: float,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    point_samples = read_raw_csv(point_input).samples
    point_required = {
        "channel_id",
        "timestamp_utc",
        "sampling_rate_hz",
        "sample_index",
        "voltage_v",
    }
    if not point_required.issubset(point_samples.columns):
        raise ValueError(
            f"{point_input.name} no contiene las columnas de ventanas puntuales."
        )
    for (channel_id, timestamp), group in point_samples.groupby(
        ["channel_id", "timestamp_utc"], sort=False
    ):
        ordered = group.sort_values("sample_index")
        rate = float(pd.to_numeric(ordered["sampling_rate_hz"]).iloc[0])
        indices = pd.to_numeric(ordered["sample_index"]).to_numpy(dtype=float)
        values = pd.to_numeric(ordered["voltage_v"]).to_numpy(dtype=float)
        if not np.all(np.isfinite(values)) or rate <= 0:
            raise ValueError(f"Ventana puntual inválida: {channel_id}/{timestamp}.")
        records.append(
            {
                "channel_id": str(channel_id),
                "source": point_input.name,
                "recording_id": str(timestamp),
                "rate": rate,
                "times": indices / rate,
                "values": values,
                "continuous_recording": False,
            }
        )

    if not stability_dir.is_dir():
        raise FileNotFoundError(f"No existe el directorio {stability_dir}.")
    for path in sorted(stability_dir.glob("*.csv")):
        dataset = read_raw_csv(path)
        samples = dataset.samples
        if "Tiempo_Hardware_s" not in samples:
            raise ValueError(f"{path.name}: falta Tiempo_Hardware_s.")
        times = pd.to_numeric(
            samples["Tiempo_Hardware_s"], errors="coerce"
        ).to_numpy(dtype=float)
        rate = float(
            dataset.metadata.get("Frecuencia_Muestreo_Fs_Hz", default_rate)
        )
        if not np.isfinite(rate) or rate <= 0:
            raise ValueError(f"{path.name}: frecuencia de muestreo inválida.")
        for channel_id, column in CHANNEL_COLUMNS.items():
            if column not in samples:
                continue
            values = pd.to_numeric(samples[column], errors="coerce").to_numpy(dtype=float)
            valid = np.isfinite(values) & np.isfinite(times)
            if np.count_nonzero(valid) < 2:
                continue
            records.append(
                {
                    "channel_id": channel_id,
                    "source": path.name,
                    "recording_id": path.stem,
                    "rate": rate,
                    "times": times[valid],
                    "values": values[valid],
                    "continuous_recording": True,
                }
            )
    if not records:
        raise FileNotFoundError("No se encontraron ventanas o registros para analizar.")
    return records


def _iter_windows(
    record: dict[str, Any],
    window_size: int,
    *,
    max_windows: int = 48,
):
    values = record["values"]
    times = record["times"]
    count = values.size // window_size
    if count == 0:
        return
    if count > max_windows:
        selected = np.linspace(0, count - 1, max_windows, dtype=int)
    else:
        selected = np.arange(count)
    for index in selected:
        start = int(index) * window_size
        end = start + window_size
        yield values[start:end], times[start:end]


def _robust_scale(values: np.ndarray) -> float:
    center = float(np.median(values))
    scale = 1.4826 * float(np.median(np.abs(values - center)))
    if scale <= np.finfo(float).eps:
        scale = float(np.std(values))
    return max(scale, 1e-12)


def _perturb_window(
    values: np.ndarray,
    condition: str,
    generator: np.random.Generator,
    *,
    noise_sigma_fraction: float,
    outlier_fraction: float,
    outlier_amplitude_scale: float,
) -> np.ndarray:
    perturbed = values.copy()
    scale = _robust_scale(values)
    if condition in {"ruido_gaussiano", "ruido_y_picos"}:
        perturbed += generator.normal(
            0.0,
            noise_sigma_fraction * scale,
            size=values.size,
        )
    if condition in {"picos_impulsivos", "ruido_y_picos"}:
        outlier_count = max(1, int(np.ceil(values.size * outlier_fraction)))
        indices = generator.choice(values.size, outlier_count, replace=False)
        signs = generator.choice((-1.0, 1.0), outlier_count)
        perturbed[indices] += signs * outlier_amplitude_scale * scale
    return perturbed


def compare_estimators(
    records: list[dict[str, Any]],
    window_sizes: list[int],
    *,
    seed: int,
    replicates: int = 4,
    noise_sigma_fraction: float = 0.25,
    outlier_fraction: float = 0.01,
    outlier_amplitude_scale: float = 10.0,
    max_windows_per_record: int = 48,
) -> tuple[list[dict[str, Any]], str, dict[str, float]]:
    if not (
        0 <= noise_sigma_fraction
        and 0 < outlier_fraction <= 1
        and outlier_amplitude_scale > 0
        and replicates > 0
        and max_windows_per_record > 0
    ):
        raise ValueError("Parámetros de perturbación inválidos.")
    accumulators: dict[tuple[str, int, str, str, float], list[dict[str, float]]] = {}
    generator = np.random.default_rng(seed)
    conditions = ("limpia", "ruido_gaussiano", "picos_impulsivos", "ruido_y_picos")
    for record in records:
        for window_size in window_sizes:
            for base, _times in _iter_windows(
                record,
                window_size,
                max_windows=max_windows_per_record,
            ):
                reference = float(np.mean(base))
                scale = _robust_scale(base)
                for condition in conditions:
                    repeats = 1 if condition == "limpia" else replicates
                    for _ in range(repeats):
                        sample = _perturb_window(
                            base,
                            condition,
                            generator,
                            noise_sigma_fraction=noise_sigma_fraction,
                            outlier_fraction=outlier_fraction,
                            outlier_amplitude_scale=outlier_amplitude_scale,
                        )
                        q1, q3 = np.quantile(sample, (0.25, 0.75))
                        sample_std = float(np.std(sample, ddof=1))
                        sample_iqr = float(q3 - q1)
                        sample_sem = sample_std / np.sqrt(sample.size)
                        for estimator in ESTIMATORS:
                            error = estimate_value(sample, estimator) - reference
                            estimator_sem = estimate_standard_error(sample, estimator)
                            key = (
                                record["channel_id"],
                                window_size,
                                condition,
                                estimator,
                                float(record["rate"]),
                            )
                            accumulators.setdefault(key, []).append(
                                {
                                    "error_v": error,
                                    "normalized_abs_error": abs(error) / scale,
                                    "sample_std_v": sample_std,
                                    "sample_iqr_v": sample_iqr,
                                    "sample_sem_v": sample_sem,
                                    "estimator_sem_v": estimator_sem,
                                }
                            )

    rows = []
    for (channel_id, window_size, condition, estimator, rate), values in sorted(
        accumulators.items()
    ):
        errors = np.asarray([item["error_v"] for item in values], dtype=float)
        error_std = float(np.std(errors, ddof=1)) if errors.size > 1 else 0.0
        rows.append(
            {
                "channel_id": channel_id,
                "window_samples": window_size,
                "sampling_rate_hz": rate,
                "window_duration_s": window_size / rate,
                "condition": condition,
                "estimator": estimator,
                "evaluations": int(errors.size),
                "bias_error_v": float(np.mean(errors)),
                "mean_absolute_error_v": float(np.mean(np.abs(errors))),
                "normalized_mean_absolute_error": float(
                    np.mean([item["normalized_abs_error"] for item in values])
                ),
                "error_std_v": error_std,
                "error_iqr_v": float(np.quantile(errors, 0.75) - np.quantile(errors, 0.25)),
                "error_sem_v": float(error_std / np.sqrt(errors.size)),
                "mean_sample_std_v": float(np.mean([item["sample_std_v"] for item in values])),
                "mean_sample_iqr_v": float(np.mean([item["sample_iqr_v"] for item in values])),
                "mean_sample_sem_v": float(np.mean([item["sample_sem_v"] for item in values])),
                "mean_estimator_sem_v": float(
                    np.mean([item["estimator_sem_v"] for item in values])
                ),
            }
        )

    mixed = [row for row in rows if row["condition"] == "ruido_y_picos"]
    if not mixed:
        raise ValueError("No se generaron casos con ruido y picos impulsivos.")
    scores = {
        estimator: float(
            np.mean(
                [
                    row["normalized_mean_absolute_error"]
                    for row in mixed
                    if row["estimator"] == estimator
                ]
            )
        )
        for estimator in ESTIMATORS
    }
    winner = min(scores, key=scores.get)
    return rows, winner, scores


def evaluate_window_sizes(
    records: list[dict[str, Any]],
    window_sizes: list[int],
    *,
    estimator: str,
    precision_target_v: float,
    max_windows_per_record: int = 48,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    stability_records = [
        record
        for record in records
        if record["channel_id"] == "CH01" and record["continuous_recording"]
    ]
    if not stability_records:
        raise ValueError("Se necesita una captura continua de CH01 para seleccionar N.")
    rows = []
    for window_size in window_sizes:
        estimates = []
        sem_values = []
        std_values = []
        iqr_values = []
        slopes = []
        for record in stability_records:
            for values, times in _iter_windows(
                record,
                window_size,
                max_windows=max_windows_per_record,
            ):
                estimates.append(estimate_value(values, estimator))
                std = float(np.std(values, ddof=1))
                q1, q3 = np.quantile(values, (0.25, 0.75))
                std_values.append(std)
                iqr_values.append(float(q3 - q1))
                sem_values.append(estimate_standard_error(values, estimator))
                slopes.append(
                    abs(
                        float(
                            np.polyfit(times - times[0], values, 1)[0]
                        )
                    )
                )
        if not estimates:
            continue
        estimate_array = np.asarray(estimates)
        rows.append(
            {
                "channel_id": "CH01",
                "estimator": estimator,
                "window_samples": window_size,
                "window_duration_s": float(window_size / stability_records[0]["rate"]),
                "response_time_s": float(window_size / stability_records[0]["rate"]),
                "windows_assessed": len(estimates),
                "repeatability_std_v": float(np.std(estimate_array, ddof=1))
                if len(estimates) > 1
                else 0.0,
                "repeatability_iqr_v": float(
                    np.quantile(estimate_array, 0.75) - np.quantile(estimate_array, 0.25)
                ),
                "median_window_std_v": float(np.median(std_values)),
                "median_window_iqr_v": float(np.median(iqr_values)),
                "median_window_sem_v": float(np.median(sem_values)),
                "p95_abs_drift_v_per_s": float(np.quantile(slopes, 0.95)),
                "selected": False,
            }
        )
    eligible = [
        row for row in rows if row["median_window_sem_v"] <= precision_target_v
    ]
    selection = (
        min(eligible, key=lambda row: row["response_time_s"])
        if eligible
        else min(rows, key=lambda row: row["median_window_sem_v"])
    )
    for row in rows:
        row["selection_basis"] = ""
    selection["selected"] = True
    selection["selection_basis"] = (
        f"menor respuesta con SEM mediana <= {precision_target_v:g} V"
        if eligible
        else "menor SEM mediana observado; no se alcanzó el objetivo configurado"
    )
    return rows, selection


def derive_stability_criteria(
    records: list[dict[str, Any]],
    *,
    window_size: int,
    estimator: str,
    config_path: Path,
    threshold_quantile: float,
    threshold_margin: float,
    max_dt_relative_error: float,
    max_windows_per_record: int = 1000,
) -> dict[str, Any]:
    stable_source = next(
        (
            record
            for record in records
            if record["channel_id"] == "CH01" and record["continuous_recording"]
        ),
        None,
    )
    if stable_source is None:
        raise ValueError("No existe una captura continua CH01 para derivar umbrales.")
    windows = list(
        _iter_windows(
            stable_source,
            window_size,
            max_windows=max_windows_per_record,
        )
    )
    if not windows:
        raise ValueError("La captura CH01 no contiene una ventana del tamaño elegido.")
    stds = []
    iqrs = []
    ranges = []
    slopes = []
    for values, times in windows:
        q1, q3 = np.quantile(values, (0.25, 0.75))
        stds.append(float(np.std(values, ddof=1)))
        iqrs.append(float(q3 - q1))
        ranges.append(float(np.ptp(values)))
        slopes.append(abs(float(np.polyfit(times - times[0], values, 1)[0])))

    _, channel, _ = load_channel(config_path, "CH01")
    scale = (
        4.0e6
        / (
            float(channel["excitation_voltage_v"])
            * float(channel["amplifier_gain"])
            * float(channel["gauge_factor"])
        )
    )
    quantile = float(threshold_quantile)
    margin = float(threshold_margin)
    continuity_audit = []
    for record in records:
        times = np.asarray(record["times"], dtype=float)
        if times.size < 2:
            continue
        expected_dt = 1.0 / float(record["rate"])
        intervals = np.diff(times)
        relative_errors = np.abs(intervals - expected_dt) / expected_dt
        continuity_audit.append(
            {
                "channel_id": record["channel_id"],
                "source": record["source"],
                "expected_dt_s": expected_dt,
                "max_observed_dt_s": float(np.max(intervals)),
                "max_relative_dt_error": float(np.max(relative_errors)),
                "intervals_over_tolerance": int(
                    np.count_nonzero(relative_errors > max_dt_relative_error)
                ),
                "continuous": bool(
                    np.all(relative_errors <= max_dt_relative_error)
                ),
            }
        )
    return {
        "estimator": estimator,
        "window_samples": int(window_size),
        "sampling_rate_hz": float(stable_source["rate"]),
        "threshold_quantile": quantile,
        "threshold_margin": margin,
        "max_std_v": float(np.quantile(stds, quantile) * margin),
        "max_std_ue": float(np.quantile(stds, quantile) * margin * scale),
        "max_iqr_v": float(np.quantile(iqrs, quantile) * margin),
        "max_iqr_ue": float(np.quantile(iqrs, quantile) * margin * scale),
        "max_range_v": float(np.quantile(ranges, quantile) * margin),
        "max_trend_v_per_s": float(np.quantile(slopes, quantile) * margin),
        "max_trend_ue_per_s": float(
            np.quantile(slopes, quantile) * margin * scale
        ),
        "max_dt_relative_error": float(max_dt_relative_error),
        "continuity_rule": (
            f"max(abs(diff(t)-1/fs)/(1/fs)) <= {max_dt_relative_error:g}; "
            "cualquier muestra descartada rechaza la ventana"
        ),
        "windows_used_for_thresholds": len(windows),
        "source_recording": stable_source["source"],
        "continuity_audit": continuity_audit,
        "calibration": {
            "gain_effective": float(channel["amplifier_gain"]),
            "offset_v": float(channel.get("amplifier_offset_v", 0.0)),
            "engineering_unit": channel.get("engineering_unit", "ue"),
        },
    }


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        raise ValueError(f"No hay filas para escribir en {path}.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _plot_estimator_comparison(path: Path, rows: list[dict[str, Any]]) -> None:
    conditions = ("limpia", "ruido_gaussiano", "picos_impulsivos", "ruido_y_picos")
    methods = list(ESTIMATORS)
    figure, axes = plt.subplots(1, 2, figsize=(14, 6))
    mixed = [
        row for row in rows if row["condition"] == "ruido_y_picos"
    ]
    mae = [
        float(
            np.mean(
                [
                    row["mean_absolute_error_v"] * 1e6
                    for row in mixed
                    if row["estimator"] == method
                ]
            )
        )
        for method in methods
    ]
    axes[0].bar(methods, mae, color="tab:blue")
    axes[0].set_ylabel("Error absoluto medio (µV)")
    axes[0].set_title("Resistencia combinada a ruido y picos")
    axes[0].tick_params(axis="x", rotation=35)
    axes[0].grid(True, axis="y", alpha=0.3)

    for condition in conditions:
        errors = [
            float(
                np.mean(
                    [
                        row["normalized_mean_absolute_error"]
                        for row in rows
                        if row["condition"] == condition
                        and row["estimator"] == method
                    ]
                )
            )
            for method in methods
        ]
        axes[1].plot(methods, errors, "o-", label=condition)
    axes[1].set_ylabel("Error absoluto normalizado")
    axes[1].set_title("Comparación por perturbación")
    axes[1].tick_params(axis="x", rotation=35)
    axes[1].grid(True, alpha=0.3)
    axes[1].legend()
    figure.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=300)
    plt.close(figure)


def _plot_window_selection(
    path: Path,
    rows: list[dict[str, Any]],
    selected_samples: int,
) -> None:
    sizes = np.asarray([row["window_samples"] for row in rows], dtype=float)
    times = np.asarray([row["response_time_s"] for row in rows], dtype=float)
    sem = np.asarray([row["median_window_sem_v"] for row in rows], dtype=float) * 1e6
    repeatability = (
        np.asarray([row["repeatability_std_v"] for row in rows], dtype=float) * 1e6
    )
    figure, axes = plt.subplots(1, 2, figsize=(12, 5))
    axes[0].plot(times, sem, "o-")
    axes[0].set_xlabel("Tiempo de adquisición (s)")
    axes[0].set_ylabel("SEM mediana por ventana (µV)")
    axes[0].set_title("Incertidumbre interna frente a tiempo")
    axes[0].grid(True, alpha=0.3)
    axes[1].plot(times, repeatability, "o-", color="tab:orange")
    axes[1].set_xlabel("Tiempo de adquisición (s)")
    axes[1].set_ylabel("Dispersión entre ventanas (µV)")
    axes[1].set_title("Repetibilidad")
    axes[1].grid(True, alpha=0.3)
    selected = next(row for row in rows if row["window_samples"] == selected_samples)
    for axis in axes:
        axis.axvline(selected["response_time_s"], color="tab:red", linestyle="--")
    figure.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=300)
    plt.close(figure)


def _write_validation_report(
    path: Path,
    *,
    winner: str,
    scores: dict[str, float],
    selection: dict[str, Any],
    criteria: dict[str, Any],
    comparison_rows: list[dict[str, Any]],
) -> None:
    mixed = [
        row for row in comparison_rows if row["condition"] == "ruido_y_picos"
    ]
    winner_error_uv = float(
        np.mean(
            [
                row["mean_absolute_error_v"] * 1e6
                for row in mixed
                if row["estimator"] == winner
            ]
        )
    )
    continuity_records = criteria["continuity_audit"]
    continuous_count = sum(item["continuous"] for item in continuity_records)
    gap_count = sum(item["intervals_over_tolerance"] for item in continuity_records)
    report = f"""# Validación de medición puntual — Fase 4

La comparación offline utilizó ventanas históricas de CH01 y CH02 y la captura continua de CH01 a {criteria['sampling_rate_hz']:g} Hz. Se evaluaron media, mediana, media recortada, media filtrada por IQR, media filtrada por MAD y moda de histograma. Para cada ventana se comparó la estimación perturbada con la media de la señal original; se inyectaron ruido gaussiano equivalente al {criteria['noise_sigma_fraction'] * 100:.0f} % de la escala robusta y picos impulsivos en el {criteria['outlier_fraction'] * 100:.1f} % de las muestras, con amplitud de {criteria['outlier_amplitude_scale']:g} escalas robustas. El análisis incluyó datos limpios, ruido, picos y perturbación combinada.

El método seleccionado por menor error absoluto normalizado en la condición combinada fue **{winner}** (score {scores[winner]:.6g}; error absoluto medio {winner_error_uv:.3f} µV). La moda se estimó con histograma de ancho Freedman–Diaconis, por lo que se interpreta como estimador exploratorio y no como reemplazo de un modelo probabilístico de la señal.

Para CH01 se eligió **N = {selection['window_samples']} muestras**, equivalente a **{selection['response_time_s']:.3f} s** a {criteria['sampling_rate_hz']:g} Hz. Es el menor tamaño evaluado cuya SEM mediana no supera el objetivo configurable de precisión; la SEM observada fue {selection['median_window_sem_v'] * 1e6:.3f} µV y la desviación entre estimaciones de ventanas fue {selection['repeatability_std_v'] * 1e6:.3f} µV. El barrido consideró N = {', '.join(str(row['window_samples']) for row in sorted({row['window_samples']: row for row in comparison_rows}.values(), key=lambda row: row['window_samples']))} muestras.

Los límites recomendados se derivaron del percentil {criteria['threshold_quantile'] * 100:.0f} de ventanas CH01 de N={criteria['window_samples']}, con margen multiplicativo {criteria['threshold_margin']:.2f}: σ ≤ {criteria['max_std_v']:.6g} V ({criteria['max_std_ue']:.3f} µε), IQR ≤ {criteria['max_iqr_v']:.6g} V ({criteria['max_iqr_ue']:.3f} µε), rango ≤ {criteria['max_range_v']:.6g} V y deriva ≤ {criteria['max_trend_v_per_s']:.6g} V/s ({criteria['max_trend_ue_per_s']:.3f} µε/s). La ventana se rechaza si se incumple cualquiera de estos límites, si el intervalo entre muestras se desvía más de {criteria['max_dt_relative_error'] * 100:.0f} % de 1/fs o si DataEngine reporta muestras descartadas. La auditoría observó {continuous_count}/{len(continuity_records)} registros continuos y {gap_count} intervalos por encima de tolerancia; un hueco de 70 ms frente a 1 ms nominal excedería el límite.

La conversión de CH01 usa la ganancia efectiva {criteria['calibration']['gain_effective']:.4f} y el offset de salida {criteria['calibration']['offset_v']:.7f} V leídos desde la configuración. Los CSV de salida conservan siempre el voltaje ADC sin corregir junto con el valor convertido, dispersión, N, Fs, estimador y decisión de estabilidad.

La evidencia temporal disponible contiene una sola captura continua. Por ello, los límites son referencias empíricas iniciales de esa captura y deben confirmarse con varias sesiones y condiciones de carga antes de considerarse límites metrológicos definitivos.
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report, encoding="utf-8")


def run_offline_analysis(
    *,
    point_input: Path,
    stability_dir: Path,
    evidence_dir: Path,
    config_path: Path,
    profile_path: Path,
    update_profile: bool,
) -> dict[str, Any]:
    profile = load_profile(profile_path)
    window_sizes = profile.get("window_sizes", list(DEFAULT_WINDOW_SIZES))
    if (
        not isinstance(window_sizes, list)
        or not window_sizes
        or any(not isinstance(size, int) or size <= 1 for size in window_sizes)
    ):
        raise ValueError("window_sizes debe ser una lista de enteros mayores que uno.")
    window_sizes = sorted(set(window_sizes))
    seed = int(
        profile.get("analysis_seed")
        or profile.get("random_seed")
        or 20261203
    )
    default_rate = profile.get("rate")
    if default_rate is None:
        with config_path.open("r", encoding="utf-8") as file:
            default_rate = (yaml.safe_load(file) or {}).get("sampling_rate_hz")
    if (
        default_rate is None
        or not np.isfinite(float(default_rate))
        or float(default_rate) <= 0
    ):
        raise ValueError("Se requiere una frecuencia válida en perfil o configuración.")
    records = load_offline_records(
        point_input,
        stability_dir,
        default_rate=float(default_rate),
    )
    comparison_rows, winner, scores = compare_estimators(
        records,
        window_sizes,
        seed=seed,
        replicates=int(profile.get("perturbation_replicates", 4)),
        noise_sigma_fraction=float(profile.get("noise_sigma_fraction", 0.25)),
        outlier_fraction=float(profile.get("outlier_fraction", 0.01)),
        outlier_amplitude_scale=float(profile.get("outlier_amplitude_scale", 10.0)),
        max_windows_per_record=int(profile.get("analysis_windows_per_record", 48)),
    )
    precision_target = float(profile.get("precision_target_v", 0.001))
    window_rows, selection = evaluate_window_sizes(
        records,
        window_sizes,
        estimator=winner,
        precision_target_v=precision_target,
        max_windows_per_record=int(profile.get("analysis_windows_per_record", 48)),
    )
    criteria = derive_stability_criteria(
        records,
        window_size=int(selection["window_samples"]),
        estimator=winner,
        config_path=config_path,
        threshold_quantile=float(profile.get("threshold_quantile", 0.95)),
        threshold_margin=float(profile.get("threshold_margin", 1.10)),
        max_dt_relative_error=float(profile.get("max_dt_relative_error", 0.25)),
        max_windows_per_record=int(profile.get("threshold_windows_per_record", 1000)),
    )
    criteria.update(
        {
            "precision_target_v": precision_target,
            "noise_sigma_fraction": float(profile.get("noise_sigma_fraction", 0.25)),
            "outlier_fraction": float(profile.get("outlier_fraction", 0.01)),
            "outlier_amplitude_scale": float(
                profile.get("outlier_amplitude_scale", 10.0)
            ),
            "analysis_seed": seed,
        }
    )
    evidence_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(evidence_dir / "fase4_comparativa_estimadores.csv", comparison_rows)
    _write_csv(evidence_dir / "fase4_seleccion_ventana_estabilidad.csv", window_rows)
    (evidence_dir / "fase4_criterios_aceptacion.json").write_text(
        json.dumps(criteria, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    _plot_estimator_comparison(
        evidence_dir / "fase4_comparativa_estimadores.png",
        comparison_rows,
    )
    _plot_window_selection(
        evidence_dir / "fase4_estabilidad_ventana.png",
        window_rows,
        int(selection["window_samples"]),
    )
    _write_validation_report(
        evidence_dir / "informe_validacion_fase4.md",
        winner=winner,
        scores=scores,
        selection=selection,
        criteria=criteria,
        comparison_rows=comparison_rows,
    )
    if update_profile:
        profile.update(
            {
                "rate": criteria["sampling_rate_hz"],
                "samples": criteria["window_samples"],
                "estimator": winner,
                "max_std_v": criteria["max_std_v"],
                "max_range_v": criteria["max_range_v"],
                "max_trend_v_per_s": criteria["max_trend_v_per_s"],
                "max_iqr_v": criteria["max_iqr_v"],
                "max_dt_relative_error": criteria["max_dt_relative_error"],
                "stability": criteria,
                "window_sizes": window_sizes,
                "method_scores_mixed_condition": scores,
                "selected_window_sem_target_v": precision_target,
                "analysis_seed": criteria["analysis_seed"],
                "noise_sigma_fraction": criteria["noise_sigma_fraction"],
                "outlier_fraction": criteria["outlier_fraction"],
                "outlier_amplitude_scale": criteria["outlier_amplitude_scale"],
            }
        )
        save_profile(profile_path, profile)
    continuity = criteria["continuity_audit"]
    return {
        "method_winner": winner,
        "method_scores_mixed_condition": scores,
        "window_selection": selection,
        "acceptance_criteria": {
            key: value
            for key, value in criteria.items()
            if key != "continuity_audit"
        },
        "continuity_summary": {
            "records_checked": len(continuity),
            "continuous_records": sum(row["continuous"] for row in continuity),
            "intervals_over_tolerance": sum(
                row["intervals_over_tolerance"] for row in continuity
            ),
        },
        "records_loaded": len(records),
        "comparison_rows": len(comparison_rows),
        "window_rows": len(window_rows),
        "evidence_dir": str(evidence_dir),
    }


def run_live_measurement(
    arguments: argparse.Namespace,
    profile: dict[str, Any],
    parameters: dict[str, Any],
) -> dict[str, Any]:
    if parameters["rate"] is None:
        with arguments.config.open("r", encoding="utf-8") as file:
            parameters["rate"] = float(yaml.safe_load(file)["sampling_rate_hz"])
    rate = float(parameters["rate"])
    seed = parameters["random_seed"]
    pot_channel, seed = choose_potentiometer(
        arguments.config,
        parameters["pot_channel"],
        seed,
    )
    channel_ids = [*parameters["strain_channels"], pot_channel]
    samples = int(parameters["samples"])
    samples_per_read = int(
        parameters["samples_per_read"]
        if parameters["samples_per_read"] is not None
        else min(samples, 500)
    )
    read_timeout_s = float(
        parameters["read_timeout_s"]
        if parameters["read_timeout_s"] is not None
        else 2.0
    )
    values_by_channel, dropped_samples = acquire_data_engine_window(
        arguments.config,
        channel_ids,
        rate=rate,
        samples=samples,
        samples_per_read=samples_per_read,
        read_timeout_s=read_timeout_s,
    )
    timestamp = datetime.now(timezone.utc).isoformat()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    raw_rows = []
    result_rows = []
    traces = []
    criteria = {
        key: float(parameters[key])
        for key in (
            "max_std_v",
            "max_range_v",
            "max_trend_v_per_s",
            "max_iqr_v",
            "max_dt_relative_error",
        )
    }
    for channel_id in channel_ids:
        _, channel, _ = load_channel(arguments.config, channel_id)
        values = values_by_channel[channel_id]
        sample_times = np.arange(values.size, dtype=float) / rate
        result = build_measurement_record(
            channel_id,
            channel,
            values,
            rate=rate,
            estimator=parameters["estimator"],
            criteria=criteria,
            sample_times_s=sample_times,
            dropped_samples=dropped_samples,
        )
        result = add_reference_comparison(
            result,
            arguments.reference_displacement_mm
            if channel_id == pot_channel
            else None,
        )
        result.update(
            {
                "run_id": run_id,
                "timestamp_utc": timestamp,
                "potentiometer_subject": pot_channel,
                "random_seed": seed,
            }
        )
        result_rows.append(result)
        traces.append((channel_id, values))
        raw_rows.extend(
            {
                "run_id": run_id,
                "timestamp_utc": timestamp,
                "channel_id": channel_id,
                "sensor_type": channel.get("sensor_type", ""),
                "physical_name": channel["physical_name"],
                "sampling_rate_hz": rate,
                "window_samples": values.size,
                "sample_index": index,
                "voltage_v": value,
            }
            for index, value in enumerate(values)
        )

    append_rows(arguments.raw_output, RAW_FIELDS, raw_rows, parameters["data_mode"])
    append_rows(
        arguments.results_output,
        RESULT_FIELDS,
        result_rows,
        parameters["data_mode"],
    )
    plot_path = arguments.plot_dir / f"fase4_run_{run_id}.png"
    plot_run(plot_path, run_id, traces, rate, result_rows)
    return {
        "run_id": run_id,
        "channels": channel_ids,
        "dropped_samples": dropped_samples,
        "results": result_rows,
        "plot": str(plot_path),
    }


def main() -> int:
    arguments = parse_arguments()
    try:
        if arguments.reference_displacement_mm is not None and not np.isfinite(
            arguments.reference_displacement_mm
        ):
            raise ValueError("--reference-displacement-mm debe ser finito.")
        if arguments.mode == "analyze":
            summary = run_offline_analysis(
                point_input=arguments.point_input,
                stability_dir=arguments.stability_dir,
                evidence_dir=arguments.evidence_dir,
                config_path=arguments.config,
                profile_path=arguments.profile,
                update_profile=arguments.update_profile,
            )
        else:
            profile = load_profile(arguments.profile)
            parameters = resolve_parameters(arguments, profile)
            summary = run_live_measurement(arguments, profile, parameters)
            if arguments.save_profile:
                profile.update(parameters)
                save_profile(arguments.profile, profile)
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    except (FileNotFoundError, OSError, ValueError, RuntimeError, TimeoutError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
