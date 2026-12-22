"""Modelo de canales y enlace con la configuración oficial del proyecto."""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from software.daq_core.channel import Channel
from software.daq_core.config_loader import ConfigLoader

RAIZ_PROYECTO = Path(__file__).resolve().parents[2]
RUTA_CONFIGURACION = RAIZ_PROYECTO / "software" / "sensors_config.yaml"
CARPETA_SESIONES = RAIZ_PROYECTO / "secuencias_calibracion"

PINES = {
    0: "Pin 15–16: AI 0 (+) / AI 8 (−)",
    1: "Pin 17–18: AI 1 (+) / AI 9 (−)",
    2: "Pin 19: AI 2 vs AI GND",
    10: "Pin 20: AI 10 vs AI GND",
    3: "Pin 21: AI 3 vs AI GND",
    11: "Pin 22: AI 11 vs AI GND",
    4: "Pin 24: AI 4 vs AI GND",
    12: "Pin 25: AI 12 vs AI GND",
    5: "Pin 26: AI 5 vs AI GND",
    13: "Pin 27: AI 13 vs AI GND",
    6: "Pin 29: AI 6 vs AI GND",
    14: "Pin 30: AI 14 vs AI GND",
    7: "Pin 31: AI 7 vs AI GND",
    15: "Pin 32: AI 15 vs AI GND",
}


@dataclass
class ModeloCanalNI:
    """Configuración eléctrica de una entrada física de la tarjeta."""

    indice: int
    etiqueta: str
    modo_terminal: str  # "DIFF" o "RSE"
    rango_voltaje: float = 10.0
    habilitado: bool = True

    @property
    def nombre(self) -> str:
        return f"ai{self.indice}"

    @property
    def pines(self) -> str:
        return PINES[self.indice]


def canales_por_defecto() -> list[ModeloCanalNI]:
    """ai0/ai1 diferenciales y los doce potenciómetros en RSE."""
    potenciometros = (2, 10, 3, 11, 4, 12, 5, 13, 6, 14, 7, 15)
    return [
        ModeloCanalNI(0, "Señal de excitación", "DIFF"),
        ModeloCanalNI(1, "Señal amplificada", "DIFF"),
        *(
            ModeloCanalNI(indice, f"POT {numero}", "RSE", habilitado=numero == 1)
            for numero, indice in enumerate(potenciometros, 1)
        ),
    ]


def ganancia_ina114(rg_ohmios: float) -> float:
    """Ganancia nominal ``G = 1 + 50 kΩ / Rg``."""
    return 1.0 + 50_000.0 / rg_ohmios if rg_ohmios > 0 else 1.0


def cargar_canales_yaml(ruta: Path = RUTA_CONFIGURACION) -> dict[str, Channel]:
    """Canales oficiales por nombre físico, validados por ``ConfigLoader``."""
    cargador = ConfigLoader(str(ruta))
    cargador.load_and_validate()
    return {canal.physical_name.lower(): canal for canal in cargador.channels}


def sincronizar_rangos_yaml(
    rangos: Mapping[str, float], ruta: Path = RUTA_CONFIGURACION
) -> list[str]:
    """Actualiza ``voltage_range`` en el YAML conservando comentarios y formato.

    Un límite inferior de 0 V (potenciómetros) se mantiene. El resultado se valida
    en un archivo temporal antes de reemplazar el original.
    """
    ruta = Path(ruta)
    with open(ruta, encoding="utf-8", newline="") as archivo:
        texto = archivo.read()
    actualizados = []
    for nombre, rango in rangos.items():
        patron = re.compile(
            rf'(physical_name:\s*"{re.escape(nombre)}"(?:(?!physical_name:).)*?'
            r"voltage_range:\s*)\[\s*([^,\]]+),[^\]]*\]",
            re.DOTALL,
        )

        def reemplazar(hallazgo: re.Match[str], rango: float = float(rango)) -> str:
            inferior = 0.0 if float(hallazgo.group(2)) == 0.0 else -rango
            return f"{hallazgo.group(1)}[{inferior}, {rango}]"

        texto, cambios = patron.subn(reemplazar, texto, count=1)
        if cambios:
            actualizados.append(nombre)
    if not actualizados:
        return []

    descriptor, temporal = tempfile.mkstemp(suffix=".yaml", dir=ruta.parent)
    try:
        with open(descriptor, "w", encoding="utf-8", newline="") as archivo:
            archivo.write(texto)
        cargar_canales_yaml(Path(temporal))
        os.replace(temporal, ruta)
    except BaseException:
        Path(temporal).unlink(missing_ok=True)
        raise
    return actualizados
