"""Analiza los ensayos de la Fase 6 guardados en ``data/evidence/fase6``.

Genera gráficas PNG, ``fase6_resumen.csv`` y ``fase6_metricas.json``. Trabaja con
voltajes: no hay curva patrón de carga ni factor mm/V aprobados, por lo que no se
convierte a toneladas ni a milímetros.

Uso: python python/scripts/analizar_ensayos_fase6.py [--carpeta RUTA]
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

RAIZ_PROYECTO = Path(__file__).resolve().parents[2]
if str(RAIZ_PROYECTO) not in sys.path:
    sys.path.insert(0, str(RAIZ_PROYECTO))

from software.daq_core.csv_stream import leer_csv_experimento  # noqa: E402
from software.daq_core.ratiometria import metricas_ventana, series_ratiometricas  # noqa: E402

CARPETA = RAIZ_PROYECTO / "data" / "evidence" / "fase6"
MUESTRAS_MEDIA = 100  # las curvas muestran medias de 0.1 s
VENTANA_RATIO = 1000  # la misma N que usa la GUI por defecto
FRECUENCIA_RED_HZ = 60.0

AZUL, NARANJA = "#257de0", "#f47230"
TINTA, TINTA_2, REJILLA = "#191919", "#666666", "#e4e4e4"


@dataclass(frozen=True)
class Ensayo:
    clave: str
    patron: str
    titulo: str
    estable_s: tuple[float, float]  # tramo en reposo para comparar el ruido
    desvio_pot_s: tuple[float, float] | None = None
    liberacion_s: float | None = None  # salto brusco que cierra el ensayo de varilla


ENSAYOS = (
    Ensayo("oil_1", "ajuste_exp_oil_1_*.csv", "Prensa, registro 1 (Honeywell Sensotec)", (550, 650)),
    Ensayo("oil_2", "ajuste_exp_oil_2_*.csv", "Prensa, registro 2 (Honeywell Sensotec)", (250, 270)),
    Ensayo("CERO", "experimento_CERO_*.csv", "Ensayo CERO (puesta a cero)", (40, 60)),
    Ensayo("test3", "experimento_test3_*.csv", "Ensayo test3 (varilla sin desvío)", (0, 15), liberacion_s=128.9),
    Ensayo(
        "test5",
        "experimento_test5_*.csv",
        "Ensayo test5 (con desvío puntual del potenciómetro)",
        (190, 210),
        desvio_pot_s=(88.7, 110.8),
        liberacion_s=184.8,
    ),
)


def amplitud_a(senal: np.ndarray, fs: float, frecuencia: float) -> float:
    """Amplitud (pico) de una frecuencia, con ventana de Hann y máximo en ±0.5 Hz."""
    centrada = senal - senal.mean()
    espectro = np.abs(np.fft.rfft(centrada * np.hanning(centrada.size))) * 4 / centrada.size
    frecuencias = np.fft.rfftfreq(centrada.size, 1 / fs)
    return float(espectro[np.abs(frecuencias - frecuencia) <= 0.5].max())


def promediar(senal: np.ndarray) -> np.ndarray:
    completos = senal.size // MUESTRAS_MEDIA * MUESTRAS_MEDIA
    return senal[:completos].reshape(-1, MUESTRAS_MEDIA).mean(axis=1)


def comparar_ratio(senal: np.ndarray, excitacion: np.ndarray, fs: float) -> dict[str, float]:
    """Ruido de ``ai1/ai0`` directo y con la excitación compensada 180°."""
    series = series_ratiometricas(senal, excitacion, VENTANA_RATIO, centrada=True)
    borde = VENTANA_RATIO  # descarta los extremos de la media móvil
    directa = metricas_ventana(series["direct_raw"][borde:-borde])
    compensada = metricas_ventana(series["comp_raw"][borde:-borde])
    return {
        "ratio_promedio_V_V": directa["promedio"],
        "ratio_directo_rms_uV_V": directa["rms_ac"] * 1e6,
        "ratio_compensado_rms_uV_V": compensada["rms_ac"] * 1e6,
        "cambio_rms_por_compensacion_pct": 100 * (compensada["rms_ac"] / directa["rms_ac"] - 1),
        "correlacion_ai0_ai1": float(np.corrcoef(excitacion, senal)[0, 1]),
        "excitacion_60Hz_mV": 1e3 * amplitud_a(excitacion, fs, FRECUENCIA_RED_HZ),
        "senal_60Hz_mV": 1e3 * amplitud_a(senal, fs, FRECUENCIA_RED_HZ),
    }


def analizar(ensayo: Ensayo, carpeta: Path) -> dict | None:
    rutas = sorted(carpeta.glob(ensayo.patron))
    if not rutas:
        print(f"Aviso: no se encontró {ensayo.patron}; se omite {ensayo.clave}.")
        return None
    datos = leer_csv_experimento(rutas[0])
    fs, canales = datos["fs"], datos["channels"]
    medias = {nombre: promediar(serie) for nombre, serie in canales.items()}
    tiempo = (np.arange(medias["ai1"].size) + 0.5) * MUESTRAS_MEDIA / fs
    tramo = slice(*(int(s * fs) for s in ensayo.estable_s))
    metricas = {
        "ensayo": ensayo.clave,
        "descripcion": ensayo.titulo,
        "archivo": rutas[0].name,
        "muestras": int(datos["time"].size),
        "duracion_s": datos["time"].size / fs,
        "fs_hz": fs,
        "tramo_estable_s": list(ensayo.estable_s),
        **comparar_ratio(canales["ai1"][tramo], canales["ai0"][tramo], fs),
        "canales": {
            nombre: {
                "inicio_V": float(serie[:50].mean()),
                "final_V": float(serie[-50:].mean()),
                "minimo_V": float(serie.min()),
                "maximo_V": float(serie.max()),
            }
            for nombre, serie in medias.items()
        },
    }
    if ensayo.liberacion_s is not None:
        en_carga = tiempo < ensayo.liberacion_s
        minimo = int(np.argmin(np.where(en_carga, medias["ai1"], np.inf)))
        metricas["varilla"] = {
            "liberacion_s": ensayo.liberacion_s,
            "excursion_puente_mV": 1e3 * float(medias["ai1"][minimo] - medias["ai1"][:50].mean()),
            "instante_extremo_puente_s": float(tiempo[minimo]),
            "recorrido_potenciometro_V": float(
                medias["ai15"][en_carga][-5:].mean() - medias["ai15"][:50].mean()
            ),
        }
    if ensayo.desvio_pot_s is not None:
        inicio, fin = ensayo.desvio_pot_s
        dentro = (tiempo > inicio + 1) & (tiempo < fin - 2)
        metricas["desvio_potenciometro"] = {
            "inicio_s": inicio,
            "fin_s": fin,
            "meseta_V": float(medias["ai15"][dentro].mean()),
        }
    return {"ensayo": ensayo, "tiempo": tiempo, "medias": medias, "metricas": metricas}


# ---------------------------------------------------------------------- gráficas


def preparar_eje(eje, ylabel: str, titulo: str = "") -> None:
    eje.set_ylabel(ylabel, color=TINTA_2)
    eje.set_title(titulo, loc="left", color=TINTA, fontsize=11)
    eje.grid(color=REJILLA, linewidth=0.8)
    eje.set_axisbelow(True)
    eje.tick_params(colors=TINTA_2, length=0)
    for lado in ("top", "right", "left"):
        eje.spines[lado].set_visible(False)
    eje.spines["bottom"].set_color(REJILLA)
    eje.margins(x=0.01)


def anotar(eje, texto: str, x: float, y_fraccion: float, alineacion: str = "left") -> None:
    eje.text(
        x, y_fraccion, texto, transform=eje.get_xaxis_transform(), color=TINTA_2,
        fontsize=9, va="center", ha=alineacion,
    )


def guardar(figura, titulo: str, nota: str, ruta: Path) -> None:
    figura.suptitle(titulo, x=0.01, ha="left", color=TINTA, fontsize=13, fontweight="bold")
    figura.supxlabel(nota, x=0.01, ha="left", color=TINTA_2, fontsize=8.5)
    figura.savefig(ruta, dpi=150, facecolor="white")
    plt.close(figura)


def graficar_prensa(resultados: dict, carpeta: Path) -> None:
    presentes = [resultados[c] for c in ("oil_1", "oil_2") if c in resultados]
    if not presentes:
        return
    figura, ejes = plt.subplots(
        len(presentes), 1, figsize=(10, 3.4 * len(presentes)), layout="constrained", squeeze=False
    )
    for eje, dato in zip(ejes[:, 0], presentes):
        eje.plot(dato["tiempo"], dato["medias"]["ai1"], color=AZUL, linewidth=1.4)
        preparar_eje(eje, "Señal amplificada ai1 (V)", dato["ensayo"].titulo)
        if dato["ensayo"].clave == "oil_1":
            apagada = dato["medias"]["ai0"] < 4.0
            encendido = int(np.argmin(apagada))
            corte = encendido + int(np.argmax(apagada[encendido:]))
            for instante, texto in (
                (dato["tiempo"][encendido], "se enciende la excitación"),
                (dato["tiempo"][corte], "corte breve de la excitación"),
            ):
                eje.axvline(instante, color=TINTA_2, linewidth=0.8, linestyle=":")
                anotar(eje, texto, instante + 6, 0.93)
    ejes[-1, 0].set_xlabel("Tiempo (s)", color=TINTA_2)
    guardar(
        figura,
        "Ensayos en prensa con el transductor Honeywell Sensotec",
        "Medias de 0.1 s. Voltaje sin convertir: no se registró una lectura patrón simultánea.",
        carpeta / "fase6_prensa_honeywell.png",
    )


def graficar_canales(dato: dict, nombre: str, titulo: str, nota: str, carpeta: Path) -> None:
    """Un panel por canal: puente arriba, potenciómetro abajo (y excitación si aporta)."""
    etiquetas = {
        "ai0": "Excitación ai0 (V)",
        "ai1": "Puente amplificado ai1 (V)",
        "ai15": "Potenciómetro ai15 (V)",
    }
    canales = ["ai0", "ai1", "ai15"] if dato["ensayo"].clave == "CERO" else ["ai1", "ai15"]
    figura, ejes = plt.subplots(
        len(canales), 1, figsize=(10, 2.8 * len(canales)), sharex=True, layout="constrained"
    )
    ensayo = dato["ensayo"]
    for eje, canal in zip(ejes, canales):
        eje.plot(dato["tiempo"], dato["medias"][canal], color=AZUL, linewidth=1.4)
        preparar_eje(eje, etiquetas[canal])
        if ensayo.liberacion_s is not None:
            eje.axvline(ensayo.liberacion_s, color=TINTA_2, linewidth=0.8, linestyle=":")
    if ensayo.liberacion_s is not None:
        anotar(ejes[0], "liberación súbita", ensayo.liberacion_s - 1.5, 0.93, "right")
    if ensayo.desvio_pot_s is not None:
        inicio, fin = ensayo.desvio_pot_s
        ejes[-1].axvspan(inicio, fin, color=NARANJA, alpha=0.18, linewidth=0)
        anotar(
            ejes[-1],
            f"potenciómetro desviado\n{inicio:g}–{fin:g} s (no usar)",
            fin + 2,
            0.76,
        )
    ejes[-1].set_xlabel("Tiempo (s)", color=TINTA_2)
    guardar(figura, titulo, nota, carpeta / nombre)


def graficar_varillas(resultados: dict, carpeta: Path) -> None:
    """Respuesta del puente frente al recorrido del potenciómetro durante la carga."""
    if not {"test3", "test5"} <= resultados.keys():
        return
    figura, eje = plt.subplots(figsize=(10, 5), layout="constrained")
    for clave, color in (("test3", AZUL), ("test5", NARANJA)):
        dato = resultados[clave]
        ensayo, t = dato["ensayo"], dato["tiempo"]
        puente, pot = dato["medias"]["ai1"], dato["medias"]["ai15"]
        x = pot[:50].mean() - pot
        y = 1e3 * (puente - puente[:50].mean())
        valido = t < ensayo.liberacion_s
        if ensayo.desvio_pot_s is not None:
            valido &= (t < ensayo.desvio_pot_s[0]) | (t > ensayo.desvio_pot_s[1])
        x, y = np.where(valido, x, np.nan), np.where(valido, y, np.nan)
        eje.plot(x, y, color=color, linewidth=2, label=ensayo.titulo)
        ultimo = np.flatnonzero(valido)[-1]
        eje.annotate(
            clave, (x[ultimo], y[ultimo]), xytext=(6, 4), textcoords="offset points",
            color=TINTA, fontsize=10,
        )
    preparar_eje(eje, "Cambio del puente ai1 (mV)")
    eje.margins(x=0.05)
    eje.set_xlabel("Cambio del potenciómetro ai15 desde el inicio (V, positivo al avanzar)", color=TINTA_2)
    eje.legend(frameon=False, labelcolor=TINTA_2, loc="lower left")
    guardar(
        figura,
        "Ensayos de varilla: puente frente a potenciómetro durante la carga",
        "Medias de 0.1 s hasta la liberación; el hueco de test5 es el tramo con el potenciómetro "
        "desviado. Sin factor mm/V ni patrón de carga.",
        carpeta / "fase6_varillas_puente_vs_potenciometro.png",
    )


def graficar_compensacion(resultados: dict, carpeta: Path) -> None:
    claves = list(resultados)
    posiciones = np.arange(len(claves))
    figura, eje = plt.subplots(figsize=(10, 4.4), layout="constrained")
    for desplazamiento, campo, color, etiqueta in (
        (-0.17, "ratio_directo_rms_uV_V", AZUL, "División directa"),
        (0.17, "ratio_compensado_rms_uV_V", NARANJA, "Excitación compensada 180°"),
    ):
        valores = [resultados[c]["metricas"][campo] for c in claves]
        barras = eje.bar(posiciones + desplazamiento, valores, 0.31, color=color, label=etiqueta)
        eje.bar_label(barras, fmt="%.1f", padding=3, color=TINTA_2, fontsize=9)
    preparar_eje(eje, "Ruido RMS de ai1/ai0 (µV/V)")
    eje.grid(visible=False, axis="x")
    eje.set_xticks(posiciones, claves)
    eje.margins(y=0.12)
    eje.legend(frameon=False, labelcolor=TINTA_2, loc="upper left")
    guardar(
        figura,
        "La compensación de 180° no cambia el ruido de estos registros",
        "Tramo en reposo de cada ensayo, sin tendencia. La excitación ai0 casi no tiene rizado: "
        "no hay componente en contrafase que cancelar.",
        carpeta / "fase6_estabilidad_ratio.png",
    )


def escribir_resumen(resultados: dict, carpeta: Path) -> None:
    metricas = [dato["metricas"] for dato in resultados.values()]
    documento = {
        "metodo": {
            "curvas": f"medias de {MUESTRAS_MEDIA} muestras",
            "ratio": f"ai1/ai0, media móvil centrada de {VENTANA_RATIO} muestras",
            "rms": "sin media ni tendencia lineal",
        },
        "pendiente": (
            "Captura continua de 8 h con deriva reportada < 0.5 uV/min: observación "
            "experimental sin CSV en el repositorio; no se analiza aquí."
        ),
        "ensayos": metricas,
    }
    (carpeta / "fase6_metricas.json").write_text(
        json.dumps(documento, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    campos = [c for c, v in metricas[0].items() if not isinstance(v, (dict, list))]
    with open(carpeta / "fase6_resumen.csv", "w", newline="", encoding="utf-8") as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow(campos)
        for fila in metricas:
            escritor.writerow(
                [f"{fila[c]:.6g}" if isinstance(fila[c], float) else fila[c] for c in campos]
            )


def main() -> int:
    opciones = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    opciones.add_argument("--carpeta", type=Path, default=CARPETA)
    carpeta = opciones.parse_args().carpeta
    resultados = {}
    for ensayo in ENSAYOS:
        dato = analizar(ensayo, carpeta)
        if dato is not None:
            resultados[ensayo.clave] = dato
    if not resultados:
        print("No hay CSV de la Fase 6 que analizar; las evidencias existentes no se tocan.")
        return 1

    escribir_resumen(resultados, carpeta)
    graficar_prensa(resultados, carpeta)
    nota = "Medias de 0.1 s. Potenciómetro alimentado a 5 V; voltajes sin convertir a mm."
    for clave, nombre, titulo in (
        ("CERO", "fase6_ensayo_cero.png", "Ensayo CERO: encendido y recorrido del potenciómetro"),
        ("test3", "fase6_varilla_test3.png", "Ensayo test3 (varilla sin desvío)"),
        ("test5", "fase6_varilla_test5.png", "Ensayo test5 (con desvío puntual del potenciómetro)"),
    ):
        if clave in resultados:
            graficar_canales(resultados[clave], nombre, titulo, nota, carpeta)
    graficar_varillas(resultados, carpeta)
    graficar_compensacion(resultados, carpeta)
    print(f"{len(resultados)} ensayos analizados; resultados en {carpeta}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
