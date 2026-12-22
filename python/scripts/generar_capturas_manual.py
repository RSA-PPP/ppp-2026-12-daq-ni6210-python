"""Genera las capturas del manual en ``docs/manual/figuras`` sin mostrar la ventana.

Usa la simulación y, si está disponible, el CSV real del ensayo test3. No necesita la
tarjeta ni crea sesiones dentro del repositorio.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

RAIZ_PROYECTO = Path(__file__).resolve().parents[2]
if str(RAIZ_PROYECTO) not in sys.path:
    sys.path.insert(0, str(RAIZ_PROYECTO))

from PySide6.QtCore import QEventLoop, Qt, QTimer  # noqa: E402
from PySide6.QtWidgets import QScrollArea  # noqa: E402

from software.gui import workers  # noqa: E402
from software.gui.app import crear_aplicacion  # noqa: E402
from software.gui.main_window import VentanaPrincipal  # noqa: E402

DESTINO = RAIZ_PROYECTO / "docs" / "manual" / "figuras"
PATRON_TEST3 = "data/evidence/fase6/experimento_test3_*.csv"


def esperar(ms: int) -> None:
    bucle = QEventLoop()
    QTimer.singleShot(ms, bucle.quit)
    bucle.exec()


def main() -> int:
    aplicacion = crear_aplicacion()
    workers.listar_dispositivos = list  # fuerza la simulación aunque haya tarjeta
    DESTINO.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as temporal:
        ventana = VentanaPrincipal(Path(temporal) / "sesiones")
        ventana.setAttribute(Qt.WA_DontShowOnScreen)
        ventana.resize(1440, 860)
        ventana.show()
        ventana.reanudar_monitoreo()

        def capturar(nombre: str, pestania: int, espera: int = 700) -> None:
            ventana.pestanias.setCurrentIndex(pestania)
            esperar(espera)
            ventana.grab().save(str(DESTINO / f"{nombre}.png"))
            print(nombre)

        def desplazar(pestania: int, fraccion: float) -> None:
            pagina = ventana.pestanias.widget(pestania)
            areas = [pagina] if isinstance(pagina, QScrollArea) else pagina.findChildren(QScrollArea)
            barra = areas[0].verticalScrollBar()
            barra.setValue(int(barra.maximum() * fraccion))

        capturar("p0_inicio_sin_sesion", 0, 1200)
        ventana.iniciar_secuencia()
        esperar(3000)
        desplazar(0, 1.0)
        capturar("p1_ajuste_ratio", 0)
        desplazar(0, 0.0)
        capturar("p3_ratiometrico_vivo", 2)
        ventana.detener_secuencia()

        for carga in (0.0, 10.0, 20.0, 30.0, 40.0):
            ventana.combo_canal_monitoreado.setCurrentIndex(
                ventana.combo_canal_monitoreado.findData("ai1")
            )
            ventana.spin_presion_patron.setValue(carga)
            ventana.ejecutar_bloque_adquisicion()
            ventana.capturar_punto_calibracion()
        ventana.calcular_regresion_lineal()
        capturar("p4_calibracion_patron", 3)
        capturar("p5_historial", 4)

        ventana.tabla_canales.cellWidget(3, 0).setChecked(True)  # borrador pendiente
        capturar("p6_configuracion", 5)
        ventana.line_carpeta_secuencias.setText("(carpeta del proyecto)/secuencias_calibracion")
        desplazar(5, 1.0)
        capturar("p6_configuracion_parametros", 5)
        ventana.revertir_configuracion_canales()

        rutas = sorted(RAIZ_PROYECTO.glob(PATRON_TEST3))
        if rutas:
            ventana.cargar_csv_experimento(str(rutas[0]))
            ventana.etiqueta_estado_global.setText(f"Analizando: {rutas[0].name}")
            capturar("p2_osciloscopio_csv", 1)
            capturar("p3_ratiometrico_csv", 2)
            ventana.cerrar_experimento()
        else:
            print("Aviso: falta el CSV de test3; no se renuevan las vistas de análisis.")
        ventana.close()
    aplicacion.processEvents()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
