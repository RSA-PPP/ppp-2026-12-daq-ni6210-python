"""Reglas de la NI USB-6210 y escritura en hilo aparte del CSV crudo de sesión.

El esquema es el de los ensayos de las Fases 5 y 6:

    Indice_Muestra,Tiempo_Hardware_s,Voltaje_aiN_(DIFF|RSE)_V,
    Carga_Instantanea_Ton,[aiN_(DIFF|RSE)_V...]
"""

from __future__ import annotations

import csv
import math
import queue
import threading
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

import numpy as np

# Rangos bipolares del ADC. Los de alta ganancia solo se ofrecen en diferencial.
RANGOS_ADC_V: dict[str, tuple[float, ...]] = {
    "DIFF": (0.2, 1.0, 5.0, 10.0),
    "RSE": (5.0, 10.0),
}
RANGO_ADC_POR_DEFECTO_V = 10.0
TASA_AGREGADA_MAXIMA_SPS = 250_000
BLOQUES_EN_COLA = 64
TITULO_CSV = "# EXPERIMENTO DE ADQUISICIÓN CONTINUA — MUESTRAS CRUDAS"


class CanalSesion(Protocol):
    """Atributos que se necesitan de un canal para adquirirlo y guardarlo."""

    nombre: str
    modo_terminal: str
    rango_voltaje: float


def sanitizar_rango_adc(modo_terminal: str, valor: Any) -> float:
    """Devuelve un rango bipolar válido para el modo; ±10 V si no lo es."""
    try:
        rango = float(valor)
    except (TypeError, ValueError):
        return RANGO_ADC_POR_DEFECTO_V
    permitidos = RANGOS_ADC_V.get(modo_terminal, ())
    return rango if rango in permitidos else RANGO_ADC_POR_DEFECTO_V


def validar_tasa_agregada(fs: float, numero_canales: int) -> float:
    """Comprueba ``fs * canales`` contra el límite agregado de la NI USB-6210."""
    if not math.isfinite(fs) or fs <= 0:
        raise ValueError("La frecuencia de muestreo debe ser positiva y finita.")
    if numero_canales <= 0:
        raise ValueError("Debe haber al menos un canal activo.")
    agregada = fs * numero_canales
    if agregada > TASA_AGREGADA_MAXIMA_SPS:
        raise ValueError(
            f"{fs:g} Hz x {numero_canales} canales = {agregada:,.0f} S/s supera el "
            f"límite agregado de {TASA_AGREGADA_MAXIMA_SPS:,} S/s de la NI USB-6210. "
            "Reduzca la frecuencia o el número de canales."
        )
    return agregada


def ordenar_canales(
    canales: Sequence[CanalSesion], principal: str
) -> list[CanalSesion]:
    """Coloca primero el canal principal y conserva el orden de los demás."""
    primero = [canal for canal in canales if canal.nombre == principal]
    if len(primero) != 1:
        raise ValueError(f"El canal principal {principal!r} no está entre los activos.")
    return primero + [canal for canal in canales if canal.nombre != principal]


def cabecera_csv(canales: Sequence[CanalSesion], principal: str) -> list[str]:
    ordenados = ordenar_canales(canales, principal)
    primero = ordenados[0]
    return [
        "Indice_Muestra",
        "Tiempo_Hardware_s",
        f"Voltaje_{primero.nombre}_{primero.modo_terminal}_V",
        "Carga_Instantanea_Ton",
        *(f"{canal.nombre}_{canal.modo_terminal}_V" for canal in ordenados[1:]),
    ]


def describir_rangos(canales: Iterable[CanalSesion]) -> str:
    """Texto del metadato ``# Rangos_ADC_V`` (valor de fondo de escala bipolar)."""
    return "; ".join(
        f"{canal.nombre}={sanitizar_rango_adc(canal.modo_terminal, canal.rango_voltaje):g}"
        for canal in canales
    )


class EscritorCsvSesion:
    """Escribe bloques en un hilo aparte y nunca descarta datos en silencio.

    Un fallo de disco se conserva y se relanza en la siguiente llamada a
    :meth:`encolar` o en :meth:`finalizar`.
    """

    def __init__(
        self,
        ruta: str | Path,
        canales: Sequence[CanalSesion],
        principal: str,
        *,
        fs: float,
        sensibilidad_ton_v: float,
        metadatos: Iterable[tuple[str, object]] = (),
    ) -> None:
        self.ruta = Path(ruta)
        self._nombres = [c.nombre for c in ordenar_canales(canales, principal)]
        self._fs = float(fs)
        self._sensibilidad = float(sensibilidad_ton_v)
        self.muestras_escritas = 0
        self._error: BaseException | None = None
        self._cola: queue.Queue[tuple[int, list[np.ndarray]] | None] = queue.Queue(
            maxsize=BLOQUES_EN_COLA
        )

        # "x": un nombre repetido es un error, nunca una sobrescritura.
        self._archivo = open(self.ruta, "x", newline="", encoding="utf-8")
        try:
            self._escritor = csv.writer(self._archivo)
            self._escritor.writerow([TITULO_CSV])
            for clave, valor in metadatos:
                self._escritor.writerow([f"# {clave}", valor])
            self._escritor.writerow(["# Rangos_ADC_V", describir_rangos(canales)])
            self._escritor.writerow([])
            self._escritor.writerow(cabecera_csv(canales, principal))
            self._archivo.flush()
        except BaseException:
            self._archivo.close()
            self.ruta.unlink(missing_ok=True)
            raise
        self._hilo = threading.Thread(
            target=self._escribir, name="escritor-csv-sesion", daemon=True
        )
        self._hilo.start()

    def encolar(self, indice_inicial: int, bloque: Mapping[str, np.ndarray]) -> None:
        """Entrega un bloque ``{canal: muestras}``; espera si la cola está llena."""
        columnas = [np.array(bloque[nombre], dtype=np.float64) for nombre in self._nombres]
        self._poner((int(indice_inicial), columnas))

    def finalizar(self, muestras_esperadas: int | None = None) -> None:
        """Vacía la cola, cierra el archivo y comprueba el total escrito."""
        if self._hilo.is_alive():
            self._poner(None)
        self._hilo.join()
        self._relanzar_error()
        if muestras_esperadas is not None and self.muestras_escritas != muestras_esperadas:
            raise RuntimeError(
                f"Se guardaron {self.muestras_escritas} de {muestras_esperadas} muestras."
            )

    def _poner(self, elemento: tuple[int, list[np.ndarray]] | None) -> None:
        while True:
            self._relanzar_error()
            try:
                self._cola.put(elemento, timeout=0.1)
                return
            except queue.Full:
                continue

    def _relanzar_error(self) -> None:
        if self._error is not None:
            raise RuntimeError(
                f"Falló la escritura del CSV: {self._error}"
            ) from self._error

    def _escribir(self) -> None:
        try:
            with self._archivo:
                while (elemento := self._cola.get()) is not None:
                    inicio, columnas = elemento
                    indices = np.arange(inicio, inicio + columnas[0].size)
                    carga = np.round(columnas[0] * self._sensibilidad, 4)
                    self._escritor.writerows(
                        zip(
                            indices.tolist(),
                            np.round(indices / self._fs, 6).tolist(),
                            columnas[0].tolist(),
                            carga.tolist(),
                            *(columna.tolist() for columna in columnas[1:]),
                            strict=True,
                        )
                    )
                    self._archivo.flush()
                    self.muestras_escritas += indices.size
        except BaseException as error:  # se relanza en el hilo que adquiere
            self._error = error
