"""Acceso a la tarjeta e hilos de adquisición, carga de CSV e historial."""

from __future__ import annotations

import threading
from collections.abc import Sequence

import numpy as np
from PySide6.QtCore import QThread, Signal

from software.daq_core.csv_stream import (
    CargaCancelada,
    escanear_historial_csv,
    leer_csv_experimento,
)
from software.daq_core.session_io import (
    EscritorCsvSesion,
    sanitizar_rango_adc,
    validar_tasa_agregada,
)
from software.gui.models import ModeloCanalNI

try:
    import nidaqmx
    from nidaqmx.constants import AcquisitionType, TerminalConfiguration
    from nidaqmx.system import System

    HAY_NIDAQMX = True
except ImportError:
    HAY_NIDAQMX = False


def listar_dispositivos() -> list[tuple[str, str]]:
    """Pares ``(nombre, modelo)`` de las tarjetas NI visibles."""
    if not HAY_NIDAQMX:
        return []
    return [(d.name, d.product_type) for d in System.local().devices]


def configurar_canales_ai(
    tarea, dispositivo: str, canales: Sequence[ModeloCanalNI]
) -> None:
    """Añade cada canal con su propio terminal y rango ya saneado."""
    for canal in canales:
        rango = sanitizar_rango_adc(canal.modo_terminal, canal.rango_voltaje)
        tarea.ai_channels.add_ai_voltage_chan(
            f"{dispositivo}/{canal.nombre}",
            terminal_config=(
                TerminalConfiguration.DIFF
                if canal.modo_terminal == "DIFF"
                else TerminalConfiguration.RSE
            ),
            min_val=-rango,
            max_val=rango,
        )


def _a_bloque(datos, canales: Sequence[ModeloCanalNI]) -> dict[str, np.ndarray]:
    matriz = np.asarray(datos, dtype=np.float64).reshape(len(canales), -1)
    return {canal.nombre: matriz[i] for i, canal in enumerate(canales)}


def leer_bloque_finito(
    dispositivo: str, canales: Sequence[ModeloCanalNI], fs: float, muestras: int
) -> dict[str, np.ndarray]:
    """Lectura corta para el monitoreo libre, sin grabar."""
    validar_tasa_agregada(fs, len(canales))
    with nidaqmx.Task() as tarea:
        configurar_canales_ai(tarea, dispositivo, canales)
        tarea.timing.cfg_samp_clk_timing(
            rate=fs, sample_mode=AcquisitionType.FINITE, samps_per_chan=muestras
        )
        datos = tarea.read(
            number_of_samples_per_channel=muestras, timeout=muestras / fs + 2.0
        )
    return _a_bloque(datos, canales)


def simular_bloque(
    canales: Sequence[ModeloCanalNI],
    tiempo: np.ndarray,
    carga: float,
    generador: np.random.Generator,
) -> dict[str, np.ndarray]:
    """Señales sintéticas: excitación de 8 V, puente amplificado y potenciómetros.

    El rizado de la señal amplificada va en contrafase con el de la excitación,
    que es el caso que corrige la compensación de 180°.
    """
    rizado = np.sin(2.0 * np.pi * 35.0 * tiempo)
    bloque = {}
    for canal in canales:
        if canal.indice == 0:
            nivel, alterna, ruido = 7.97, 0.025 * rizado, 0.002
        elif canal.indice == 1:
            nivel, alterna, ruido = 1.8 + carga / 100.0 * 2.9, -0.006 * rizado, 0.002
        else:
            nivel, ruido = 0.5 + 0.3 * (canal.indice - 1), 0.002
            alterna = 0.015 * np.sin(2.0 * np.pi * 0.8 * tiempo)
        valores = nivel + alterna + generador.uniform(-ruido, ruido, tiempo.size)
        rango = sanitizar_rango_adc(canal.modo_terminal, canal.rango_voltaje)
        # Solo la simulación se recorta; las muestras de la tarjeta nunca.
        bloque[canal.nombre] = np.clip(valores, -rango, rango)
    return bloque


