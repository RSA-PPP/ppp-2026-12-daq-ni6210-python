"""Display the INA114AP output acquired through AI1/AI9.

This is a finite-window digital oscilloscope for the conditioned J1 signal.
The differential NI-DAQmx channel ``ai1`` uses its hardware pair AI1/AI9.
It cannot display SIG+/SIG- before the INA114AP unless those signals are also
wired to another differential input pair.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import yaml
from nidaqmx import Task
from nidaqmx.constants import AcquisitionType, TerminalConfiguration


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "software" / "sensors_config.yaml"
SATURATION_LIMIT_V = 6.8


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Osciloscopio digital para la salida del INA114AP en AI1/AI9."
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--channel-id", default="CH02")
    parser.add_argument("--rate", type=float, default=10_000.0)
    parser.add_argument("--samples", type=int, default=5_000)
    parser.add_argument(
        "--no-plot",
        action="store_true",
        help="Solo imprime las medidas, sin abrir la ventana gráfica.",
    )
    return parser.parse_args()


def load_channel(config_path: Path, channel_id: str) -> tuple[str, dict[str, Any]]:
    if not config_path.is_file():
        raise FileNotFoundError(f"No existe la configuración: {config_path}")
    with config_path.open("r", encoding="utf-8") as config_file:
        configuration = yaml.safe_load(config_file) or {}

    device_name = configuration.get("device_name")
    channels = configuration.get("channels")
    if not isinstance(device_name, str) or not device_name:
        raise ValueError("device_name no está definido en el YAML.")
    if not isinstance(channels, list):
        raise ValueError("El YAML no contiene una lista de canales.")

    for channel in channels:
        if isinstance(channel, dict) and channel.get("id") == channel_id:
            return device_name, channel
    raise ValueError(f"No se encontró '{channel_id}' en el YAML.")


def acquire_output(
    device_name: str,
    channel: dict[str, Any],
    *,
    rate: float,
    samples: int,
) -> np.ndarray:
    if rate <= 0 or samples <= 1:
        raise ValueError("rate debe ser positivo y samples mayor que uno.")
    if channel.get("terminal_config", "").upper() != "DIFFERENTIAL":
        raise ValueError("El canal debe estar configurado como DIFFERENTIAL.")

    physical_name = channel.get("physical_name")
    voltage_range = channel.get("voltage_range")
    if not isinstance(physical_name, str):
        raise ValueError("physical_name inválido en el YAML.")
    if (
        not isinstance(voltage_range, list)
        or len(voltage_range) != 2
        or voltage_range[0] >= voltage_range[1]
    ):
        raise ValueError("voltage_range inválido en el YAML.")

    with Task() as task:
        task.ai_channels.add_ai_voltage_chan(
            physical_channel=f"{device_name}/{physical_name}",
            name_to_assign_to_channel=str(channel.get("id")),
            terminal_config=TerminalConfiguration.DIFF,
            min_val=float(voltage_range[0]),
            max_val=float(voltage_range[1]),
        )
        task.timing.cfg_samp_clk_timing(
            rate=rate,
            sample_mode=AcquisitionType.FINITE,
            samps_per_chan=samples,
        )
        task.start()
        raw_data = task.read(
            number_of_samples_per_channel=samples,
            timeout=max(10.0, samples / rate + 5.0),
        )

    values = np.asarray(raw_data, dtype=float)
    if values.ndim != 1 or values.size != samples:
        raise ValueError(
            f"La lectura devolvió forma {values.shape}; se esperaba ({samples},)."
        )
    if not np.all(np.isfinite(values)):
        raise ValueError("La lectura contiene valores no finitos.")
    return values


def estimate_frequency(values: np.ndarray, rate: float) -> float:
    centered = values - np.mean(values)
    crossings = np.count_nonzero(
        (centered[:-1] <= 0.0) & (centered[1:] > 0.0)
    )
    duration = (values.size - 1) / rate
    return float(crossings / duration) if duration > 0 else 0.0


def dominant_frequency(values: np.ndarray, rate: float) -> float:
    centered = values - np.mean(values)
    spectrum = np.abs(np.fft.rfft(centered))
    frequencies = np.fft.rfftfreq(values.size, d=1.0 / rate)
    if spectrum.size <= 1:
        return 0.0
    return float(frequencies[1 + np.argmax(spectrum[1:])])


def print_measurements(values: np.ndarray, rate: float) -> None:
    rms = float(np.sqrt(np.mean(np.square(values))))
    peak_to_peak = float(np.ptp(values))
    saturated = bool(np.any(np.abs(values) >= SATURATION_LIMIT_V))
    print("\n--- Osciloscopio digital: salida INA114AP (AI1/AI9) ---")
    print(f"Muestras: {values.size}")
    print(f"Ventana: {values.size / rate:.6f} s")
    print(f"Frecuencia por cruces: {estimate_frequency(values, rate):.6f} Hz")
    print(f"Frecuencia dominante FFT: {dominant_frequency(values, rate):.6f} Hz")
    print(f"Offset DC: {np.mean(values):.9f} V")
    print(f"Vpp: {peak_to_peak:.9f} V")
    print(f"RMS: {rms:.9f} V")
    print(f"Máximo: {np.max(values):.9f} V")
    print(f"Mínimo: {np.min(values):.9f} V")
    print(f"Saturación metrológica (±{SATURATION_LIMIT_V:g} V): "
          f"{'SÍ' if saturated else 'NO'}")


def plot_measurements(values: np.ndarray, rate: float) -> None:
    time_axis = np.arange(values.size) / rate
    centered = values - np.mean(values)
    frequencies = np.fft.rfftfreq(values.size, d=1.0 / rate)
    spectrum = np.abs(np.fft.rfft(centered)) * 2.0 / values.size

    figure, axes = plt.subplots(2, 1, figsize=(11, 7), constrained_layout=True)
    axes[0].plot(time_axis, values, linewidth=0.8)
    axes[0].axhline(SATURATION_LIMIT_V, color="red", linestyle="--")
    axes[0].axhline(-SATURATION_LIMIT_V, color="red", linestyle="--")
    axes[0].set_title("Salida acondicionada del INA114AP")
    axes[0].set_xlabel("Tiempo (s)")
    axes[0].set_ylabel("Voltaje (V)")
    axes[0].grid(True)

    axes[1].plot(frequencies, spectrum, linewidth=0.8)
    axes[1].set_xlim(0.0, rate / 2.0)
    axes[1].set_title("Espectro de amplitud")
    axes[1].set_xlabel("Frecuencia (Hz)")
    axes[1].set_ylabel("Amplitud (V)")
    axes[1].grid(True)
    figure.show()
    plt.show()


def main() -> int:
    arguments = parse_arguments()
    try:
        if arguments.rate < 2.0 * 500.0:
            print(
                "ADVERTENCIA: para una señal de 500 Hz se recomienda "
                "una frecuencia de muestreo superior a 1 kHz.",
                file=sys.stderr,
            )
        device_name, channel = load_channel(
            arguments.config,
            arguments.channel_id,
        )
        values = acquire_output(
            device_name,
            channel,
            rate=arguments.rate,
            samples=arguments.samples,
        )
        print_measurements(values, arguments.rate)
        if not arguments.no_plot:
            plot_measurements(values, arguments.rate)
    except (FileNotFoundError, ValueError, OSError, RuntimeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
