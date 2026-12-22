"""Cálculo ratiométrico y compensación de fase de 180° de la componente alterna.

Cuando el rizado de la excitación aparece invertido en la señal amplificada, el
cociente directo lo refuerza. Reflejar la parte alterna de una de las dos señales
alrededor de su media (``2·media − señal``) la pone en fase y el rizado se cancela.
"""

from __future__ import annotations

from collections import deque

import numpy as np

DENOMINADOR_MINIMO_V = 1e-9


def compensar_fase_180_ac(senal: np.ndarray) -> np.ndarray:
    """Invierte la componente alterna y conserva el nivel medio de la ventana."""
    senal = np.asarray(senal, dtype=np.float64)
    return 2.0 * senal.mean() - senal if senal.size else senal.copy()


def dividir(numerador: np.ndarray, denominador: np.ndarray) -> np.ndarray:
    """Cociente muestra a muestra; ``NaN`` donde el denominador es casi cero."""
    return np.divide(
        numerador,
        denominador,
        out=np.full(np.shape(numerador), np.nan),
        where=np.abs(denominador) >= DENOMINADOR_MINIMO_V,
    )


def media_movil(valores: np.ndarray, ventana: int, centrada: bool = False) -> np.ndarray:
    """Media móvil causal o centrada; ignora ``NaN`` y acorta la ventana en bordes."""
    x = np.asarray(valores, dtype=np.float64)
    if x.size == 0:
        return x.copy()
    n = max(1, int(ventana))
    izquierda, derecha = ((n - 1) // 2, n // 2) if centrada else (n - 1, 0)
    finitos = np.isfinite(x)
    sumas = np.concatenate(([0.0], np.cumsum(np.where(finitos, x, 0.0))))
    conteos = np.concatenate(([0], np.cumsum(finitos)))
    i = np.arange(x.size)
    inicio = np.maximum(0, i - izquierda)
    fin = np.minimum(x.size, i + derecha + 1)
    cuenta = conteos[fin] - conteos[inicio]
    return np.divide(
        sumas[fin] - sumas[inicio],
        cuenta,
        out=np.full(x.size, np.nan),
        where=cuenta > 0,
    )


def series_ratiometricas(
    numerador: np.ndarray,
    denominador: np.ndarray,
    ventana: int,
    *,
    desfase_en_numerador: bool = False,
    centrada: bool = False,
) -> dict[str, np.ndarray]:
    """Cocientes directo y compensado, crudos y suavizados."""
    directa = dividir(numerador, denominador)
    if desfase_en_numerador:
        numerador = 2.0 * media_movil(numerador, ventana, centrada) - numerador
    else:
        denominador = 2.0 * media_movil(denominador, ventana, centrada) - denominador
    compensada = dividir(numerador, denominador)
    return {
        "direct_raw": directa,
        "direct_smooth": media_movil(directa, ventana, centrada),
        "comp_raw": compensada,
        "comp_smooth": media_movil(compensada, ventana, centrada),
    }


def pendiente_lineal(x: np.ndarray, y: np.ndarray) -> float:
    """Pendiente por mínimos cuadrados; 0 si no hay dispersión en ``x``."""
    if x.size < 2:
        return 0.0
    centrado = x - x.mean()
    denominador = float(centrado @ centrado)
    return float(centrado @ (y - y.mean())) / denominador if denominador > 0 else 0.0


def metricas_ventana(
    serie: np.ndarray, historial: deque[tuple[float, float]] | None = None
) -> dict[str, float] | None:
    """Promedio, RMS sin tendencia, pico a pico y deriva de las medias previas."""
    if serie.size == 0:
        return None
    promedio = float(serie.mean())
    x = np.arange(serie.size, dtype=np.float64)
    residuo = serie - promedio - pendiente_lineal(x, serie) * (x - x.mean())
    deriva = 0.0
    if historial is not None and len(historial) >= 2:
        tiempos, medias = np.array(historial, dtype=np.float64).T
        deriva = pendiente_lineal(tiempos, medias) * 60.0 * 1e6
    return {
        "promedio": promedio,
        "rms_ac": float(np.sqrt(np.mean(residuo**2))),
        "vpp": float(np.ptp(serie)),
        "deriva_u_min": deriva,
    }


def reducir_envolvente(
    x: np.ndarray, y: np.ndarray, max_puntos: int
) -> tuple[np.ndarray, np.ndarray]:
    """Reduce una serie para graficarla conservando el mínimo y máximo por tramo."""
    validos = np.isfinite(x) & np.isfinite(y)
    x, y = x[validos], y[validos]
    if x.size <= max_puntos or max_puntos < 4:
        return x, y
    paso = -(-x.size // (max_puntos // 2))
    completos = x.size // paso
    tramos = y[: completos * paso].reshape(completos, paso)
    base = np.arange(completos) * paso
    indices = [base + tramos.argmin(axis=1), base + tramos.argmax(axis=1)]
    if completos * paso < x.size:
        resto = y[completos * paso :]
        indices.append(completos * paso + np.array([resto.argmin(), resto.argmax()]))
    elegidos = np.unique(np.concatenate(indices))
    return x[elegidos], y[elegidos]
