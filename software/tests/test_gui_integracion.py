"""Pruebas de integración de la GUI, sin ventana visible ni datos reales."""

from __future__ import annotations

import os
import py_compile
import shutil
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

RAIZ = Path(__file__).resolve().parents[2]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import numpy as np
import pyqtgraph as pg
import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QMessageBox

from software.daq_core.csv_stream import escanear_historial_csv, leer_csv_experimento
from software.daq_core.ratiometria import compensar_fase_180_ac
from software.daq_core.session_io import (
    EscritorCsvSesion,
    sanitizar_rango_adc,
    validar_tasa_agregada,
)
from software.gui import captura, workers
from software.gui.app import crear_aplicacion
from software.gui.main_window import VentanaPrincipal
from software.gui.models import (
    RUTA_CONFIGURACION,
    ModeloCanalNI,
    cargar_canales_yaml,
    sincronizar_rangos_yaml,
)
from software.gui.sesion import TEXTO_SIN_SESION

FUENTES = [
    *sorted((RAIZ / "software" / "gui").rglob("*.py")),
    *(RAIZ / "software" / "daq_core" / n for n in ("csv_stream.py", "session_io.py", "ratiometria.py")),
    RAIZ / "python" / "scripts" / "lanzar_gui.py",
]
CABECERA = (
    "Indice_Muestra,Tiempo_Hardware_s,Voltaje_ai1_DIFF_V,Carga_Instantanea_Ton,"
    "ai0_DIFF_V,ai15_RSE_V"
)


@pytest.fixture(scope="session")
def app():
    aplicacion = crear_aplicacion()
    aplicacion.setFont(QFont("Segoe UI", 9))  # la de Windows; offscreen elige otra
    return aplicacion


class Dialogos:
    """Sustituye los QMessageBox: anota lo mostrado y responde lo programado."""

    def __init__(self):
        self.vistos: list[tuple[str, str]] = []
        self.respuestas: list = []

    def _aviso(self, _padre, titulo, texto, *_):
        self.vistos.append((titulo, texto))
        return QMessageBox.Ok

    def _pregunta(self, _padre, titulo, texto, *_):
        self.vistos.append((titulo, texto))
        return self.respuestas.pop(0)

    @property
    def titulos(self):
        return [titulo for titulo, _ in self.vistos]


@pytest.fixture
def dialogos(monkeypatch):
    registro = Dialogos()
    for nombre in ("warning", "critical", "information"):
        monkeypatch.setattr(QMessageBox, nombre, registro._aviso)
    monkeypatch.setattr(QMessageBox, "question", registro._pregunta)
    return registro


@pytest.fixture
def ventana(app, dialogos, monkeypatch, tmp_path):
    monkeypatch.setattr(workers, "listar_dispositivos", list)
    yaml = tmp_path / "sensors_config.yaml"
    shutil.copy(RUTA_CONFIGURACION, yaml)
    v = VentanaPrincipal(tmp_path / "sesiones", yaml)
    v.show()
    app.processEvents()
    yield v
    v.close()
    assert v.hilo_adquisicion is None
    v.deleteLater()


def esperar(condicion, limite_s=5.0):
    """Gira el bucle de eventos real; ``QTest.qWait`` retiene el GIL y frena los hilos."""
    fin = time.monotonic() + limite_s
    while not condicion():
        assert time.monotonic() < fin, "la condición no se cumplió a tiempo"
        bucle = QEventLoop()
        QTimer.singleShot(20, bucle.quit)
        bucle.exec()


def grabar(v, muestras=100):
    assert v.iniciar_secuencia()
    esperar(lambda: v.muestras_graficadas >= muestras)
    assert v.detener_secuencia()


def escribir_csv(ruta, filas, cabecera=CABECERA, metadatos="# Frecuencia_Muestreo_Fs_Hz,1000\n"):
    ruta.write_text(f"{metadatos}\n{cabecera}\n" + "".join(f"{f}\n" for f in filas), encoding="utf-8")
    return ruta


def filas_validas(n):
    return [f"{i},{i / 1000},1.8,37.1,7.97,{2 + i / 1000}" for i in range(n)]


# ------------------------------------------------------------- (a) fuentes


@pytest.mark.parametrize("ruta", FUENTES, ids=lambda r: r.name)
def test_fuentes_compilan_y_estan_limpias(ruta, tmp_path):
    py_compile.compile(str(ruta), cfile=str(tmp_path / "x.pyc"), doraise=True)
    texto = ruta.read_text(encoding="utf-8")
    assert "modo_analisis_csv" not in texto
    assert 'info["empty_text"] =' not in texto
    assert not [m for m in ("Ã", "Â", "â€", "\ufffd") if m in texto]


