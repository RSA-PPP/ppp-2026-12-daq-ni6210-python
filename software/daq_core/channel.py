from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from math import isfinite
import time
from typing import ClassVar, Optional, Tuple

import numpy as np

@dataclass
class PotentiometerCalibration:
    """Almacena coeficientes obtenidos con un patrón de desplazamiento documentado."""
    slope_mm_per_v: float
    intercept_mm: float

@dataclass
class Channel:
    """
    Abstracción de un canal de adquisición geotécnico.
    Responsabilidad exclusiva: Representar y validar parámetros de calibración y hardware
    antes de interactuar con la tarjeta NI-DAQmx.
    """
    id: str
    physical_name: str
    sensor_type: str
    terminal_config: str
    voltage_range: Tuple[float, float]
    engineering_unit: str
    
    # Parámetros exclusivos para Puentes de Wheatstone (Galgas)
    gauge_factor: Optional[float] = None
    excitation_voltage_v: Optional[float] = None
    amplifier_gain: Optional[float] = None
    amplifier_gain_nominal: Optional[float] = None
    amplifier_offset_v: Optional[float] = None
    
    # Parámetros exclusivos para sensores potenciométricos
    calibration: Optional[PotentiometerCalibration] = None

    # Estado dinámico de tara; no forma parte de la configuración persistente.
    v_zero: float = field(default=0.0, init=False)
    zero_calibrated: bool = field(default=False, init=False)

    INA114_RAIL_LIMIT_V: ClassVar[float] = 8.0
    SATURATION_LIMIT_V: ClassVar[float] = 6.8

    def validate(self) -> None:
        """
        Ejecuta todas las reglas de validación estructural y metrológica del canal.
        Actúa como barrera de contención por software para proteger el hardware.
        """
        # 1. Validación de nombre físico
        if not self.physical_name.lower().startswith("ai"):
            raise ValueError(f"Nombre físico inválido ({self.physical_name}) en {self.id}. Debe ser 'aiX'.")

        # 2. Validación de rangos (Protección del Hardware)
        if len(self.voltage_range) != 2:
            raise ValueError(f"El rango de voltaje debe tener exactamente dos valores en {self.id}.")
        if self.voltage_range[0] >= self.voltage_range[1]:
            raise ValueError(f"Límite inferior de voltaje debe ser menor al superior en {self.id}.")
        if not all(isfinite(float(value)) for value in self.voltage_range):
            raise ValueError(f"El rango de voltaje contiene valores no finitos en {self.id}.")

        # 3. Validación de configuración de terminal
        valid_terminals = ["RSE", "NRSE", "DIFFERENTIAL"]
        if self.terminal_config.upper() not in valid_terminals:
            raise ValueError(f"Configuración terminal '{self.terminal_config}' no admitida en {self.id}.")

        # 4. Validación de campos obligatorios por tipo de sensor
        if self.sensor_type == "strain_gauge_bridge":
            if None in (self.gauge_factor, self.excitation_voltage_v, self.amplifier_gain):
                raise ValueError(f"Faltan parámetros metrológicos obligatorios para el puente en {self.id}.")
            if (
                self.gauge_factor <= 0
                or self.excitation_voltage_v <= 0
                or self.amplifier_gain <= 0
            ):
                raise ValueError(
                    f"GF, Vex y ganancia deben ser positivos en el puente {self.id}."
                )
            if self.amplifier_gain_nominal is not None and (
                not isfinite(self.amplifier_gain_nominal)
                or self.amplifier_gain_nominal <= 0
            ):
                raise ValueError(
                    f"La ganancia nominal debe ser positiva y finita en {self.id}."
                )
            if self.amplifier_offset_v is not None and not isfinite(
                self.amplifier_offset_v
            ):
                raise ValueError(
                    f"El offset del amplificador debe ser finito en {self.id}."
                )
        elif self.sensor_type == "potentiometer_displacement":
            if not self.calibration:
                raise ValueError(f"Faltan coeficientes de calibración para el potenciómetro en {self.id}.")
        else:
            raise ValueError(f"Tipo de sensor '{self.sensor_type}' desconocido en {self.id}.")

    def calibrate_zero(
        self,
        acquire_window: Callable[[int], Sequence[float] | np.ndarray],
        *,
        sample_count: int = 100,
        max_duration_s: float = 2.0,
    ) -> float:
        """Acquire a resting window and store its mean output as ``V_zero``."""
        self._ensure_strain_bridge()
        if sample_count <= 0:
            raise ValueError("sample_count debe ser mayor que cero.")
        if max_duration_s <= 0:
            raise ValueError("max_duration_s debe ser mayor que cero.")

        start = time.perf_counter()
        raw_window = np.asarray(acquire_window(sample_count), dtype=float)
        elapsed = time.perf_counter() - start
        if elapsed >= max_duration_s:
            raise TimeoutError(
                f"La tara de {self.id} tardó {elapsed:.3f} s; "
                f"el límite es {max_duration_s:.3f} s."
            )
        if raw_window.ndim != 1 or raw_window.size != sample_count:
            raise ValueError(
                f"La ventana de tara debe ser un vector de {sample_count} muestras."
            )
        if not np.all(np.isfinite(raw_window)):
            raise ValueError("La ventana de tara contiene valores no finitos.")

        self.v_zero = float(np.mean(raw_window))
        self.zero_calibrated = True
        return self.v_zero

    def to_engineering_units(self, raw_voltage: float) -> dict[str, float | bool]:
        """Convert one raw voltage to microstrain without altering the raw value."""
        self._ensure_strain_bridge()
        if not self.zero_calibrated:
            raise RuntimeError(
                f"El canal {self.id} requiere calibrate_zero() antes de convertir."
            )
        voltage = float(raw_voltage)
        if not isfinite(voltage):
            raise ValueError("raw_voltage debe ser un valor finito.")

        saturated = abs(voltage) >= self.SATURATION_LIMIT_V
        delta_voltage = voltage - self.v_zero
        microstrain = (
            4.0
            * delta_voltage
            / (
                self.excitation_voltage_v
                * self.amplifier_gain
                * self.gauge_factor
            )
            * 1e6
        )
        return {
            "raw_voltage": voltage,
            "saturated": saturated,
            "microstrain": float(microstrain),
            "v_zero": self.v_zero,
            "delta_voltage": delta_voltage,
        }

    def _ensure_strain_bridge(self) -> None:
        if self.sensor_type != "strain_gauge_bridge":
            raise TypeError(
                "La operación metrológica solo aplica a un puente de galgas."
            )
        self.validate()