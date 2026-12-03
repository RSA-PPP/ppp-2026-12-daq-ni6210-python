"""Read and write hardware-timed raw DAQ CSV recordings."""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Sequence

import pandas as pd


RAW_COLUMNS = (
    "Indice_Muestra",
    "Tiempo_Hardware_s",
    "Voltaje_ai0_DIFF_V",
    "Carga_Instantanea_Ton",
    "ai1_DIFF_V",
    "ai2_RSE_V",
)
DEFAULT_CHANNELS = "ai0(DIFF); ai1(DIFF); ai2(RSE)"
RAW_DESCRIPTION = (
    "SECUENCIA DE MUESTREO REAL EN BRUTO (ALTA VELOCIDAD HARDWARE DAQ)"
)
RAW_NOTE = (
    "Las columnas de voltaje contienen la lectura directa del ADC sin tara, "
    "sin filtrado ni promediado"
)


@dataclass(frozen=True)
class RawCsvDataset:
    """Parsed metadata and sample table from one raw acquisition CSV."""

    metadata: dict[str, str]
    samples: pd.DataFrame


def _read_preamble(path: Path) -> dict[str, str]:
    metadata: dict[str, str] = {}
    found_table = False
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        for line in file:
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith("#"):
                content = stripped[1:].strip()
                fields = next(csv.reader([content]))
                if len(fields) >= 2:
                    metadata[fields[0].strip()] = fields[1].strip()
                elif content:
                    metadata["Descripcion"] = content
                continue
            found_table = True
            break
    if not found_table:
        raise ValueError(f"No se encontró una tabla CSV en {path}.")
    return metadata


def read_raw_csv(
    path: str | Path,
    *,
    usecols: Sequence[str] | None = None,
) -> RawCsvDataset:
    """Read a raw CSV with any number of leading comments and blank lines."""
    csv_path = Path(path)
    if not csv_path.is_file():
        raise FileNotFoundError(f"No existe el archivo CSV: {csv_path}")

    metadata = _read_preamble(csv_path)
    samples = pd.read_csv(
        csv_path,
        comment="#",
        skip_blank_lines=True,
        encoding="utf-8-sig",
        usecols=usecols,
    )
    if samples.empty:
        raise ValueError(f"La tabla CSV no contiene muestras: {csv_path}")
    return RawCsvDataset(metadata=metadata, samples=samples)


def write_raw_csv(
    path: str | Path,
    rows: Iterable[Mapping[str, object] | Sequence[object]],
    *,
    recording_label: str,
    start_timestamp: str,
    sampling_rate_hz: float,
    excitation_voltage_v: float,
    channels: str = DEFAULT_CHANNELS,
) -> Path:
    """Write raw samples using the canonical metadata preamble and six columns."""
    if not recording_label.strip():
        raise ValueError("recording_label no puede estar vacío.")
    if not start_timestamp.strip():
        raise ValueError("start_timestamp no puede estar vacío.")
    if not channels.strip():
        raise ValueError("channels no puede estar vacío.")
    if (
        not math.isfinite(float(sampling_rate_hz))
        or sampling_rate_hz <= 0
        or not math.isfinite(float(excitation_voltage_v))
    ):
        raise ValueError("La frecuencia y excitación deben ser valores finitos válidos.")

    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as file:
        file.write(f"# {RAW_DESCRIPTION}\n")
        file.write(
            "# Modo_Adquisicion,CONTINUOUS_HARDWARE_TIMED "
            "(Sin huecos entre bloques)\n"
        )
        file.write(f"# Etiqueta_Grabacion,{recording_label}\n")
        file.write(f"# Fecha_Hora_Inicio,{start_timestamp}\n")
        file.write("# Tarjeta_DAQ,NI-USB-6210\n")
        file.write(f"# Frecuencia_Muestreo_Fs_Hz,{float(sampling_rate_hz):.12g}\n")
        file.write(
            f"# Periodo_Muestreo_dt_s,{1.0 / float(sampling_rate_hz):.12g}\n"
        )
        file.write(
            f"# V_excitacion_puente_V,{float(excitation_voltage_v):.12g}\n"
        )
        file.write(f'# Nota_Voltajes_Crudos,"{RAW_NOTE}"\n')
        file.write(f"# Canales_Configurados,{channels}\n")
        file.write("\n")

        writer = csv.writer(file)
        writer.writerow(RAW_COLUMNS)
        for row in rows:
            if isinstance(row, Mapping):
                try:
                    values = [row[column] for column in RAW_COLUMNS]
                except KeyError as error:
                    raise ValueError(
                        f"Falta la columna requerida {error.args[0]}."
                    ) from error
            else:
                values = list(row)
            if len(values) != len(RAW_COLUMNS):
                raise ValueError(
                    f"Cada muestra debe tener exactamente {len(RAW_COLUMNS)} valores."
                )
            writer.writerow(values)
    return output