def test_sin_opengl(ventana):
    assert pg.getConfigOption("useOpenGL") is False


def test_la_ventana_cabe_en_1280x720(ventana):
    minimo = ventana.minimumSizeHint()
    assert minimo.width() <= 1280 and minimo.height() <= 720
    assert ventana.pestanias.count() == 6


# ------------------------------------------------------------- (b) sesiones


def test_abrir_y_monitorear_no_crea_carpetas(ventana, tmp_path):
    ventana.ejecutar_bloque_adquisicion()
    assert ventana.ultimo_voltaje_monitoreado is not None
    assert not (tmp_path / "sesiones").exists()
    assert ventana.label_sesion_activa.text() == TEXTO_SIN_SESION
    assert not ventana.boton_cerrar_sesion.isEnabled()


def test_sesion_se_crea_al_grabar_se_reutiliza_y_se_cierra(ventana, tmp_path):
    base = tmp_path / "sesiones"
    grabar(ventana)
    primera = Path(ventana.carpeta_sesion_actual)
    grabar(ventana)
    assert list(base.iterdir()) == [primera]
    csvs = sorted(primera.glob("experimento_*.csv"))
    assert len(csvs) == 2 and ventana.id_secuencia_actual == 2
    manifiesto = (primera / "manifiesto_sesion.txt").read_text(encoding="utf-8")
    assert manifiesto.count("• Ensayo #") == 2

    assert ventana.boton_cerrar_sesion.isEnabled()
    ventana.boton_cerrar_sesion.click()
    assert ventana.label_sesion_activa.text() == TEXTO_SIN_SESION
    assert not ventana.sesion_materializada and all(c.exists() for c in csvs)
    ventana.registrar_secuencia_en_manifiesto(9, 1, 1.0, "x.csv", 0.0)
    assert "x.csv" not in (primera / "manifiesto_sesion.txt").read_text(encoding="utf-8")

    ventana.iniciar_nueva_sesion("Lote B")
    assert list(base.iterdir()) == [primera]  # pendiente: aún sin carpeta
    grabar(ventana)
    assert len(list(base.iterdir())) == 2 and "LoteB" in ventana.id_sesion_actual


def test_no_se_puede_cerrar_la_sesion_grabando(ventana):
    assert ventana.iniciar_secuencia()
    assert not ventana.boton_cerrar_sesion.isEnabled()
    ventana.cerrar_sesion()
    assert ventana.sesion_materializada
    assert ventana.detener_secuencia()


def test_fallo_al_abrir_csv_no_deja_rastro(ventana, dialogos, monkeypatch, tmp_path):
    def falla(*_a, **_k):
        raise PermissionError("disco protegido")

    monkeypatch.setattr(captura, "EscritorCsvSesion", falla)
    assert not ventana.iniciar_secuencia()
    assert dialogos.titulos == ["Error al crear CSV"]
    assert not (tmp_path / "sesiones").exists()
    assert ventana.id_secuencia_actual == 0
    assert not ventana.secuencia_activa and not ventana.sesion_materializada


def test_fallo_al_abrir_csv_conserva_sesion_previa(ventana, monkeypatch):
    grabar(ventana)
    carpeta = Path(ventana.carpeta_sesion_actual)
    monkeypatch.setattr(
        captura, "EscritorCsvSesion", lambda *_a, **_k: (_ for _ in ()).throw(OSError("lleno"))
    )
    assert not ventana.iniciar_secuencia()
    assert ventana.sesion_materializada and (carpeta / "manifiesto_sesion.txt").exists()
    assert ventana.id_secuencia_actual == 1


def test_calibracion_patron_materializa_la_sesion(ventana):
    for carga, voltaje in ((0.0, 0.5), (50.0, 2.5)):
        ventana.spin_presion_patron.setValue(carga)
        ventana.ultimo_voltaje_monitoreado = voltaje
        ventana.capturar_punto_calibracion()
    ventana.calcular_regresion_lineal()
    assert "25.0000 Ton/V" in ventana.label_resultado_ecuacion.text()
    assert not ventana.sesion_materializada
    ventana.guardar_calibracion_patron_sesion()
    assert ventana.sesion_materializada
    assert len(list(Path(ventana.carpeta_sesion_actual).glob("calibracion_patron_*.csv"))) == 1


