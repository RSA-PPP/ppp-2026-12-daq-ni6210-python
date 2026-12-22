"""Capture all configured analog channels to the Phase 5 raw-CSV format."""

from __future__ import annotations

import argparse
import csv
import math
import queue
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from nidaqmx import Task
from nidaqmx.constants import AcquisitionType, TerminalConfiguration

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "software" / "sensors_config.yaml"
try:
    from software.daq_core.config_loader import ConfigLoader
except ModuleNotFoundError as error:
    if error.name != "software":
        raise
    sys.path.insert(0, str(PROJECT_ROOT))
    from software.daq_core.config_loader import ConfigLoader


TERMINALS = {
    "RSE": TerminalConfiguration.RSE,
    "NRSE": TerminalConfiguration.NRSE,
    "DIFFERENTIAL": TerminalConfiguration.DIFF,
}
QUEUE_BLOCKS = 16


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Captura todos los canales analogicos configurados en una tabla "
            "cruda compatible con los CSV de adquisicion continua del proyecto."
        )
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--rate", type=float, default=1000.0)
    parser.add_argument("--duration-seconds", type=float, default=60.0)
    parser.add_argument("--samples-per-read", type=int, default=1000)
    parser.add_argument("--label", default="canales")
    parser.add_argument("--sequence", type=int, default=1)
    parser.add_argument("--rg-ohms", type=float, default=None)
    parser.add_argument("--load-sensitivity-ton-per-v", type=float, default=None)
    parser.add_argument("--replace", action="store_true")
    return parser.parse_args()


def _channel_column(channel: Any) -> str:
    physical_name = str(channel.physical_name)
    terminal = channel.terminal_config.upper()
    suffix = "DIFF" if terminal == "DIFFERENTIAL" else terminal
    if physical_name.lower() == "ai0" and suffix == "DIFF":
        return "Voltaje_ai0_DIFF_V"
    return f"{physical_name}_{suffix}_V"


def csv_fields(channels: list[Any]) -> list[str]:
    channel_columns = [_channel_column(channel) for channel in channels]
    if "Voltaje_ai0_DIFF_V" not in channel_columns:
        raise ValueError("La configuracion debe incluir ai0 diferencial.")
    ordered = ["Voltaje_ai0_DIFF_V", "Carga_Instantanea_Ton"]
    ordered.extend(
        column for column in channel_columns if column != "Voltaje_ai0_DIFF_V"
    )
    return ["Indice_Muestra", "Tiempo_Hardware_s", *ordered]


def validate_matrix(
    raw_data: Any,
    channel_count: int,
    sample_count: int,
) -> np.ndarray:
    values = np.asarray(raw_data, dtype=float)
    expected = (channel_count, sample_count)
    if values.shape != expected:
        raise ValueError(
            f"Forma de lectura inesperada: {values.shape}; se esperaba {expected}."
        )
    if not np.all(np.isfinite(values)):
        raise ValueError("La adquisicion contiene voltajes no finitos.")
    return values


def _metadata_rows(
    *,
    session_id: str,
    sequence: int,
    label: str,
    timestamp: str,
    rate: float,
    rg_ohms: float | None,
    channels: list[Any],
    load_sensitivity_ton_per_v: float | None,
) -> list[tuple[str, str]]:
    strain_channel = next(
        (
            channel
            for channel in channels
            if channel.sensor_type == "strain_gauge_bridge"
            and channel.physical_name.lower() == "ai0"
        ),
        None,
    )
    excitation = (
        float(strain_channel.excitation_voltage_v)
        if strain_channel and strain_channel.excitation_voltage_v is not None
        else ""
    )
    gain = (
        float(strain_channel.amplifier_gain)
        if strain_channel and strain_channel.amplifier_gain is not None
        else ""
    )
    configured = "; ".join(
        f"{channel.physical_name}("
        f"{'DIFF' if channel.terminal_config.upper() == 'DIFFERENTIAL' else channel.terminal_config})"
        for channel in channels
    )
    rows = [
        ("ID_Sesion", session_id),
        ("ID_Secuencia", str(sequence)),
        ("Tipo_Ensayo", "CapturaCSV"),
        ("Etiqueta_Grabacion", label),
        ("Fecha_Hora_Inicio", timestamp),
        ("Tarjeta_DAQ", "NI-USB-6210"),
        ("Frecuencia_Muestreo_Fs_Hz", f"{rate:.12g}"),
        ("Rg_Ohmios", "" if rg_ohms is None else f"{rg_ohms:.12g}"),
        ("Ganancia_INA114", "" if gain == "" else f"{gain:.12g}"),
        ("V_excitacion_puente_V", "" if excitation == "" else f"{excitation:.12g}"),
        ("Canales_Configurados", configured),
        ("Nota_Voltajes_Crudos", "Lectura ADC directa; no filtrada ni promediada"),
        (
            "Sensibilidad_Carga_Ton_V",
            ""
            if load_sensitivity_ton_per_v is None
            else f"{load_sensitivity_ton_per_v:.12g}",
        ),
    ]
    return rows


