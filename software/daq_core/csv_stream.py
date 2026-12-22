"""Lectura rápida y estricta de los CSV crudos de sesión y de su historial."""

from __future__ import annotations

import csv
import math
import re
from collections.abc import Callable
from datetime import datetime
from itertools import islice
from pathlib import Path
from typing import Any

import numpy as np

ESQUEMA_ESPERADO = (
    "Indice_Muestra,Tiempo_Hardware_s,Voltaje_aiN_(DIFF|RSE)_V,"
    "Carga_Instantanea_Ton,[aiN_(DIFF|RSE)_V...]"
)
LINEAS_POR_BLOQUE = 20_000
BYTES_DE_COLA = 8192


class CargaCancelada(Exception):
    """La lectura se interrumpió a petición del usuario."""


def _error_formato() -> ValueError:
    return ValueError(
        "Formato de CSV obsoleto o incompatible con la version actual. "
        f"Se esperaba: {ESQUEMA_ESPERADO}"
    )


def interpretar_cabecera(cabecera: list[str]) -> dict[str, int]:
    """Valida la cabecera y devuelve ``{canal: columna}``."""
    if (
        len(cabecera) < 4
        or cabecera[:2] != ["Indice_Muestra", "Tiempo_Hardware_s"]
        or cabecera[3] != "Carga_Instantanea_Ton"
    ):
        raise _error_formato()
    principal = re.fullmatch(r"Voltaje_(ai\d+)_(DIFF|RSE)_V", cabecera[2])
    if principal is None:
        raise _error_formato()
    columnas = {principal.group(1): 2}
    for indice, nombre in enumerate(cabecera[4:], 4):
        canal = re.fullmatch(r"(ai\d+)_(DIFF|RSE)_V", nombre)
        if canal is None or canal.group(1) in columnas:
            raise _error_formato()
        columnas[canal.group(1)] = indice
    return columnas


def _leer_preambulo(archivo: Any) -> tuple[dict[str, str], list[str], int]:
    """Consume comentarios y cabecera; devuelve metadatos, cabecera y su línea."""
    metadatos: dict[str, str] = {}
    for numero, linea in enumerate(archivo, 1):
        try:
            fila = next(csv.reader([linea], strict=True), [])
        except csv.Error as error:
            raise ValueError(f"Linea {numero}: CSV mal formado ({error}).") from error
        if not any(celda.strip() for celda in fila):
            continue
        if fila[0].strip().startswith("#"):
            if len(fila) > 1:
                metadatos[fila[0].strip().lstrip("# ").lower()] = fila[1].strip()
            continue
        return metadatos, [celda.strip() for celda in fila], numero
    raise _error_formato()


def _bloque_rapido(lineas: list[str], columnas: int) -> np.ndarray | None:
    """Convierte un bloque homogéneo; ``None`` si requiere la revisión estricta."""
    separadores = columnas - 1
    if any(linea.count(",") != separadores for linea in lineas):
        return None
    try:
        valores = np.array(
            list(map(float, ",".join(lineas).split(","))), dtype=np.float64
        )
    except ValueError:
        return None
    if not np.isfinite(valores).all():
        return None
    return valores.reshape(len(lineas), columnas)


def _bloque_estricto(
    lineas: list[str], columnas: int, linea_base: int
) -> np.ndarray | None:
    """Revisa fila por fila e informa la línea exacta del primer error."""
    filas: list[list[float]] = []
    lector = csv.reader(lineas, strict=True)
    try:
        for fila in lector:
            numero = linea_base + lector.line_num
            if not any(celda.strip() for celda in fila):
                continue
            if len(fila) != columnas:
                raise ValueError(
                    f"Linea {numero}: fila truncada; se esperaban {columnas} "
                    f"columnas y se encontraron {len(fila)}."
                )
            try:
                valores = [float(celda) for celda in fila]
            except ValueError as error:
                raise ValueError(
                    f"Linea {numero}: valor no numerico ({error})."
                ) from error
            if not all(map(math.isfinite, valores)):
                raise ValueError(f"Linea {numero}: valor NaN/Inf no valido.")
            filas.append(valores)
    except csv.Error as error:
        raise ValueError(
            f"Linea {linea_base + lector.line_num}: CSV mal formado ({error})."
        ) from error
    return np.array(filas, dtype=np.float64) if filas else None