# ------------------------------------------------------------- captura y cierre


def test_csv_grabado_es_compatible_y_completo(ventana):
    grabar(ventana, 300)
    ruta = next(Path(ventana.carpeta_sesion_actual).glob("experimento_*.csv"))
    datos = leer_csv_experimento(ruta)
    assert set(datos["channels"]) == {"ai0", "ai1", "ai2"} and datos["fs"] == 1000
    assert datos["metadata"]["rangos_adc_v"] == "ai0=10; ai1=10; ai2=10"
    assert datos["time"].size == ventana.muestras_graficadas  # ningún bloque perdido
    registro = escanear_historial_csv(ventana.carpeta_base_secuencias)[0]
    assert registro["compatible"] and registro["samples"] == datos["time"].size


def test_hilo_que_no_termina_difiere_el_cierre(ventana, dialogos, monkeypatch):
    bloqueo = threading.Event()
    ejecutar = workers.HiloAdquisicionContinua._ejecutar_simulacion

    def lento(hilo, n):
        ejecutar(hilo, n)
        bloqueo.wait(10)  # imita una lectura USB que no regresa

    monkeypatch.setattr(workers.HiloAdquisicionContinua, "_ejecutar_simulacion", lento)
    monkeypatch.setattr(captura, "ESPERA_DETENCION_MS", 100)
    assert ventana.iniciar_secuencia()
    esperar(lambda: ventana.muestras_graficadas > 0)
    assert not ventana.detener_secuencia()
    assert dialogos.titulos == ["Detención en curso"]
    assert ventana.hilo_adquisicion.isRunning() and ventana.escritor_csv is not None
    ventana.close()
    assert ventana.isVisible()  # el cierre espera al hilo
    bloqueo.set()
    esperar(lambda: not ventana.isVisible())
    assert ventana.escritor_csv is None and not ventana.secuencia_activa


def test_error_de_adquisicion_conserva_el_csv(ventana, dialogos, monkeypatch):
    def falla(hilo, n):
        hilo._procesar(workers.simular_bloque(hilo.canales, np.arange(n) / hilo.fs, 0.0, np.random.default_rng()), n)
        raise RuntimeError("USB desconectado")

    monkeypatch.setattr(workers.HiloAdquisicionContinua, "_ejecutar_simulacion", falla)
    assert ventana.iniciar_secuencia()
    esperar(lambda: not ventana.secuencia_activa)
    assert dialogos.titulos == ["Error de Adquisición DAQ"]
    ruta = next(Path(ventana.carpeta_sesion_actual).glob("experimento_*.csv"))
    assert leer_csv_experimento(ruta)["time"].size == 100


# ------------------------------------------------------------- (c) pestaña 6


def fila_de(v, nombre):
    return next(i for i, c in enumerate(v.canales) if c.nombre == nombre)


def test_borrador_revertir_y_confirmacion(ventana, dialogos):
    fila = fila_de(ventana, "ai10")
    casilla = ventana.tabla_canales.cellWidget(fila, 0)
    assert ventana.label_estado_borrador.text() == "Sin cambios"
    assert not ventana.boton_guardar_canales.isEnabled()

    casilla.setChecked(True)
    assert ventana.label_estado_borrador.text() == "● Cambios sin guardar"
    assert ventana.boton_guardar_canales.isEnabled()
    assert not ventana.iniciar_secuencia()  # no se graba con un borrador pendiente
    assert dialogos.titulos == ["Cambios sin guardar"]

    ventana.boton_revertir_canales.click()
    assert ventana.label_estado_borrador.text() == "Sin cambios"

    ventana.tabla_canales.cellWidget(fila, 0).setChecked(True)
    dialogos.respuestas = [QMessageBox.No]
    ventana.boton_guardar_canales.click()
    assert not ventana.canales[fila].habilitado and ventana.hay_cambios_sin_guardar()

    dialogos.respuestas = [QMessageBox.Yes]
    ventana.boton_guardar_canales.click()
    assert ventana.canales[fila].habilitado and not ventana.hay_cambios_sin_guardar()
    assert "ai10" in ventana.tarjetas_canales_p1
    assert "ai10" in ventana.graph_states["raw"]["ids"]
    assert ventana.combo_ratio_num.findData("ai10") >= 0


def test_etiqueta_vacia_se_normaliza(ventana, dialogos):
    fila = fila_de(ventana, "ai2")
    ventana.tabla_canales.item(fila, 2).setText("   ")
    dialogos.respuestas = [QMessageBox.Yes]
    ventana.guardar_configuracion_canales()
    assert ventana.tabla_canales.item(fila, 2).text() == "ai2"
    assert ventana.canales[fila].etiqueta == "ai2"


