"""Analyze phase-3 characterization and phase-4 temporal stability datasets."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import linregress

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RAW_ROOT = PROJECT_ROOT / "data" / "raw_samples"
DEFAULT_PHASE3_EVIDENCE = PROJECT_ROOT / "data" / "evidence" / "fase3"
DEFAULT_PHASE4_EVIDENCE = PROJECT_ROOT / "data" / "evidence" / "fase4"

try:
    from software.daq_core.raw_csv_io import RawCsvDataset, read_raw_csv
except ModuleNotFoundError as error:
    if error.name != "software":
        raise
    sys.path.insert(0, str(PROJECT_ROOT))
    from software.daq_core.raw_csv_io import RawCsvDataset, read_raw_csv


TIME_COLUMN = "Tiempo_Hardware_s"
VOLTAGE_COLUMN = "Voltaje_ai0_DIFF_V"
REQUIRED_COLUMNS = {TIME_COLUMN, VOLTAGE_COLUMN}
GAIN_FILE_PATTERN = re.compile(r"ajuste_(\d+)_gain_", re.IGNORECASE)
LOAD_FILE_PATTERN = re.compile(r"ajuste_carga_(\d+)g_", re.IGNORECASE)
SWEEP_GAIN_PATTERN = re.compile(
    r"ajuste_g(\d+)_carga500uv", re.IGNORECASE
)
INPUT_VOLTAGE_PATTERN = re.compile(
    r"ajuste_251g_(\d+)uv_", re.IGNORECASE
)


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Procesa la caracterización INA114 y estabilidad temporal."
    )
    parser.add_argument("--raw-root", type=Path, default=DEFAULT_RAW_ROOT)
    parser.add_argument("--phase3-output", type=Path, default=DEFAULT_PHASE3_EVIDENCE)
    parser.add_argument("--phase4-output", type=Path, default=DEFAULT_PHASE4_EVIDENCE)
    return parser.parse_args()


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        raise ValueError(f"No hay filas para escribir en {path}.")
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


def _load_samples(path: Path) -> RawCsvDataset:
    dataset = read_raw_csv(path)
    missing = REQUIRED_COLUMNS.difference(dataset.samples.columns)
    if missing:
        raise ValueError(
            f"{path.name}: faltan columnas requeridas: {', '.join(sorted(missing))}."
        )
    for column in REQUIRED_COLUMNS:
        dataset.samples[column] = pd.to_numeric(
            dataset.samples[column], errors="coerce"
        )
    samples = dataset.samples.dropna(subset=list(REQUIRED_COLUMNS))
    if samples.empty:
        raise ValueError(f"{path.name}: no hay filas numéricas válidas.")
    return RawCsvDataset(metadata=dataset.metadata, samples=samples)


def _metadata_float(metadata: dict[str, str], key: str, fallback: float) -> float:
    value = metadata.get(key)
    if value is None:
        return fallback
    try:
        number = float(value)
    except ValueError:
        return fallback
    return number if np.isfinite(number) and number > 0 else fallback


def _selected_window(
    dataset: RawCsvDataset,
    seconds: float,
    *,
    clamp_to_first_sample: bool = False,
) -> pd.DataFrame:
    samples = dataset.samples
    end = float(samples[TIME_COLUMN].max())
    start = end - seconds
    if clamp_to_first_sample:
        start = max(float(samples[TIME_COLUMN].min()), start)
    selected = samples.loc[samples[TIME_COLUMN] >= start]
    if selected.empty:
        raise ValueError("La ventana temporal solicitada no contiene muestras.")
    return selected


def _window_voltage_stats(window: pd.DataFrame) -> dict[str, float | int]:
    values = window[VOLTAGE_COLUMN].to_numpy(dtype=float)
    return {
        "sample_count": int(values.size),
        "time_start_s": float(window[TIME_COLUMN].min()),
        "time_end_s": float(window[TIME_COLUMN].max()),
        "voltage_mean_v": float(np.mean(values)),
        "voltage_std_v": float(np.std(values, ddof=1)) if values.size > 1 else 0.0,
    }


def _fit_line(x: np.ndarray, y: np.ndarray) -> dict[str, float]:
    if x.ndim != 1 or y.ndim != 1 or x.size != y.size or x.size < 2:
        raise ValueError("La regresión requiere vectores compatibles de al menos 2 puntos.")
    if not np.all(np.isfinite(x)) or not np.all(np.isfinite(y)):
        raise ValueError("La regresión contiene valores no finitos.")
    if np.ptp(x) == 0:
        raise ValueError("La regresión requiere al menos dos valores x distintos.")
    result = linregress(x, y)
    return {
        "slope": float(result.slope),
        "intercept": float(result.intercept),
        "r_squared": float(result.rvalue**2),
    }


def _file_reference_type(path: Path) -> str:
    name = path.name.lower()
    if "cero" in name:
        return "zero"
    if "no_gain" in name or "nogain" in name:
        return "no_gain"
    return "gain"


def analyze_experiment1(raw_root: Path, output_dir: Path) -> dict[str, Any]:
    folder = raw_root / "fase3_exp1_sin_carga"
    files = sorted(folder.glob("*.csv"))
    points: list[dict[str, Any]] = []
    zero_reference: dict[str, Any] | None = None
    no_gain_reference: dict[str, Any] | None = None
    for path in files:
        kind = _file_reference_type(path)
        if kind == "gain":
            match = GAIN_FILE_PATTERN.search(path.name)
            if not match:
                continue
            gain = float(match.group(1))
        else:
            gain = 1.0 if kind == "no_gain" else None
        dataset = _load_samples(path)
        stats = _window_voltage_stats(_selected_window(dataset, 15.0))
        point = {
            "Archivo": path.name,
            "Tipo_Referencia": kind,
            "G_teo": gain,
            "V_prom_V": stats["voltage_mean_v"],
            "V_std_V": stats["voltage_std_v"],
            "Muestras_Ventana": stats["sample_count"],
            "Inicio_Ventana_s": stats["time_start_s"],
            "Fin_Ventana_s": stats["time_end_s"],
        }
        points.append(point)
        if kind == "zero":
            zero_reference = point
        elif kind == "no_gain":
            no_gain_reference = point

    gain_points = sorted(
        (point for point in points if point["Tipo_Referencia"] == "gain"),
        key=lambda point: float(point["G_teo"]),
    )
    fit: dict[str, float] | None = None
    if len(gain_points) >= 2:
        fit = _fit_line(
            np.asarray([point["G_teo"] for point in gain_points], dtype=float),
            np.asarray([point["V_prom_V"] for point in gain_points], dtype=float),
        )

    ref_v = (
        float(no_gain_reference["V_prom_V"])
        if no_gain_reference is not None
        else None
    )
    zero_v = (
        float(zero_reference["V_prom_V"])
        if zero_reference is not None
        else None
    )
    zero_std = (
        float(zero_reference["V_std_V"])
        if zero_reference is not None
        else None
    )
    rows = []
    for point in gain_points:
        gain = float(point["G_teo"])
        measured_gain = (
            float(point["V_prom_V"]) / ref_v
            if ref_v is not None and ref_v != 0
            else None
        )
        rows.append(
            {
                **point,
                "V_cero_V": zero_v,
                "Std_cero_V": zero_std,
                "V_ref_G1_V": ref_v,
                "G_medida": measured_gain,
                "Error_Relativo_Pct": (
                    (measured_gain - gain) / gain * 100.0
                    if measured_gain is not None and gain != 0
                    else None
                ),
                "V_fit_V": (
                    fit["slope"] * gain + fit["intercept"]
                    if fit is not None
                    else None
                ),
                "R2_Linealidad": fit["r_squared"] if fit is not None else None,
            }
        )
    if not rows:
        raise FileNotFoundError(f"No hay archivos de ganancia en {folder}.")
    _write_csv(output_dir / "exp1_sin_carga_resumen.csv", rows)
    _plot_experiment1(output_dir / "exp1_sin_carga_linealidad.png", gain_points, rows, fit)
    warnings = []
    if zero_reference is None:
        warnings.append("No se encontró medición cero; V_cero y Std_cero no calculados.")
    if no_gain_reference is None:
        warnings.append(
            "No se encontró no_gain/G=1; G_medida y Error_Relativo_Pct no calculados."
        )
    return {
        "files_analyzed": len(gain_points),
        "zero_reference_found": zero_reference is not None,
        "gain_one_reference_found": no_gain_reference is not None,
        "linear_fit": fit,
        "warnings": warnings,
    }


def _plot_experiment1(
    path: Path,
    points: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    fit: dict[str, float] | None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    gains = np.asarray([point["G_teo"] for point in points], dtype=float)
    volts = np.asarray([point["V_prom_V"] for point in points], dtype=float)
    figure, axes = plt.subplots(1, 2, figsize=(12, 5))
    axes[0].scatter(gains, volts, label="Datos medidos")
    if fit is not None:
        x_fit = np.linspace(float(gains.min()), float(gains.max()), 200)
        axes[0].plot(
            x_fit,
            fit["slope"] * x_fit + fit["intercept"],
            color="tab:red",
            label=f"Ajuste lineal, $R^2$={fit['r_squared']:.5f}",
        )
    axes[0].set_xlabel("$G_{teo}$")
    axes[0].set_ylabel("$V_{prom}$ (V)")
    axes[0].set_title("Voltaje medio frente a ganancia teórica")
    axes[0].grid(True, alpha=0.3)
    axes[0].legend()

    measured = [
        row for row in rows if row["G_medida"] is not None
    ]
    if measured:
        gm = np.asarray([row["G_medida"] for row in measured], dtype=float)
        gt = np.asarray([row["G_teo"] for row in measured], dtype=float)
        axes[1].scatter(gt, gm, label="$G_{medida}$")
        limits = [float(min(gt.min(), gm.min())), float(max(gt.max(), gm.max()))]
        axes[1].plot(limits, limits, "k--", label="Ideal $y=x$")
        axes[1].legend()
    else:
        axes[1].text(
            0.5,
            0.5,
            "Falta la referencia medida no_gain (G=1)",
            ha="center",
            va="center",
            transform=axes[1].transAxes,
        )
    axes[1].set_xlabel("$G_{teo}$")
    axes[1].set_ylabel("$G_{medida}$")
    axes[1].set_title("Ganancia medida frente a ideal")
    axes[1].grid(True, alpha=0.3)
    figure.tight_layout()
    figure.savefig(path, dpi=300)
    plt.close(figure)


def summarize_time_gaps(
    times_s: np.ndarray, nominal_dt_s: float
) -> dict[str, float | int]:
    if times_s.ndim != 1 or times_s.size < 2:
        raise ValueError("Se requieren al menos dos marcas de tiempo.")
    if not np.all(np.isfinite(times_s)) or nominal_dt_s <= 0:
        raise ValueError("Tiempos o dt nominal no válidos.")
    intervals = np.diff(times_s)
    if np.any(intervals <= 0):
        raise ValueError("Tiempo_Hardware_s debe ser estrictamente creciente.")
    return {
        "interval_count": int(intervals.size),
        "nominal_dt_s": float(nominal_dt_s),
        "median_dt_s": float(np.median(intervals)),
        "mean_dt_s": float(np.mean(intervals)),
        "max_dt_s": float(np.max(intervals)),
        "gaps_over_1_5x_nominal": int(np.count_nonzero(intervals > 1.5 * nominal_dt_s)),
        "gaps_over_50ms": int(np.count_nonzero(intervals >= 0.05)),
        "gap_excess_duration_s": float(
            np.sum(np.maximum(intervals - nominal_dt_s, 0.0))
        ),
    }


def analyze_experiment2(raw_root: Path, output_dir: Path) -> dict[str, Any]:
    folder = raw_root / "fase3_exp2_silencios_70ms"
    files = sorted(folder.glob("*.csv"))
    records: list[dict[str, Any]] = []
    for path in files:
        kind = _file_reference_type(path)
        match = LOAD_FILE_PATTERN.search(path.name)
        load_g = float(match.group(1)) if match else (1.0 if kind == "no_gain" else None)
        if load_g is None:
            continue
        dataset = _load_samples(path)
        stats = _window_voltage_stats(_selected_window(dataset, 5.0))
        rate = _metadata_float(
            dataset.metadata,
            "Frecuencia_Muestreo_Fs_Hz",
            1000.0,
        )
        nominal_dt = _metadata_float(
            dataset.metadata,
            "Periodo_Muestreo_dt_s",
            1.0 / rate,
        )
        gaps = summarize_time_gaps(
            dataset.samples[TIME_COLUMN].to_numpy(dtype=float),
            nominal_dt,
        )
        records.append(
            {
                "Archivo": path.name,
                "Referencia": kind,
                "G_teo": load_g,
                "V_prom_V": stats["voltage_mean_v"],
                "V_std_V": stats["voltage_std_v"],
                "Muestras_Ventana": stats["sample_count"],
                "dt_nominal_s": gaps["nominal_dt_s"],
                "dt_mediana_s": gaps["median_dt_s"],
                "dt_media_s": gaps["mean_dt_s"],
                "dt_max_s": gaps["max_dt_s"],
                "Huecos_mayores_1_5dt": gaps["gaps_over_1_5x_nominal"],
                "Huecos_mayores_50ms": gaps["gaps_over_50ms"],
                "Tiempo_Exceso_Huecos_s": gaps["gap_excess_duration_s"],
            }
        )
    if not records:
        raise FileNotFoundError(f"No hay archivos reconocibles en {folder}.")

    references = [row for row in records if row["Referencia"] == "no_gain"]
    if references:
        reference_voltage = float(references[0]["V_prom_V"])
        reference_gain = 1.0
        normalization_source = "no_gain"
    else:
        baseline = min(records, key=lambda row: float(row["G_teo"]))
        reference_voltage = float(baseline["V_prom_V"])
        reference_gain = float(baseline["G_teo"])
        normalization_source = f"minimo_G_teo:{reference_gain:g}"
    for row in records:
        row["V_ref_G1_V"] = reference_voltage
        row["Origen_Referencia"] = normalization_source
        row["G_medida"] = (
            float(row["V_prom_V"]) / reference_voltage * reference_gain
            if reference_voltage != 0
            else None
        )

    records.sort(key=lambda row: float(row["G_teo"]))
    _write_csv(output_dir / "exp2_silencios_70ms_resumen.csv", records)
    _plot_experiment2(output_dir / "exp2_silencios_70ms_impacto.png", records)
    return {
        "files_analyzed": len(records),
        "normalization_source": normalization_source,
        "reference_voltage_v": reference_voltage,
        "total_gaps_over_50ms": int(
            sum(row["Huecos_mayores_50ms"] for row in records)
        ),
        "max_observed_dt_s": float(max(row["dt_max_s"] for row in records)),
    }


def _plot_experiment2(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    gains = np.asarray([row["G_teo"] for row in rows], dtype=float)
    measured = np.asarray([row["G_medida"] for row in rows], dtype=float)
    max_dt = np.asarray([row["dt_max_s"] for row in rows], dtype=float)
    gap_counts = np.asarray([row["Huecos_mayores_50ms"] for row in rows], dtype=float)
    figure, axes = plt.subplots(1, 2, figsize=(12, 5))
    axes[0].plot(gains, measured, "o-", label="$G_{medida}$ normalizada")
    axes[0].plot(gains, gains, "k--", label="Referencia $y=x$")
    axes[0].set_xlabel("Carga / $G_{teo}$ (g)")
    axes[0].set_ylabel("Respuesta normalizada")
    axes[0].set_title("Respuesta frente a carga")
    axes[0].grid(True, alpha=0.3)
    axes[0].legend()

    axes[1].bar(gains, max_dt * 1000.0, width=max(1.0, float(np.ptp(gains)) / 40))
    axes[1].axhline(70.0, color="tab:red", linestyle="--", label="70 ms")
    axes[1].set_xlabel("Carga / $G_{teo}$ (g)")
    axes[1].set_ylabel("$dt$ máximo (ms)")
    axes[1].set_title("Huecos de muestreo; conteo >50 ms: " f"{int(gap_counts.sum())}")
    axes[1].grid(True, axis="y", alpha=0.3)
    axes[1].legend()
    figure.tight_layout()
    figure.savefig(path, dpi=300)
    plt.close(figure)


def analyze_experiment3(raw_root: Path, output_dir: Path) -> dict[str, Any]:
    folder = raw_root / "fase3_exp3_barrido_ganancia_500uv"
    points = []
    for path in sorted(folder.glob("*.csv")):
        match = SWEEP_GAIN_PATTERN.search(path.name)
        if not match:
            continue
        gain = float(match.group(1))
        if not 11.0 <= gain <= 2001.0:
            continue
        dataset = _load_samples(path)
        stats = _window_voltage_stats(_selected_window(dataset, 20.0))
        points.append(
            {
                "Archivo": path.name,
                "G_teo": gain,
                "V_prom_V": stats["voltage_mean_v"],
                "V_std_V": stats["voltage_std_v"],
                "Muestras_Ventana": stats["sample_count"],
                "Inicio_Ventana_s": stats["time_start_s"],
                "Fin_Ventana_s": stats["time_end_s"],
            }
        )
    points.sort(key=lambda row: row["G_teo"])
    if len(points) < 2:
        raise FileNotFoundError(f"No hay suficientes datos válidos en {folder}.")
    baseline = points[0]
    baseline_voltage = float(baseline["V_prom_V"])
    for point in points:
        gain = float(point["G_teo"])
        measured_gain = (
            gain if point is baseline else
            float(baseline["G_teo"]) * float(point["V_prom_V"]) / baseline_voltage
        )
        point["G_medida"] = measured_gain
        point["Error_Relativo_Pct"] = (
            (measured_gain - gain) / gain * 100.0 if gain != 0 else None
        )
    fit = _fit_line(
        np.asarray([row["G_teo"] for row in points], dtype=float),
        np.asarray([row["V_prom_V"] for row in points], dtype=float),
    )
    for point in points:
        point["V_fit_V"] = fit["slope"] * point["G_teo"] + fit["intercept"]
        point["R2_Linealidad"] = fit["r_squared"]
    _write_csv(output_dir / "exp3_barrido_ganancia_500uv_resumen.csv", points)
    _plot_gain_sweep(
        output_dir / "exp3_barrido_ganancia_500uv.png",
        points,
        fit,
        title="Barrido de ganancia a 500 µV",
    )
    return {
        "files_analyzed": len(points),
        "reference_gain": float(baseline["G_teo"]),
        "linear_fit": fit,
    }


def _plot_gain_sweep(
    path: Path,
    rows: list[dict[str, Any]],
    fit: dict[str, float],
    *,
    title: str,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    gains = np.asarray([row["G_teo"] for row in rows], dtype=float)
    volts = np.asarray([row["V_prom_V"] for row in rows], dtype=float)
    measured = np.asarray([row["G_medida"] for row in rows], dtype=float)
    figure, axes = plt.subplots(1, 2, figsize=(12, 5))
    axes[0].scatter(gains, volts, label="Datos")
    x_fit = np.linspace(float(gains.min()), float(gains.max()), 250)
    axes[0].plot(
        x_fit,
        fit["slope"] * x_fit + fit["intercept"],
        color="tab:red",
        label=f"Ajuste, $R^2$={fit['r_squared']:.6f}",
    )
    axes[0].set_xlabel("$G_{teo}$")
    axes[0].set_ylabel("$V_{prom}$ (V)")
    axes[0].set_title(title)
    axes[0].grid(True, alpha=0.3)
    axes[0].legend()

    axes[1].plot(gains, measured, "o", label="$G_{medida}$")
    axes[1].plot(gains, gains, "k--", label="Ideal $y=x$")
    axes[1].set_xlabel("$G_{teo}$")
    axes[1].set_ylabel("$G_{medida}$")
    axes[1].set_title("Ganancia medida frente a ideal")
    axes[1].grid(True, alpha=0.3)
    axes[1].legend()
    figure.tight_layout()
    figure.savefig(path, dpi=300)
    plt.close(figure)


def calculate_experiment4_metrics(
    input_v: np.ndarray,
    voltage_mean_v: np.ndarray,
    voltage_std_v: np.ndarray,
    *,
    theoretical_gain: float = 251.0,
) -> tuple[list[dict[str, float]], dict[str, float]]:
    if not (
        input_v.ndim == voltage_mean_v.ndim == voltage_std_v.ndim == 1
        and input_v.size == voltage_mean_v.size == voltage_std_v.size
        and input_v.size >= 2
    ):
        raise ValueError("Los vectores de experimento 4 deben tener igual tamaño >= 2.")
    if (
        not np.all(np.isfinite(input_v))
        or not np.all(np.isfinite(voltage_mean_v))
        or not np.all(np.isfinite(voltage_std_v))
        or np.any(input_v == 0)
        or np.any(voltage_std_v < 0)
        or theoretical_gain <= 0
    ):
        raise ValueError("Datos inválidos para calcular las métricas de calibración.")

    fit = _fit_line(input_v, voltage_mean_v)
    polarity = float(np.sign(fit["slope"]))
    real_gain = abs(fit["slope"])
    fitted_voltage = fit["slope"] * input_v + fit["intercept"]
    residual_v = voltage_mean_v - fitted_voltage
    full_scale_v = float(np.ptp(voltage_mean_v))
    nonlinearity = (
        float(np.max(np.abs(residual_v)) / full_scale_v * 100.0)
        if full_scale_v > 0
        else 0.0
    )
    noise_rms_uv = voltage_std_v * 1e6
    point_gains = polarity * (voltage_mean_v - fit["intercept"]) / input_v
    rows = [
        {
            "Vin_uV": float(input_value * 1e6),
            "Vin_V": float(input_value),
            "V_prom_V": float(measured),
            "V_std_V": float(std),
            "G_puntual": float(point_gain),
            "Ruido_RMS_uV": float(noise),
            "V_fit_V": float(fitted),
            "Residual_mV": float(residual * 1e3),
            "NoLinealidad_FS_pct": nonlinearity,
            "Error_G_pct": (real_gain - theoretical_gain) / theoretical_gain * 100.0,
        }
        for input_value, measured, std, point_gain, noise, fitted, residual in zip(
            input_v,
            voltage_mean_v,
            voltage_std_v,
            point_gains,
            noise_rms_uv,
            fitted_voltage,
            residual_v,
        )
    ]
    metrics = {
        "G_teo": float(theoretical_gain),
        "G_real": float(real_gain),
        "polaridad": polarity,
        "V_offset_V": float(fit["intercept"]),
        "R2": fit["r_squared"],
        "NoLinealidad_FS_pct": nonlinearity,
        "Error_G_pct": (real_gain - theoretical_gain) / theoretical_gain * 100.0,
        "Ruido_RMS_uV_mean": float(np.mean(noise_rms_uv)),
        "Ruido_RMS_uV_median": float(np.median(noise_rms_uv)),
        "Ruido_RMS_uV_max": float(np.max(noise_rms_uv)),
        "Residual_max_abs_mV": float(np.max(np.abs(residual_v)) * 1e3),
        "V_full_scale_V": full_scale_v,
    }
    return rows, metrics


def analyze_experiment4(
    raw_root: Path, output_dir: Path
) -> dict[str, Any]:
    folder = raw_root / "fase3_exp4_barrido_voltaje_251g"
    points = []
    for path in sorted(folder.glob("ajuste_251g_*uv*.csv")):
        match = INPUT_VOLTAGE_PATTERN.search(path.name)
        if not match:
            continue
        input_uv = float(match.group(1))
        dataset = _load_samples(path)
        window = _selected_window(dataset, 40.0, clamp_to_first_sample=True)
        stats = _window_voltage_stats(window)
        points.append(
            {
                "filename": path.name,
                "input_v": input_uv * 1e-6,
                "voltage_mean_v": float(stats["voltage_mean_v"]),
                "voltage_std_v": float(stats["voltage_std_v"]),
                "sample_count": int(stats["sample_count"]),
            }
        )
    points.sort(key=lambda point: point["input_v"])
    if len(points) < 2:
        raise FileNotFoundError(f"No hay suficientes datos válidos en {folder}.")
    rows, metrics = calculate_experiment4_metrics(
        np.asarray([point["input_v"] for point in points], dtype=float),
        np.asarray([point["voltage_mean_v"] for point in points], dtype=float),
        np.asarray([point["voltage_std_v"] for point in points], dtype=float),
    )
    for point, row in zip(points, rows):
        row["Archivo"] = point["filename"]
        row["Muestras_Ventana"] = point["sample_count"]
        row["Ventana_Final_s"] = 40.0
    _write_csv(output_dir / "exp4_barrido_voltaje_251g_resumen.csv", rows)
    _plot_experiment4(
        output_dir / "exp4_barrido_voltaje_251g.png",
        rows,
        metrics,
    )
    metrics.update(
        {
            "files_analyzed": len(points),
            "input_min_uV": float(min(point["input_v"] for point in points) * 1e6),
            "input_max_uV": float(max(point["input_v"] for point in points) * 1e6),
            "analysis_window_s": 40.0,
            "nonlinearity_definition": (
                "max(abs(residual)) divided by measured output full-scale span"
            ),
        }
    )
    return metrics


def _plot_experiment4(
    path: Path,
    rows: list[dict[str, Any]],
    metrics: dict[str, float],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    input_uv = np.asarray([row["Vin_uV"] for row in rows], dtype=float)
    voltage = np.asarray([row["V_prom_V"] for row in rows], dtype=float)
    point_gain = np.asarray([row["G_puntual"] for row in rows], dtype=float)
    fitted = np.asarray([row["V_fit_V"] for row in rows], dtype=float)
    residuals = np.asarray([row["Residual_mV"] for row in rows], dtype=float)
    figure, axes = plt.subplots(3, 1, figsize=(10, 12), sharex=True)
    axes[0].plot(input_uv, voltage, "o", label="Medición")
    axes[0].plot(
        input_uv,
        fitted,
        "-",
        label=f"Ajuste lineal, $R^2$={metrics['R2']:.6f}",
    )
    axes[0].set_ylabel("$V_{out}$ (V)")
    axes[0].set_title("Curva de transferencia ($G_{teo}=251$)")
    axes[0].grid(True, alpha=0.3)
    axes[0].legend()

    axes[1].plot(input_uv, point_gain, "o-", label="$G_{puntual}$")
    axes[1].axhline(metrics["G_real"], color="tab:red", label="$G_{real}$")
    axes[1].axhline(metrics["G_teo"], color="black", linestyle="--", label="$G_{teo}$")
    axes[1].set_ylabel("Ganancia (V/V)")
    axes[1].set_title("Ganancia puntual")
    axes[1].grid(True, alpha=0.3)
    axes[1].legend()

    axes[2].axhline(0.0, color="black", linewidth=0.8)
    axes[2].plot(input_uv, residuals, "o-")
    axes[2].set_xlabel("$V_{in}$ (µV)")
    axes[2].set_ylabel("Residual (mV)")
    axes[2].set_title("Residuales del ajuste")
    axes[2].grid(True, alpha=0.3)
    figure.tight_layout()
    figure.savefig(path, dpi=300)
    plt.close(figure)


def _drift_by_blocks(
    times_s: np.ndarray,
    values_v: np.ndarray,
    *,
    block_seconds: float = 10.0,
) -> tuple[list[dict[str, float]], float | None]:
    start = float(times_s.min())
    elapsed = times_s - start
    block_index = np.floor(elapsed / block_seconds).astype(int)
    blocks = []
    for index in np.unique(block_index):
        mask = block_index == index
        blocks.append(
            {
                "block_start_s": float(times_s[mask].min()),
                "block_end_s": float(times_s[mask].max()),
                "block_mean_v": float(np.mean(values_v[mask])),
                "sample_count": int(np.count_nonzero(mask)),
            }
        )
    if len(blocks) < 2:
        return blocks, None
    centers = np.asarray(
        [(block["block_start_s"] + block["block_end_s"]) / 2 for block in blocks]
    )
    means = np.asarray([block["block_mean_v"] for block in blocks])
    return blocks, float(linregress(centers, means).slope)


def _temporal_segment(
    dataset: RawCsvDataset,
    samples: pd.DataFrame,
    segment_name: str,
) -> tuple[dict[str, Any], list[dict[str, float]]]:
    times = samples[TIME_COLUMN].to_numpy(dtype=float)
    values = samples[VOLTAGE_COLUMN].to_numpy(dtype=float)
    rate = _metadata_float(dataset.metadata, "Frecuencia_Muestreo_Fs_Hz", 1000.0)
    nominal_dt = _metadata_float(
        dataset.metadata,
        "Periodo_Muestreo_dt_s",
        1.0 / rate,
    )
    gaps = summarize_time_gaps(times, nominal_dt)
    blocks, block_drift = _drift_by_blocks(times, values)
    overall_drift = float(linregress(times, values).slope) if times.size > 1 else 0.0
    ac_rms = float(np.sqrt(np.mean(np.square(values - np.mean(values)))))
    return (
        {
            "Archivo": "",
            "Segmento": segment_name,
            "Duracion_s": float(times[-1] - times[0]),
            "Muestras": int(values.size),
            "Media_DC_V": float(np.mean(values)),
            "Ruido_AC_RMS_uV": ac_rms * 1e6,
            "Pico_a_Pico_uV": float(np.ptp(values)) * 1e6,
            "Deriva_Lineal_V_s": overall_drift,
            "Deriva_Bloques_10s_V_s": block_drift,
            "Bloques_10s": len(blocks),
            "dt_nominal_s": gaps["nominal_dt_s"],
            "dt_mediana_s": gaps["median_dt_s"],
            "dt_max_s": gaps["max_dt_s"],
            "Huecos_mayores_1_5dt": gaps["gaps_over_1_5x_nominal"],
            "Continuidad_Sin_Huecos": gaps["gaps_over_1_5x_nominal"] == 0,
        },
        blocks,
    )


def analyze_temporal_stability(
    raw_root: Path, output_dir: Path
) -> dict[str, Any]:
    folder = raw_root / "fase4_estabilidad_temporal"
    files = sorted(folder.glob("*.csv"))
    rows: list[dict[str, Any]] = []
    plot_data: list[tuple[str, np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = []
    for path in files:
        dataset = _load_samples(path)
        full = dataset.samples.sort_values(TIME_COLUMN).reset_index(drop=True)
        last_start = max(
            float(full[TIME_COLUMN].min()),
            float(full[TIME_COLUMN].max()) - 40.0,
        )
        tail = full.loc[full[TIME_COLUMN] >= last_start].reset_index(drop=True)
        if tail.empty:
            raise ValueError(f"{path.name}: los últimos 40 s no tienen muestras.")
        file_rows = []
        block_values = []
        for segment_name, segment in (("completo", full), ("ultimos_40s", tail)):
            row, blocks = _temporal_segment(dataset, segment, segment_name)
            row["Archivo"] = path.name
            file_rows.append(row)
            if segment_name == "ultimos_40s":
                block_values = blocks
        rows.extend(file_rows)
        plot_data.append(
            (
                path.name,
                full[TIME_COLUMN].to_numpy(dtype=float),
                full[VOLTAGE_COLUMN].to_numpy(dtype=float),
                tail[TIME_COLUMN].to_numpy(dtype=float),
                tail[VOLTAGE_COLUMN].to_numpy(dtype=float),
            )
        )
    if not rows:
        raise FileNotFoundError(f"No hay CSV de estabilidad temporal en {folder}.")

    _write_csv(output_dir / "estabilidad_temporal_resumen.csv", rows)
    plot_path = output_dir / "estabilidad_temporal_v10mv_251.png"
    _plot_temporal_stability(plot_path, plot_data)
    full_rows = [row for row in rows if row["Segmento"] == "completo"]
    return {
        "files_analyzed": len(files),
        "segments": len(rows),
        "all_recordings_continuous": all(
            row["Continuidad_Sin_Huecos"] for row in full_rows
        ),
        "max_observed_dt_s": float(max(row["dt_max_s"] for row in full_rows)),
        "last_40s_ac_rms_uV": {
            row["Archivo"]: row["Ruido_AC_RMS_uV"]
            for row in rows
            if row["Segmento"] == "ultimos_40s"
        },
    }


def _plot_temporal_stability(
    path: Path,
    data: list[tuple[str, np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    figure, axes = plt.subplots(2, 1, figsize=(12, 8))
    for filename, full_time, full_voltage, tail_time, tail_voltage in data:
        axes[0].plot(full_time, full_voltage, linewidth=0.4, label=filename)
        axes[1].plot(
            tail_time - tail_time[0],
            tail_voltage,
            linewidth=0.6,
            label=filename,
        )
    axes[0].set_title("Voltaje medido durante toda la captura")
    axes[0].set_xlabel("Tiempo hardware (s)")
    axes[0].set_ylabel("Voltaje AI0 (V)")
    axes[1].set_title("Ventana final de 40 s")
    axes[1].set_xlabel("Tiempo desde inicio de ventana (s)")
    axes[1].set_ylabel("Voltaje AI0 (V)")
    for axis in axes:
        axis.grid(True, alpha=0.3)
        if len(data) <= 8:
            axis.legend()
    figure.tight_layout()
    figure.savefig(path, dpi=300)
    plt.close(figure)


def analyze_all(
    raw_root: Path,
    phase3_output: Path,
    phase4_output: Path,
) -> dict[str, Any]:
    phase3_output.mkdir(parents=True, exist_ok=True)
    phase4_output.mkdir(parents=True, exist_ok=True)
    phase3_summary = {
        "exp1_sin_carga": analyze_experiment1(raw_root, phase3_output),
        "exp2_silencios_70ms": analyze_experiment2(raw_root, phase3_output),
        "exp3_barrido_ganancia_500uv": analyze_experiment3(
            raw_root, phase3_output
        ),
        "exp4_barrido_voltaje_251g": analyze_experiment4(
            raw_root, phase3_output
        ),
    }
    phase4_summary = analyze_temporal_stability(raw_root, phase4_output)
    _write_json(
        phase3_output / "fase3_calibracion_metricas.json",
        phase3_summary,
    )
    _write_json(phase4_output / "estabilidad_temporal_metricas.json", phase4_summary)
    return {"fase3": phase3_summary, "fase4": phase4_summary}


def main() -> int:
    arguments = parse_arguments()
    try:
        summary = analyze_all(
            arguments.raw_root,
            arguments.phase3_output,
            arguments.phase4_output,
        )
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    except (FileNotFoundError, OSError, ValueError, KeyError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