class CsvBlockWriter:
    """Write acquisition blocks on a separate thread; never silently drop blocks."""

    def __init__(
        self,
        output: Path,
        fields: list[str],
        metadata: list[tuple[str, str]],
        channels: list[Any],
        *,
        rate: float,
        load_sensitivity_ton_per_v: float | None,
        replace: bool,
    ) -> None:
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.exists() and not replace:
            raise FileExistsError(
                f"El archivo ya existe: {output}. Use --replace o indique otra ruta."
            )
        self._file = output.open("w", newline="", encoding="utf-8")
        self._file.write("# EXPERIMENTO DE ADQUISICIÓN CONTINUA — MUESTRAS CRUDAS\n")
        metadata_writer = csv.writer(self._file)
        for key, value in metadata:
            metadata_writer.writerow([f"# {key}", value])
        self._file.write("\n")
        self._writer = csv.writer(self._file)
        self._writer.writerow(fields)
        self._channels = channels
        self._channel_columns = [_channel_column(channel) for channel in channels]
        self._rate = rate
        self._load_sensitivity_ton_per_v = load_sensitivity_ton_per_v
        self._queue: queue.Queue[tuple[int, np.ndarray] | None] = queue.Queue(
            maxsize=QUEUE_BLOCKS
        )
        self._error: BaseException | None = None
        self.samples_written = 0
        self._thread = threading.Thread(
            target=self._write_loop,
            name="phase5-csv-writer",
            daemon=True,
        )
        self._thread.start()

    def enqueue(self, first_index: int, values: np.ndarray) -> None:
        while True:
            self._raise_if_failed()
            try:
                self._queue.put((first_index, values.copy()), timeout=0.1)
                return
            except queue.Full:
                continue

    def finish(self, expected_samples: int) -> None:
        while self._thread.is_alive():
            self._raise_if_failed()
            try:
                self._queue.put(None, timeout=0.1)
                break
            except queue.Full:
                continue
        self._thread.join()
        self._raise_if_failed()
        if self.samples_written != expected_samples:
            raise RuntimeError(
                f"Persistidas {self.samples_written} de {expected_samples} muestras."
            )

    def abort(self) -> None:
        while self._thread.is_alive():
            try:
                self._queue.put(None, timeout=0.1)
                break
            except queue.Full:
                continue
        self._thread.join()
        if not self._file.closed:
            self._file.close()

    def _raise_if_failed(self) -> None:
        if self._error is not None:
            raise RuntimeError("Falló la escritura del CSV de adquisición.") from self._error

    def _write_loop(self) -> None:
        try:
            while True:
                item = self._queue.get()
                if item is None:
                    break
                first_index, values = item
                ai0_index = next(
                    index
                    for index, column in enumerate(self._channel_columns)
                    if column == "Voltaje_ai0_DIFF_V"
                )
                rows = []
                for offset in range(values.shape[1]):
                    sample_index = first_index + offset
                    by_column = {
                        column: values[channel_index, offset]
                        for channel_index, column in enumerate(self._channel_columns)
                    }
                    load = ""
                    if self._load_sensitivity_ton_per_v is not None:
                        load = (
                            values[ai0_index, offset]
                            * self._load_sensitivity_ton_per_v
                        )
                    row = [
                        sample_index,
                        f"{sample_index / self._rate:.12g}",
                        f"{by_column['Voltaje_ai0_DIFF_V']:.12g}",
                        "" if load == "" else f"{load:.12g}",
                    ]
                    row.extend(
                        f"{by_column[column]:.12g}"
                        for column in self._channel_columns
                        if column != "Voltaje_ai0_DIFF_V"
                    )
                    rows.append(row)
                self._writer.writerows(rows)
                self.samples_written += values.shape[1]
                self._file.flush()
        except BaseException as error:
            self._error = error
        finally:
            self._file.close()