def test_yaml_solo_cambia_si_se_acepta(ventana, dialogos):
    original = ventana.ruta_configuracion.read_bytes()
    combo = ventana.tabla_canales.cellWidget(fila_de(ventana, "ai0"), 4)
    combo.setCurrentIndex(combo.findData(5.0))
    dialogos.respuestas = [QMessageBox.Yes, QMessageBox.No]
    ventana.guardar_configuracion_canales()
    assert ventana.canales[0].rango_voltaje == 5.0
    assert ventana.ruta_configuracion.read_bytes() == original

    combo = ventana.tabla_canales.cellWidget(0, 4)
    combo.setCurrentIndex(combo.findData(1.0))
    dialogos.respuestas = [QMessageBox.Yes, QMessageBox.Yes]
    ventana.guardar_configuracion_canales()
    canal = cargar_canales_yaml(ventana.ruta_configuracion)["ai0"]
    assert list(canal.voltage_range) == [-1.0, 1.0]
    assert canal.amplifier_gain == pytest.approx(266.5574, abs=1e-3)


def test_yaml_invalido_no_reemplaza_el_original(tmp_path):
    ruta = tmp_path / "c.yaml"
    shutil.copy(RUTA_CONFIGURACION, ruta)
    original = ruta.read_bytes()
    with pytest.raises(ValueError):
        sincronizar_rangos_yaml({"ai0": -3.0}, ruta)
    assert ruta.read_bytes() == original and list(tmp_path.iterdir()) == [ruta]


def test_pestania_6_bloqueada_en_captura_y_analisis(ventana, tmp_path):
    def bloqueada():
        return not (
            ventana.tabla_canales.isEnabled()
            or ventana.boton_guardar_canales.isEnabled()
            or ventana.boton_revertir_canales.isEnabled()
        )

    assert ventana.iniciar_secuencia()
    assert bloqueada()
    assert ventana.detener_secuencia()
    assert ventana.tabla_canales.isEnabled()

    ventana.tabla_canales.cellWidget(3, 0).setChecked(True)
    ventana.cargar_csv_experimento(escribir_csv(tmp_path / "e.csv", filas_validas(50)))
    assert ventana.analysis_mode and bloqueada()
    assert not ventana.pestanias.isTabEnabled(5) and not ventana.iniciar_secuencia()
    ventana.cerrar_experimento()
    assert ventana.boton_revertir_canales.isEnabled()


def test_rangos_por_modo_terminal(ventana):
    opciones = {
        canal.modo_terminal: ventana.tabla_canales.cellWidget(i, 4).count()
        for i, canal in enumerate(ventana.canales)
    }
    assert opciones == {"DIFF": 4, "RSE": 2}
    assert sanitizar_rango_adc("DIFF", 0.2) == 0.2
    assert sanitizar_rango_adc("RSE", 0.2) == 10.0
    assert sanitizar_rango_adc("RSE", 5.0) == 5.0


# ------------------------------------------------------------- (d) hardware simulado


class TareaFalsa:
    def __init__(self):
        self.llamadas = []
        self.ai_channels = SimpleNamespace(
            add_ai_voltage_chan=lambda canal, **k: self.llamadas.append((canal, k))
        )


def test_rangos_mixtos_llegan_independientes_a_nidaqmx():
    tarea = TareaFalsa()
    canales = [
        ModeloCanalNI(0, "exc", "DIFF", 10.0),
        ModeloCanalNI(1, "amp", "DIFF", 0.2),
        ModeloCanalNI(2, "pot", "RSE", 5.0),
        ModeloCanalNI(3, "pot", "RSE", 0.2),
    ]
    workers.configurar_canales_ai(tarea, "DevX", canales)
    assert [c for c, _ in tarea.llamadas] == [f"DevX/ai{i}" for i in range(4)]
    assert [(k["min_val"], k["max_val"]) for _, k in tarea.llamadas] == [
        (-10.0, 10.0), (-0.2, 0.2), (-5.0, 5.0), (-10.0, 10.0),
    ]
    assert [k["terminal_config"].name for _, k in tarea.llamadas] == ["DIFF", "DIFF", "RSE", "RSE"]


