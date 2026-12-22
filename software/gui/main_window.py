"""Ventana principal: barra de hardware, sesión y las seis pestañas."""

from __future__ import annotations

from collections import deque
from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from software.gui import workers
from software.gui.captura import CapturaMixin
from software.gui.models import (
    CARPETA_SESIONES,
    RUTA_CONFIGURACION,
    ModeloCanalNI,
    canales_por_defecto,
)
from software.gui.sesion import SesionMixin
from software.gui.tabs.calibracion import CalibracionMixin
from software.gui.tabs.configuracion import ConfiguracionMixin
from software.gui.tabs.graficas import GraficasMixin
from software.gui.tabs.historial import HistorialMixin
from software.gui.tabs.monitoreo import MonitoreoMixin

pg.setConfigOptions(
    background="#16161e", foreground="#c0caf5", antialias=False, useOpenGL=False
)

ESTILO_INDICADOR = (
    "font-weight: bold; color: {}; padding: 4px 10px; background-color: {}; border-radius: 4px;"
)


class VentanaPrincipal(
    MonitoreoMixin,
    GraficasMixin,
    CalibracionMixin,
    HistorialMixin,
    ConfiguracionMixin,
    SesionMixin,
    CapturaMixin,
    QMainWindow,
):
    """Reúne el estado compartido; cada mixin implementa una pestaña o servicio."""

    def __init__(
        self,
        carpeta_base: str | Path = CARPETA_SESIONES,
        ruta_configuracion: str | Path = RUTA_CONFIGURACION,
    ) -> None:
        super().__init__()
        self.setWindowTitle(
            "Calibración de Sensor de Presión (100 Toneladas) — Puente 8V + INA114AP & NI-USB-6210"
        )
        self.resize(1280, 720)
        self.ruta_configuracion = Path(ruta_configuracion)

        # Circuito y escala. La sensibilidad es la nominal de diseño (100 Ton = 4.85 V):
        # llena la columna Carga_Instantanea_Ton, pero no es una calibración.
        self.v_excitacion_puente = 8.0
        self.rg_ohmios = 1000.0
        self.sensibilidad_nominal_ton_v = 100.0 / 4.85

        # Adquisición
        self.tiempo_ventana_osciloscopio = 0.1
        self.frecuencia_muestreo_fs = 1000
        self.nombre_dispositivo = ""
        self.canales: list[ModeloCanalNI] = canales_por_defecto()
        self.canal_principal_nombre = "ai0"
        self.canal_principal_secuencia = "ai0"
        self.hilo_adquisicion: workers.HiloAdquisicionContinua | None = None
        self.escritor_csv = None
        self.secuencia_activa = False
        self.id_secuencia_actual = 0
        self.etiqueta_captura = "CERO"
        self.tiempo_inicio_secuencia = 0.0
        self.muestras_graficadas = 0
        self.error_captura: str | None = None
        self.ultimo_error_monitoreo = ""
        self._cierre_diferido = False
        self._cerrar_al_finalizar = False

        # Lecturas y división en vivo
        self.ultimo_voltaje_monitoreado: float | None = None
        self.ultimas_estadisticas_canales: dict[str, tuple[float, float, float]] = {}
        self.tarjetas_canales_p1: dict[str, dict] = {}
        self._cols_tarjetas_p1 = 0
        self._cols_tarjetas_ratio_p1 = 2
        self.ratio_ventana_muestras = 1000
        self.ratio_canal_num = "ai0"
        self.ratio_canal_den = "ai1"
        self.ratio_canal_desfase_180 = "Denominador"
        self.buffers_crudos_ratio: dict = {}
        self.contexto_ratio: dict = {}
        self.historial_ratio_dir: deque = deque(maxlen=40)
        self.historial_ratio_comp: deque = deque(maxlen=40)

        # Gráficas y modo análisis
        self.graph_states: dict[str, dict] = {}
        self.modo_enfoque_graficas = False
        self.analysis_mode = False
        self.analysis_path: str | None = None
        self.analysis_data: dict = {}
        self.analysis_time = np.empty(0)
        self.analysis_fs: float | None = None
        self.analysis_ratio_applied: dict | None = None
        self.csv_load_worker: workers.CargadorCSVWorker | None = None
        self.historial_worker: workers.HistorialCsvWorker | None = None

        self._inicializar_sesion(carpeta_base)
        self.temporizador_monitoreo = QTimer(self)
        self.temporizador_monitoreo.timeout.connect(self.ejecutar_bloque_adquisicion)

        self.inicializar_interfaz_usuario()
        self.buscar_tarjetas_nidaq()
        self.cargar_historial_guardado()

    # ------------------------------------------------------------------- interfaz

    def inicializar_interfaz_usuario(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        self.panel_hardware = self.crear_panel_hardware()
        layout.addWidget(self.panel_hardware)
        self.panel_sesion = self.crear_panel_sesion()
        layout.addWidget(self.panel_sesion)

        self.pestanias = QTabWidget()
        self.pestania_ajuste_escala = self.crear_pestania_ajuste_fondo_escala()
        self.pestania_osciloscopio = self.crear_pestania_osciloscopio()
        self.pestania_ratiometrico = self.crear_pestania_ratiometrico()
        self.pestania_calibracion_patron = QScrollArea()
        self.pestania_calibracion_patron.setWidgetResizable(True)
        self.pestania_calibracion_patron.setFrameShape(QFrame.NoFrame)
        self.pestania_calibracion_patron.setWidget(self.crear_pestania_calibracion_patron())
        self.pestania_historial = self.crear_pestania_historial()
        self.pestania_configuracion = self.crear_pestania_configuracion()
        for pestania, titulo in (
            (self.pestania_ajuste_escala, "1. Monitoreo de los canales activos"),
            (self.pestania_osciloscopio, "2. Osciloscopio (Señales Crudas)"),
            (self.pestania_ratiometrico, "3. Osciloscopio Ratiométrico"),
            (self.pestania_calibracion_patron, "4. Calibración contra Patrón"),
            (self.pestania_historial, "📁 5. Historial"),
            (self.pestania_configuracion, "⚙️ 6. Configuración && Canales"),
        ):
            self.pestanias.addTab(pestania, titulo)

        self.boton_cabecera = QToolButton(self.pestanias)
        self.boton_cabecera.setText("⛶")
        self.boton_cabecera.setMaximumWidth(38)
        self.boton_cabecera.clicked.connect(self.alternar_modo_enfoque_graficas)
        self.pestanias.setCornerWidget(self.boton_cabecera, Qt.TopRightCorner)
        self.pestanias.currentChanged.connect(self.al_cambiar_pestania_grafica)
        layout.addWidget(self.pestanias, stretch=1)

        self.etiqueta_estado_global = QLabel()
        self.etiqueta_estado_global.setStyleSheet("color: #7aa2f7; font-size: 11px;")
        self.etiqueta_estado_global.setWordWrap(True)
        layout.addWidget(self.etiqueta_estado_global)
        self.label_modo_analisis = QLabel("Modo Análisis CSV activo")
        self.label_modo_analisis.setStyleSheet(
            "color: white; background: #7c3aed; font-weight: bold; padding: 6px;"
        )
        self.label_modo_analisis.hide()
        layout.addWidget(self.label_modo_analisis)

        self._actualizar_boton_cabecera()
        self.al_cambiar_rg(self.rg_ohmios)
        self.actualizar_etiqueta_fs_ratio()
        self._actualizar_panel_sesion()
        self._sincronizar_vistas_canales()

    def crear_panel_hardware(self) -> QGroupBox:
        grupo = QGroupBox("Hardware: NI-USB-6210 (ai0/ai1 DIFF; ai2-ai7 y ai10-ai15 RSE)")
        layout = QVBoxLayout(grupo)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(3)
        fila = QHBoxLayout()
        self.boton_buscar_tarjeta = QPushButton("🔍 Buscar Tarjeta")
        self.boton_buscar_tarjeta.setMinimumHeight(28)
        self.boton_buscar_tarjeta.setStyleSheet("font-weight: bold; padding: 4px 8px;")
        self.boton_buscar_tarjeta.clicked.connect(self.buscar_tarjetas_nidaq)
        fila.addWidget(self.boton_buscar_tarjeta)
        fila.addWidget(QLabel("Dispositivo:"))
        self.combo_dispositivos = QComboBox()
        self.combo_dispositivos.setMinimumWidth(130)
        self.combo_dispositivos.setMaximumWidth(220)
        self.combo_dispositivos.currentIndexChanged.connect(self.al_cambiar_dispositivo)
        fila.addWidget(self.combo_dispositivos)
        fila.addWidget(QLabel("Canal Monitoreado:"))
        self.combo_canal_monitoreado = QComboBox()
        self.combo_canal_monitoreado.setMinimumWidth(180)
        self.combo_canal_monitoreado.setMaximumWidth(360)
        self.combo_canal_monitoreado.currentIndexChanged.connect(
            self.al_cambiar_canal_monitoreado
        )
        fila.addWidget(self.combo_canal_monitoreado)
        self.boton_conectar = QPushButton("🔌 Enlazar")
        self.boton_conectar.setStyleSheet(
            "background-color: #2c3e50; color: white; font-weight: bold;"
        )
        self.boton_conectar.clicked.connect(self.conectar_tarjeta)
        fila.addWidget(self.boton_conectar)
        fila.addStretch(1)
        layout.addLayout(fila)
        fila_estado = QHBoxLayout()
        self.check_modo_simulacion = QCheckBox("Modo Simulación (Puente 8 V)")
        self.check_modo_simulacion.toggled.connect(self._actualizar_indicador_hardware)
        fila_estado.addWidget(self.check_modo_simulacion)
        fila_estado.addStretch(1)
        self.indicador_hardware = QLabel()
        fila_estado.addWidget(self.indicador_hardware)
        layout.addLayout(fila_estado)
        return grupo

    # --------------------------------------------------------------------- canales

    def canales_habilitados(self) -> list[ModeloCanalNI]:
        return [canal for canal in self.canales if canal.habilitado]

    def obtener_canal_por_nombre(self, nombre: str | None) -> ModeloCanalNI | None:
        return next((canal for canal in self.canales if canal.nombre == nombre), None)

    def obtener_canal_monitoreado(self) -> ModeloCanalNI | None:
        canal = self.obtener_canal_por_nombre(self.canal_principal_nombre)
        return canal if canal is not None and canal.habilitado else None

    def actualizar_combo_canales_monitoreo(self) -> None:
        combo = self.combo_canal_monitoreado
        combo.blockSignals(True)
        combo.clear()
        for canal in self.canales_habilitados():
            combo.addItem(
                f"{canal.nombre} [{canal.modo_terminal}] | {canal.etiqueta}", canal.nombre
            )
        if combo.count() == 0:
            combo.addItem("⛔ Sin canales activos (bloqueado)", "")
        combo.setCurrentIndex(max(0, combo.findData(self.canal_principal_nombre)))
        self.canal_principal_nombre = combo.currentData()
        combo.blockSignals(False)

    def _sincronizar_vistas_canales(self) -> None:
        """Propaga a las pestañas 1, 2 y 3 un cambio en la configuración de canales."""
        self.buffers_crudos_ratio.clear()
        self.actualizar_combo_canales_monitoreo()
        self.actualizar_combos_ratio()
        self.actualizar_etiquetas_canal_monitoreado_ui()
        self._actualizar_series_grafica_vivo()

    def actualizar_estado_botones(self) -> None:
        """Único punto que habilita controles según captura, carga y análisis."""
        libre = (
            not self.secuencia_activa
            and not self.analysis_mode
            and self.csv_load_worker is None
        )
        hay_canal = self.obtener_canal_monitoreado() is not None
        self.boton_grabar_p1.setEnabled(libre and hay_canal)
        self.combo_canal_monitoreado.setEnabled(libre and hay_canal)
        self.boton_parar_grabacion_p1.setEnabled(
            self.secuencia_activa and not self._cierre_diferido
        )
        for widget in (
            self.combo_etiqueta_grabacion_p1,
            self.boton_buscar_tarjeta,
            self.boton_conectar,
            self.check_modo_simulacion,
            self.combo_dispositivos,
            self.combo_fs,
            self.spin_tiempo_osciloscopio,
            self.tabla_canales,
            self.boton_nueva_sesion,
            self.boton_nueva_sesion_hist,
            self.boton_cambiar_carpeta,
        ):
            widget.setEnabled(libre)
        self.boton_abrir_experimento.setEnabled(not self.secuencia_activa)
        self._actualizar_estado_borrador_canales()
        self._actualizar_panel_sesion()

    # -------------------------------------------------------------------- hardware

    def buscar_tarjetas_nidaq(self) -> None:
        try:
            dispositivos = workers.listar_dispositivos()
        except Exception as error:  # controlador NI-DAQmx ausente o dañado
            dispositivos = []
            self.registrar_log(f"NI-DAQmx no disponible: {error}")
        self.combo_dispositivos.clear()
        for nombre, modelo in dispositivos:
            self.combo_dispositivos.addItem(f"{nombre} ({modelo})", nombre)
            self.registrar_log(f"Tarjeta detectada: {nombre} ({modelo})")
        if not dispositivos:
            self.combo_dispositivos.addItem("SIMULADOR_USB6210", "")
        self.check_modo_simulacion.setChecked(not dispositivos)
        self._actualizar_indicador_hardware()

    def al_cambiar_dispositivo(self) -> None:
        self.nombre_dispositivo = self.combo_dispositivos.currentData() or ""

    def _actualizar_indicador_hardware(self) -> None:
        if self.check_modo_simulacion.isChecked():
            texto, colores = "Modo Simulación (Puente 8V)", ("#d35400", "#fdebd0")
        else:
            texto, colores = "NI-USB-6210 Detectada", ("#27ae60", "#d5f5e3")
        self.indicador_hardware.setText(texto)
        self.indicador_hardware.setStyleSheet(ESTILO_INDICADOR.format(*colores))

    def conectar_tarjeta(self) -> None:
        if self._usar_simulacion():
            QMessageBox.information(
                self, "Modo Simulación", "Operando en simulación de puente de Wheatstone (8V)."
            )
            return
        try:
            conectados = [nombre for nombre, _modelo in workers.listar_dispositivos()]
        except Exception as error:
            QMessageBox.critical(self, "Error", f"No se pudo consultar NI-DAQmx:\n{error}")
            return
        if self.nombre_dispositivo in conectados:
            QMessageBox.information(
                self,
                "Conexión Exitosa",
                f"Tarjeta NI-USB-6210 ({self.nombre_dispositivo}) lista.",
            )
        else:
            QMessageBox.critical(
                self,
                "Tarjeta no encontrada",
                f"{self.nombre_dispositivo or 'El dispositivo'} no está conectado. "
                "Revise el cable USB y pulse «Buscar Tarjeta».",
            )

    # --------------------------------------------------------------------- ventana

    def alternar_modo_enfoque_graficas(self) -> None:
        self.modo_enfoque_graficas = not self.modo_enfoque_graficas
        self.panel_hardware.setVisible(not self.modo_enfoque_graficas)
        self.panel_sesion.setVisible(not self.modo_enfoque_graficas)
        self._actualizar_boton_cabecera()

    def _actualizar_boton_cabecera(self) -> None:
        accion = "Mostrar" if self.modo_enfoque_graficas else "Ocultar"
        self.boton_cabecera.setAccessibleName(f"{accion} cabecera")
        self.boton_cabecera.setToolTip(f"{accion} Hardware y Sesión (F11 / Esc)")

    def resizeEvent(self, evento) -> None:
        super().resizeEvent(evento)
        columnas = self._calcular_columnas_tarjetas_p1(len(self.canales_habilitados()))
        if columnas != self._cols_tarjetas_p1:
            self.reconstruir_tarjetas_canales_p1()
        self.reacomodar_tarjetas_ratio_p1()
        for state in self.graph_states.values():
            self._actualizar_chips_canales(state)

    def keyPressEvent(self, evento) -> None:
        salir = evento.key() == Qt.Key_Escape and self.modo_enfoque_graficas
        if evento.key() == Qt.Key_F11 or salir:
            self.alternar_modo_enfoque_graficas()
            evento.accept()
            return
        super().keyPressEvent(evento)

    def closeEvent(self, evento) -> None:
        if not self.detener_secuencia():
            self._cerrar_al_finalizar = True  # se cierra sola al terminar el hilo
            evento.ignore()
            return
        self.temporizador_monitoreo.stop()
        for state in self.graph_states.values():
            state["refresh_timer"].stop()
            self._devolver_grafica(state)
            self._cancelar_render_estado(state)
        for hilo in (self.csv_load_worker, self.historial_worker):
            if hilo is not None:
                hilo.requestInterruption()
                hilo.wait()
        evento.accept()