class HiloAdquisicionContinua(QThread):
    """Adquiere con una única tarea continua y entrega cada bloque al escritor CSV."""

    bloque_listo = Signal(dict, float)
    progreso = Signal(int)
    error_adquisicion = Signal(str)

    def __init__(
        self,
        *,
        dispositivo: str,
        canales: Sequence[ModeloCanalNI],
        fs: int,
        muestras_por_bloque: int,
        simulacion: bool,
        escritor: EscritorCsvSesion,
        carga_simulada: float = 0.0,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.dispositivo = dispositivo
        self.canales = list(canales)
        self.fs = int(fs)
        self.muestras_por_bloque = max(1, int(muestras_por_bloque))
        self.simulacion = simulacion
        self.escritor = escritor
        self.carga_simulada = float(carga_simulada)
        self.total_muestras = 0
        self._detener = threading.Event()
        self._pendientes: list[dict[str, np.ndarray]] = []
        self._muestras_pendientes = 0

    def solicitar_detencion(self) -> None:
        self._detener.set()

    def run(self) -> None:
        # Trozos de hasta 0.1 s: detención rápida y flujo USB estable.
        n = max(1, min(self.muestras_por_bloque, max(50, round(0.1 * self.fs))))
        try:
            if self.simulacion:
                self._ejecutar_simulacion(n)
            else:
                self._ejecutar_hardware(n)
        except Exception as error:
            self.error_adquisicion.emit(str(error))

    def _ejecutar_simulacion(self, n: int) -> None:
        generador = np.random.default_rng()
        while not self._detener.wait(n / self.fs):
            tiempo = (self.total_muestras + np.arange(n)) / self.fs
            self._procesar(
                simular_bloque(self.canales, tiempo, self.carga_simulada, generador), n
            )

    def _ejecutar_hardware(self, n: int) -> None:
        with nidaqmx.Task() as tarea:
            configurar_canales_ai(tarea, self.dispositivo, self.canales)
            tarea.timing.cfg_samp_clk_timing(
                rate=self.fs,
                sample_mode=AcquisitionType.CONTINUOUS,
                samps_per_chan=max(n * 20, self.fs * 15),
            )
            tarea.start()
            while not self._detener.is_set():
                datos = tarea.read(
                    number_of_samples_per_channel=n,
                    timeout=max(n / self.fs + 5.0, 10.0),
                )
                self._procesar(_a_bloque(datos, self.canales), n)

    def _procesar(self, bloque: dict[str, np.ndarray], n: int) -> None:
        self.escritor.encolar(self.total_muestras, bloque)
        self.total_muestras += n
        self.progreso.emit(self.total_muestras)

        self._pendientes.append(bloque)
        self._muestras_pendientes += n
        if self._muestras_pendientes >= self.muestras_por_bloque:
            completo = {
                canal.nombre: np.concatenate([b[canal.nombre] for b in self._pendientes])
                for canal in self.canales
            }
            self._pendientes.clear()
            self._muestras_pendientes = 0
            self.bloque_listo.emit(completo, self.total_muestras / self.fs)


class CargadorCSVWorker(QThread):
    """Carga un CSV en segundo plano con cancelación cooperativa."""

    cargado = Signal(object)
    error = Signal(str)
    cancelado = Signal()
    progreso = Signal(int)

    def __init__(self, ruta: str, parent=None) -> None:
        super().__init__(parent)
        self.ruta = ruta

    def run(self) -> None:
        try:
            datos = leer_csv_experimento(
                self.ruta,
                cancelado=self.isInterruptionRequested,
                progreso=lambda fraccion: self.progreso.emit(int(100 * fraccion)),
            )
        except CargaCancelada:
            self.cancelado.emit()
        except Exception as error:
            self.error.emit(str(error))
        else:
            self.cargado.emit(datos)


class HistorialCsvWorker(QThread):
    cargado = Signal(object)

    def __init__(self, carpeta_base: str, parent=None) -> None:
        super().__init__(parent)
        self.carpeta_base = carpeta_base

    def run(self) -> None:
        self.cargado.emit(escanear_historial_csv(self.carpeta_base))