def test_limite_agregado_de_250_ks(ventana, dialogos, tmp_path):
    validar_tasa_agregada(125_000, 2)
    with pytest.raises(ValueError):
        validar_tasa_agregada(125_001, 2)
    ventana.frecuencia_muestreo_fs = 100_000  # 3 canales activos: 300 kS/s
    assert not ventana.iniciar_secuencia()
    assert dialogos.titulos == ["Límite de la tarjeta"]
    assert not (tmp_path / "sesiones").exists()


# ------------------------------------------------------------- (e) gráficas


def test_ratio_sin_seleccion_muestra_sin_senales(ventana, tmp_path):
    ventana.cargar_csv_experimento(escribir_csv(tmp_path / "e.csv", filas_validas(100)))
    ventana.pestanias.setCurrentIndex(2)
    state = ventana.graph_states["ratio"]
    assert state["status"].text().startswith("100 pts")
    ventana._seleccionar_canales(state, set())
    assert state["status"].text() == "Sin señales"
    ventana.cerrar_experimento()


def test_estado_en_espera_sin_interrogaciones(ventana):
    for indice, tipo in ((1, "raw"), (2, "ratio")):
        ventana.pestanias.setCurrentIndex(indice)
        state = ventana.graph_states[tipo]
        assert state["status"].text() == "En espera — CSV o graba"
        textos = [state["channel_button"].text(), *(c.text() for c in state["checks"].values())]
        textos += [a.text() for a in state["plot_menu_actions"].values()]
        assert not [t for t in textos if "?" in t]


def test_error_de_una_grafica_no_contamina_a_las_demas(ventana, tmp_path, monkeypatch):
    ventana.cargar_csv_experimento(escribir_csv(tmp_path / "e.csv", filas_validas(100)))
    ventana.pestanias.setCurrentIndex(1)
    state = ventana.graph_states["raw"]
    state["view"].setCurrentIndex(state["view"].findData("separate"))
    assert len(state["plots"]) == 3
    original = state["plots"][0]["curves"]

    def falla(*_a, **_k):
        raise RuntimeError("curva dañada")

    monkeypatch.setattr(next(iter(original.values())), "setData", falla)
    ventana._reajustar_grafica(state)
    visibles = [info["empty_text"].isVisible() for info in state["plots"]]
    assert visibles == [True, False, False]
    assert "curva dañada" in state["plots"][0]["empty_text"].toPlainText()
    assert state["status"].text().startswith("100 pts")
    ventana.cerrar_experimento()


def test_todas_las_graficas_se_repintan_al_grabar(ventana):
    ventana.pestanias.setCurrentIndex(1)
    state = ventana.graph_states["raw"]
    state["view"].setCurrentIndex(state["view"].findData("separate"))
    widgets = [info["widget"] for info in state["plots"]]
    assert len(widgets) == 3
    assert ventana.iniciar_secuencia()
    # Con el refresco en vivo activo, ninguna debe quedarse sin repintar.
    esperar(lambda: all(w.updatesEnabled() for w in widgets), 2)
    for _ in range(5):
        state["pending"] = True
        ventana.refrescar_graficas_pendientes("raw")
        assert all(w.updatesEnabled() for w in widgets)
    assert ventana.detener_secuencia()


def test_denominador_cero_se_informa(ventana, tmp_path):
    filas = [f"{i},{i / 1000},0,0,7.97,1.0" for i in range(50)]
    ventana.cargar_csv_experimento(escribir_csv(tmp_path / "e.csv", filas))
    ventana.pestanias.setCurrentIndex(2)
    assert "Denominador 0" in ventana.graph_states["ratio"]["status"].text()
    ventana.cerrar_experimento()


def test_compensacion_180_invierte_solo_la_componente_alterna():
    t = np.arange(4000) / 1000
    onda = 0.1 * np.sin(2 * np.pi * 50 * t)
    salida = compensar_fase_180_ac(5.0 + onda)[1500:2500]
    np.testing.assert_allclose(salida, (5.0 - onda)[1500:2500], atol=1e-6)


# ------------------------------------------------------------- (f) lector CSV


def test_lector_csv_valido_y_metadato_de_rangos(tmp_path):
    ruta = escribir_csv(
        tmp_path / "e.csv",
        filas_validas(10),
        metadatos="# Frecuencia_Muestreo_Fs_Hz,1000\n# Rangos_ADC_V,ai1=0.2; ai0=10; ai15=5\n",
    )
    datos = leer_csv_experimento(ruta)
    assert list(datos["channels"]) == ["ai1", "ai0", "ai15"]
    assert datos["metadata"]["rangos_adc_v"] == "ai1=0.2; ai0=10; ai15=5"
    assert datos["channels"]["ai15"][-1] == pytest.approx(2.009)