def capture(
    *,
    config_path: Path,
    output: Path,
    rate: float,
    duration_seconds: float,
    samples_per_read: int,
    label: str,
    sequence: int,
    rg_ohms: float | None,
    load_sensitivity_ton_per_v: float | None,
    replace: bool,
) -> dict[str, Any]:
    if not math.isfinite(rate) or rate <= 0:
        raise ValueError("rate debe ser positivo y finito.")
    if not math.isfinite(duration_seconds) or duration_seconds <= 0:
        raise ValueError("duration_seconds debe ser positivo y finito.")
    if samples_per_read <= 0 or sequence <= 0:
        raise ValueError("samples_per_read y sequence deben ser positivos.")
    if not label.strip():
        raise ValueError("label no puede estar vacio.")
    if rg_ohms is not None and (not math.isfinite(rg_ohms) or rg_ohms <= 0):
        raise ValueError("rg_ohms debe ser positivo y finito.")
    if load_sensitivity_ton_per_v is not None and (
        not math.isfinite(load_sensitivity_ton_per_v)
        or load_sensitivity_ton_per_v <= 0
    ):
        raise ValueError("La sensibilidad de carga debe ser positiva y finita.")

    loader = ConfigLoader(str(config_path))
    loader.load_and_validate()
    channels = loader.channels
    physical_names = [channel.physical_name.lower() for channel in channels]
    if len(set(physical_names)) != len(physical_names):
        raise ValueError("La configuracion contiene canales fisicos duplicados.")
    unsupported = sorted(
        {channel.terminal_config.upper() for channel in channels} - set(TERMINALS)
    )
    if unsupported:
        raise ValueError("Terminales no soportados: " + ", ".join(unsupported))

    total_samples = int(round(duration_seconds * rate))
    if total_samples <= 0:
        raise ValueError("La captura debe contener al menos una muestra.")
    fields = csv_fields(channels)
    timestamp = datetime.now(timezone.utc).isoformat()
    session_id = datetime.now(timezone.utc).strftime("sesion_%Y%m%d_%H%M%S_Calibracion")
    metadata = _metadata_rows(
        session_id=session_id,
        sequence=sequence,
        label=label,
        timestamp=timestamp,
        rate=rate,
        rg_ohms=rg_ohms,
        channels=channels,
        load_sensitivity_ton_per_v=load_sensitivity_ton_per_v,
    )
    writer = CsvBlockWriter(
        output,
        fields,
        metadata,
        channels,
        rate=rate,
        load_sensitivity_ton_per_v=load_sensitivity_ton_per_v,
        replace=replace,
    )
    captured = 0
    try:
        with Task() as task:
            for channel in channels:
                terminal = channel.terminal_config.upper()
                task.ai_channels.add_ai_voltage_chan(
                    physical_channel=f"{loader.device_name}/{channel.physical_name}",
                    name_to_assign_to_channel=channel.id,
                    terminal_config=TERMINALS[terminal],
                    min_val=channel.voltage_range[0],
                    max_val=channel.voltage_range[1],
                )
            task.timing.cfg_samp_clk_timing(
                rate=rate,
                sample_mode=AcquisitionType.CONTINUOUS,
                samps_per_chan=samples_per_read,
            )
            task.start()
            while captured < total_samples:
                count = min(samples_per_read, total_samples - captured)
                raw = task.read(
                    number_of_samples_per_channel=count,
                    timeout=max(5.0, 5.0 * count / rate),
                )
                block = validate_matrix(raw, len(channels), count)
                writer.enqueue(captured, block)
                captured += count
                if captured % max(samples_per_read * 10, 1) == 0:
                    print(f"Muestras adquiridas: {captured}/{total_samples}")
        writer.finish(total_samples)
    except BaseException:
        writer.abort()
        raise
    return {
        "output": str(output),
        "samples": captured,
        "samples_written": writer.samples_written,
        "sampling_rate_hz": rate,
        "duration_s": captured / rate,
        "columns": fields,
        "load_column_calibrated": load_sensitivity_ton_per_v is not None,
    }


def main() -> int:
    arguments = parse_arguments()
    try:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        output = arguments.output or (
            PROJECT_ROOT
            / "data"
            / "raw_samples"
            / f"experimento_canales_001_{timestamp}.csv"
        )
        result = capture(
            config_path=arguments.config,
            output=output,
            rate=arguments.rate,
            duration_seconds=arguments.duration_seconds,
            samples_per_read=arguments.samples_per_read,
            label=arguments.label,
            sequence=arguments.sequence,
            rg_ohms=arguments.rg_ohms,
            load_sensitivity_ton_per_v=arguments.load_sensitivity_ton_per_v,
            replace=arguments.replace,
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (OSError, ValueError, RuntimeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