def leer_csv_experimento(
    ruta: str | Path,
    *,
    cancelado: Callable[[], bool] | None = None,
    progreso: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    """Lee un CSV crudo de sesión completo.

    Cada bloque se convierte con ``split``; solo si algo no cuadra se repasa con
    ``csv.reader(strict=True)``, que ubica la línea del error. Se conservan el
    tiempo y los voltajes: el índice y la carga se validan y se descartan.
    """
    ruta = Path(ruta)
    total_bytes = max(1, ruta.stat().st_size)
    try:
        with open(ruta, "r", encoding="utf-8-sig", newline="") as archivo:
            metadatos, cabecera, linea = _leer_preambulo(archivo)
            canales = interpretar_cabecera(cabecera)
            tiempos: list[np.ndarray] = []
            series: dict[str, list[np.ndarray]] = {nombre: [] for nombre in canales}
            while lineas := list(islice(archivo, LINEAS_POR_BLOQUE)):
                if cancelado is not None and cancelado():
                    raise CargaCancelada("Carga del CSV cancelada.")
                bloque = _bloque_rapido(lineas, len(cabecera))
                if bloque is None:
                    bloque = _bloque_estricto(lineas, len(cabecera), linea)
                linea += len(lineas)
                if bloque is not None:
                    tiempos.append(bloque[:, 1].copy())
                    for nombre, columna in canales.items():
                        series[nombre].append(bloque[:, columna].copy())
                if progreso is not None:
                    progreso(min(1.0, archivo.buffer.tell() / total_bytes))
    except UnicodeDecodeError as error:
        raise ValueError(f"El archivo no es texto UTF-8 valido ({error}).") from error

    if sum(parte.size for parte in tiempos) < 2:
        raise ValueError(
            "El CSV actual debe contener al menos dos filas de muestras numericas."
        )
    tiempo = np.concatenate(tiempos)
    datos = {nombre: np.concatenate(series.pop(nombre)) for nombre in canales}
    return {
        "time": tiempo,
        "channels": datos,
        "fs": _frecuencia(metadatos, tiempo),
        "path": str(ruta.resolve()),
        "metadata": metadatos,
    }


# Nombre usado por la aplicación de referencia.
_leer_csv_experimento = leer_csv_experimento


def _frecuencia(metadatos: dict[str, str], tiempo: np.ndarray) -> float:
    texto = metadatos.get("frecuencia_muestreo_fs_hz")
    if texto:
        try:
            fs = float(texto)
        except ValueError as error:
            raise ValueError("Frecuencia de muestreo no numerica.") from error
        if math.isfinite(fs) and fs > 0:
            return fs
        raise ValueError("La frecuencia de muestreo debe ser positiva y finita.")
    pasos = np.diff(tiempo)
    pasos = pasos[pasos > 0]
    return 1.0 / float(np.median(pasos)) if pasos.size else 1000.0


def _ultima_fila(ruta: Path) -> list[str]:
    """Última fila de datos leyendo solo la cola del archivo."""
    with open(ruta, "rb") as archivo:
        archivo.seek(max(0, ruta.stat().st_size - BYTES_DE_COLA))
        cola = archivo.read().decode("utf-8", errors="replace")
    for linea in reversed(cola.splitlines()):
        if linea.strip() and not linea.lstrip().startswith("#"):
            return next(csv.reader([linea]))
    return []


def _resumir_csv(ruta: Path, base: Path) -> dict[str, Any] | None:
    with open(ruta, "r", encoding="utf-8-sig", errors="replace", newline="") as archivo:
        metadatos, cabecera, _ = _leer_preambulo(archivo)
    normalizada = [nombre.lower() for nombre in cabecera]
    heredado = "calibracion_promedios" in ruta.name.lower()
    try:
        interpretar_cabecera(cabecera)
        compatible = not heredado
    except ValueError:
        compatible = False
    columna_tiempo = next(
        (i for i, nombre in enumerate(normalizada) if "tiempo" in nombre), None
    )
    if columna_tiempo is None:
        return None  # p. ej. calibracion_patron_*.csv, que no es una captura

    fila = _ultima_fila(ruta)
    muestras = duracion = None
    try:
        duracion = float(fila[columna_tiempo])
        if compatible:
            muestras = int(float(fila[0])) + 1
    except (ValueError, IndexError):
        pass  # sin datos o con marca de tiempo textual
    carpeta = ruta.parent.relative_to(base).as_posix()
    modificado = ruta.stat().st_mtime
    return {
        "id": metadatos.get("id_secuencia") or "-",
        "session": metadatos.get("id_sesion") or carpeta,
        "date": metadatos.get("fecha_hora_inicio")
        or datetime.fromtimestamp(modificado).strftime("%Y-%m-%d %H:%M:%S"),
        "type": metadatos.get("tipo_ensayo", "CapturaCSV"),
        "samples": muestras,
        "duration": duracion,
        "file": ruta.name,
        "path": str(ruta),
        "compatible": compatible,
        "mtime": modificado,
    }


def escanear_historial_csv(carpeta_base: str | Path) -> list[dict[str, Any]]:
    """Resume cada CSV leyendo solo el preámbulo y los últimos 8 kB."""
    base = Path(carpeta_base)
    registros = []
    for ruta in base.rglob("*.csv") if base.is_dir() else ():
        try:
            registro = _resumir_csv(ruta, base)
        except (OSError, ValueError, csv.Error):
            continue
        if registro is not None:
            registros.append(registro)
    registros.sort(key=lambda registro: registro["mtime"], reverse=True)
    return registros