def test_lector_rechaza_legado(tmp_path):
    ruta = escribir_csv(tmp_path / "x.csv", ["0.1,1.0"], cabecera="Tiempo_s,Voltaje_Promedio_V")
    with pytest.raises(ValueError, match="obsoleto o incompatible"):
        leer_csv_experimento(ruta)


@pytest.mark.parametrize(
    ("mala", "mensaje"),
    [
        ("5,0.005,1.8", "truncada"),
        ("5,0.005,abc,37,7.97,2", "no numerico"),
        ("5,0.005,nan,37,7.97,2", "NaN/Inf"),
        ("5,0.005,inf,37,7.97,2", "NaN/Inf"),
    ],
)
def test_lector_indica_la_linea_exacta(tmp_path, mala, mensaje):
    filas = filas_validas(30_000)
    filas[25_000] = mala
    ruta = escribir_csv(tmp_path / "e.csv", filas)
    linea = ruta.read_text(encoding="utf-8").splitlines().index(mala) + 1
    with pytest.raises(ValueError, match=mensaje) as error:
        leer_csv_experimento(ruta)
    assert str(error.value).startswith(f"Linea {linea}:")


def test_lector_200k_filas(tmp_path):
    ruta = escribir_csv(tmp_path / "e.csv", filas_validas(200_000))
    inicio = time.perf_counter()
    datos = leer_csv_experimento(ruta)
    assert datos["time"].size == 200_000 and datos["time"].dtype == np.float64
    assert time.perf_counter() - inicio < 10


def test_carga_en_segundo_plano_cancelable(ventana, tmp_path):
    ruta = escribir_csv(tmp_path / "e.csv", filas_validas(200_000))
    ventana.abrir_experimento(str(ruta))
    ventana.abrir_experimento()  # el mismo botón cancela
    esperar(lambda: ventana.csv_load_worker is None)
    assert not ventana.analysis_mode
    assert ventana.etiqueta_estado_global.text() == "Carga del CSV cancelada"
    ventana.abrir_experimento(str(ruta))
    esperar(lambda: ventana.analysis_mode, 10)
    ventana.cerrar_experimento()


def test_aviso_antes_de_abrir_csv_enorme(ventana, dialogos, monkeypatch, tmp_path):
    ruta = escribir_csv(tmp_path / "e.csv", filas_validas(10))
    monkeypatch.setattr("software.gui.tabs.graficas.BYTES_AVISO_CSV", 10)
    dialogos.respuestas = [QMessageBox.No]
    ventana.abrir_experimento(str(ruta))
    assert dialogos.titulos == ["CSV de gran tamaño"] and ventana.csv_load_worker is None
    dialogos.respuestas = [QMessageBox.Yes]
    ventana.abrir_experimento(str(ruta))
    esperar(lambda: ventana.analysis_mode)
    ventana.cerrar_experimento()


def test_historial_distingue_formato_legado(tmp_path):
    escribir_csv(tmp_path / "experimento_a.csv", filas_validas(20))
    escribir_csv(
        tmp_path / "x_calibracion_promedios_0.1s.csv", ["0.1,1.0"], cabecera="Tiempo_s,V"
    )
    compatibles = {r["file"]: r["compatible"] for r in escanear_historial_csv(tmp_path)}
    assert compatibles == {"experimento_a.csv": True, "x_calibracion_promedios_0.1s.csv": False}


def test_escritor_no_sobrescribe(tmp_path):
    canales = [ModeloCanalNI(0, "exc", "DIFF")]
    ruta = tmp_path / "e.csv"
    ruta.write_text("previo", encoding="utf-8")
    with pytest.raises(FileExistsError):
        EscritorCsvSesion(ruta, canales, "ai0", fs=1000, sensibilidad_ton_v=1.0)
    assert ruta.read_text(encoding="utf-8") == "previo"


# ------------------------------------------------------------- (g) tarjeta real


def test_deteccion_de_la_ni_usb_6210():
    """Solo lista dispositivos; se omite si no hay controlador o tarjeta."""
    try:
        dispositivos = workers.listar_dispositivos()
    except Exception as error:
        pytest.skip(f"NI-DAQmx no disponible: {error}")
    if not dispositivos:
        pytest.skip("No hay ninguna tarjeta NI conectada")
    assert "USB-6210" in [modelo for _nombre, modelo in dispositivos]
