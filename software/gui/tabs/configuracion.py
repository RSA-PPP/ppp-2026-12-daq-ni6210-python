"""Pestaña 6: canales, muestreo, INA114AP, carpeta y calibración de referencia."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from software.daq_core.session_io import RANGOS_ADC_V, sanitizar_rango_adc
from software.gui.models import (
    cargar_canales_yaml,
    ganancia_ina114,
    sincronizar_rangos_yaml,
)

NOTA_CANALES = (
    "✓ REGLA DE HARDWARE: ai0 usa el par diferencial AI 0 (+) / AI 8 (−) y ai1 usa "
    "AI 1 (+) / AI 9 (−). Los canales Single-Ended disponibles son ai2-ai7 y ai10-ai15; "
    "AI8 y AI9 no se listan porque son los retornos de ai0/ai1 en DIFF. Todos los canales "
    "marcados en 'Hab.' se muestran en la pestaña principal y se graban en columnas del CSV."
)
NOTA_MULTIPLEXOR = (
    "⚠ MULTIPLEXOR: la NI USB-6210 comparte un solo ADC. Si mezcla rangos de ±0.2 V o ±1 V con "
    "±10 V, el amplificador puede no asentarse entre canales y arrastrar parte del canal "
    "anterior (ghosting). Use rangos similares, fuentes de baja impedancia o una Fs menor."
)
ESTILO_GANANCIA = "font-size: 13px; font-weight: bold; color: #00f2fe;"


class ConfiguracionMixin:
    """Borrador de canales con confirmación y parámetros de adquisición."""

    def crear_pestania_configuracion(self) -> QWidget:
        contenido = QWidget()
        layout = QVBoxLayout(contenido)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)
        layout.addWidget(self._crear_grupo_canales(), stretch=1)
        layout.addWidget(self._crear_grupo_tiempos())
        layout.addWidget(self._crear_grupo_ina())
        layout.addWidget(self._crear_grupo_carpeta())
        layout.addWidget(self._crear_grupo_referencia())
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(contenido)
        return scroll

    def _crear_grupo_canales(self) -> QGroupBox:
        grupo = QGroupBox(
            "1. Asignación de Canales NI-USB-6210 (ai0: AI0/AI8 DIFF | ai1: AI1/AI9 DIFF | "
            "ai2-ai7 y ai10-ai15 en RSE)"
        )
        layout = QVBoxLayout(grupo)
        tabla = QTableWidget(0, 5)
        tabla.setHorizontalHeaderLabels(
            ["Hab.", "Canal Físico", "Etiqueta / Sensor", "Modo Terminal", "Rango ADC"]
        )
        for columna, ancho in ((0, 50), (1, 360), (2, 180), (3, 120)):
            tabla.setColumnWidth(columna, ancho)
        tabla.horizontalHeader().setStretchLastSection(True)
        tabla.setAlternatingRowColors(True)
        tabla.setMinimumHeight(360)
        tabla.itemChanged.connect(self.al_editar_item_tabla_canales)
        self.tabla_canales = tabla
        layout.addWidget(tabla)

        fila = QHBoxLayout()
        self.boton_guardar_canales = QPushButton("Guardar configuración")
        self.boton_guardar_canales.clicked.connect(self.guardar_configuracion_canales)
        self.boton_revertir_canales = QPushButton("Revertir cambios")
        self.boton_revertir_canales.clicked.connect(self.revertir_configuracion_canales)
        self.label_estado_borrador = QLabel()
        fila.addWidget(self.boton_guardar_canales)
        fila.addWidget(self.boton_revertir_canales)
        fila.addWidget(self.label_estado_borrador)
        fila.addStretch(1)
        layout.addLayout(fila)
        for texto, color in ((NOTA_CANALES, "#00f2fe"), (NOTA_MULTIPLEXOR, "#ff9f43")):
            nota = QLabel(texto)
            nota.setWordWrap(True)
            nota.setStyleSheet(f"color: {color}; font-size: 11px; font-weight: bold;")
            layout.addWidget(nota)
        self.poblar_tabla_canales_ui()
        return grupo

    def _crear_grupo_tiempos(self) -> QGroupBox:
        grupo = QGroupBox("2. Tiempos de Integración de Ventana y Frecuencia de Muestreo")
        form = QFormLayout(grupo)
        self.spin_tiempo_osciloscopio = QDoubleSpinBox()
        self.spin_tiempo_osciloscopio.setRange(0.05, 2.0)
        self.spin_tiempo_osciloscopio.setDecimals(2)
        self.spin_tiempo_osciloscopio.setValue(self.tiempo_ventana_osciloscopio)
        self.spin_tiempo_osciloscopio.setSuffix(" s")
        self.spin_tiempo_osciloscopio.valueChanged.connect(self.al_cambiar_tiempos_config)
        form.addRow("Intervalo de refresco visual:", self.spin_tiempo_osciloscopio)
        self.combo_fs = QComboBox()
        for texto, fs in (
            ("500 Hz", 500),
            ("1000 Hz (Estándar recomendado)", 1000),
            ("2000 Hz", 2000),
            ("5000 Hz", 5000),
        ):
            self.combo_fs.addItem(texto, fs)
        self.combo_fs.setCurrentIndex(self.combo_fs.findData(self.frecuencia_muestreo_fs))
        self.combo_fs.currentIndexChanged.connect(self.al_cambiar_tiempos_config)
        form.addRow("Frecuencia de Muestreo ADC (Fs):", self.combo_fs)
        return grupo

    def _crear_grupo_ina(self) -> QGroupBox:
        grupo = QGroupBox("3. Circuito Pre-amplificador INA114AP y Puente de Wheatstone (8 V)")
        form = QFormLayout(grupo)
        self.spin_vexc = QDoubleSpinBox()
        self.spin_vexc.setRange(1.0, 15.0)
        self.spin_vexc.setDecimals(2)
        self.spin_vexc.setValue(self.v_excitacion_puente)
        self.spin_vexc.setSuffix(" V")
        self.spin_vexc.valueChanged.connect(self.al_cambiar_parametros_ina)
        form.addRow("Tensión de Excitación del Puente (Vexc):", self.spin_vexc)
        self.spin_rg = QDoubleSpinBox()
        self.spin_rg.setRange(1.0, 100_000.0)
        self.spin_rg.setDecimals(1)
        self.spin_rg.setValue(self.rg_ohmios)
        self.spin_rg.setSuffix(" Ω (Pines 1 y 8)")
        self.spin_rg.valueChanged.connect(self.al_cambiar_rg)
        form.addRow("Resistencia de Ganancia (Rg):", self.spin_rg)
        self.label_ganancia_teorica = QLabel()
        self.label_ganancia_teorica.setStyleSheet(ESTILO_GANANCIA)
        form.addRow("Ganancia Teórica:", self.label_ganancia_teorica)
        return grupo

    def _crear_grupo_carpeta(self) -> QGroupBox:
        grupo = QGroupBox("4. Carpeta de Sesiones")
        layout = QHBoxLayout(grupo)
        self.line_carpeta_secuencias = QLineEdit(self.carpeta_base_secuencias)
        self.line_carpeta_secuencias.setReadOnly(True)
        layout.addWidget(self.line_carpeta_secuencias)
        self.boton_cambiar_carpeta = QPushButton("Cambiar Carpeta...")
        self.boton_cambiar_carpeta.clicked.connect(self.al_cambiar_carpeta_almacenamiento)
        layout.addWidget(self.boton_cambiar_carpeta)
        return grupo

    def _crear_grupo_referencia(self) -> QGroupBox:
        grupo = QGroupBox("5. Calibración Oficial de Referencia (sensors_config.yaml, solo lectura)")
        layout = QVBoxLayout(grupo)
        self.label_referencia_yaml = QLabel(self._texto_referencia_yaml())
        self.label_referencia_yaml.setWordWrap(True)
        self.label_referencia_yaml.setStyleSheet("color: #c0caf5; font-size: 11px;")
        layout.addWidget(self.label_referencia_yaml)
        return grupo

    def _texto_referencia_yaml(self) -> str:
        try:
            canal = cargar_canales_yaml(self.ruta_configuracion)["ai0"]
        except (OSError, ValueError, KeyError) as error:
            return f"No se pudo leer la calibración de referencia: {error}"
        return (
            f"{canal.id} (Fase 3): G efectiva = {canal.amplifier_gain:.4f} "
            f"(nominal {canal.amplifier_gain_nominal:g}), "
            f"offset = {canal.amplifier_offset_v:+.7f} V. "
            "No se aplica a los voltajes: el CSV guarda siempre la lectura cruda del ADC.\n"
            "Lectura puntual (Fase 4): el estimador recomendado es iqr_filtered_mean con "
            "N = 250 muestras a 1000 Hz; se ejecuta con python/scripts/fase4_medicion_puntual.py."
        )

    # ----------------------------------------------------------- borrador de canales

    def poblar_tabla_canales_ui(self) -> None:
        tabla = self.tabla_canales
        tabla.blockSignals(True)
        tabla.setRowCount(len(self.canales))
        for fila, canal in enumerate(self.canales):
            casilla = QCheckBox()
            casilla.setChecked(canal.habilitado)
            casilla.toggled.connect(self._actualizar_estado_borrador_canales)
            tabla.setCellWidget(fila, 0, casilla)

            es_diff = canal.modo_terminal == "DIFF"
            fisico = QTableWidgetItem(f"{canal.nombre} — {canal.pines}")
            modo = QTableWidgetItem(canal.modo_terminal)
            modo.setForeground(QColor("#00ffff" if es_diff else "#39ff14"))
            if es_diff:
                modo.setFont(QFont("Segoe UI", 9, QFont.Bold))
            for celda in (fisico, modo):
                celda.setFlags(celda.flags() & ~Qt.ItemIsEditable)
            tabla.setItem(fila, 1, fisico)
            tabla.setItem(fila, 2, QTableWidgetItem(canal.etiqueta))
            tabla.setItem(fila, 3, modo)

            combo = QComboBox()
            for rango in RANGOS_ADC_V[canal.modo_terminal]:
                combo.addItem(f"±{rango:g} V", rango)
            canal.rango_voltaje = sanitizar_rango_adc(canal.modo_terminal, canal.rango_voltaje)
            combo.setCurrentIndex(combo.findData(canal.rango_voltaje))
            combo.currentIndexChanged.connect(self._actualizar_estado_borrador_canales)
            tabla.setCellWidget(fila, 4, combo)
        tabla.blockSignals(False)
        self.snapshot_canales = self._leer_borrador_canales()
        self._actualizar_estado_borrador_canales()

    def _leer_borrador_canales(self) -> list[dict[str, object]]:
        return [
            {
                "habilitado": self.tabla_canales.cellWidget(fila, 0).isChecked(),
                "etiqueta": self.tabla_canales.item(fila, 2).text().strip() or canal.nombre,
                "rango_v": sanitizar_rango_adc(
                    canal.modo_terminal, self.tabla_canales.cellWidget(fila, 4).currentData()
                ),
            }
            for fila, canal in enumerate(self.canales)
        ]

    def hay_cambios_sin_guardar(self) -> bool:
        return self._leer_borrador_canales() != self.snapshot_canales

    def _actualizar_estado_borrador_canales(self, *_args) -> None:
        cambios = self.hay_cambios_sin_guardar()
        editable = not self.secuencia_activa and not self.analysis_mode
        self.boton_guardar_canales.setEnabled(cambios and editable)
        self.boton_revertir_canales.setEnabled(cambios and editable)
        self.label_estado_borrador.setText(
            "● Cambios sin guardar" if cambios else "Sin cambios"
        )
        self.label_estado_borrador.setStyleSheet(
            f"color: {'#ff9f43' if cambios else '#8b9bb4'}; font-weight: bold;"
        )

    def al_editar_item_tabla_canales(self, item: QTableWidgetItem | None) -> None:
        if item is not None and item.column() == 2:
            self._actualizar_estado_borrador_canales()

    def revertir_configuracion_canales(self) -> None:
        """Vuelve a mostrar la configuración vigente y descarta el borrador."""
        if self.secuencia_activa or self.analysis_mode:
            return
        self.poblar_tabla_canales_ui()

    def _describir_cambios(self, borrador: list[dict[str, object]]) -> list[str]:
        textos = {
            "habilitado": ("Habilitado", lambda v: "Sí" if v else "No"),
            "etiqueta": ("Etiqueta", str),
            "rango_v": ("Rango", lambda v: f"±{v:g} V"),
        }
        return [
            f"{canal.nombre} ({antes['etiqueta']}): {titulo} "
            f"{formato(antes[clave])} -> {formato(despues[clave])}"
            for canal, antes, despues in zip(self.canales, self.snapshot_canales, borrador)
            for clave, (titulo, formato) in textos.items()
            if antes[clave] != despues[clave]
        ]

    def guardar_configuracion_canales(self) -> None:
        if self.secuencia_activa or self.analysis_mode:
            return
        borrador = self._leer_borrador_canales()
        cambios = self._describir_cambios(borrador)
        if not cambios:
            self._actualizar_estado_borrador_canales()
            return
        respuesta = QMessageBox.question(
            self,
            "Confirmar configuración",
            "Se cambiarán los parámetros de los canales en esta sesión:\n"
            + "\n".join(cambios)
            + "\n\n¿Desea aplicar estos cambios?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if respuesta != QMessageBox.Yes:
            return
        rangos = {}
        for canal, dato in zip(self.canales, borrador):
            if dato["rango_v"] != canal.rango_voltaje:
                rangos[canal.nombre] = dato["rango_v"]
            canal.habilitado = dato["habilitado"]
            canal.etiqueta = dato["etiqueta"]
            canal.rango_voltaje = dato["rango_v"]
        self.poblar_tabla_canales_ui()  # refleja también las etiquetas normalizadas
        self._sincronizar_vistas_canales()
        self.registrar_log("Configuración de canales aplicada: " + "; ".join(cambios))
        if rangos:
            self._ofrecer_sincronizar_yaml(rangos)

    def _ofrecer_sincronizar_yaml(self, rangos: dict[str, float]) -> None:
        """El YAML solo guarda rangos; se modifica únicamente si el usuario acepta."""
        detalle = ", ".join(f"{nombre}: ±{rango:g} V" for nombre, rango in rangos.items())
        respuesta = QMessageBox.question(
            self,
            "Sincronizar sensors_config.yaml",
            "Los cambios ya están activos en esta sesión.\n\n"
            f"¿Desea guardar también los rangos ({detalle}) en sensors_config.yaml? "
            "Ese archivo lo usan los scripts de las Fases 3 a 5. "
            "Las etiquetas y los canales habilitados no se guardan en él.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if respuesta != QMessageBox.Yes:
            return
        try:
            actualizados = sincronizar_rangos_yaml(rangos, self.ruta_configuracion)
        except (OSError, ValueError) as error:
            QMessageBox.critical(
                self,
                "No se modificó sensors_config.yaml",
                f"El archivo original se conserva sin cambios:\n{error}",
            )
            return
        self.registrar_log(f"sensors_config.yaml actualizado: {', '.join(actualizados)}")

    # ------------------------------------------------------------ otros parámetros

    def al_cambiar_tiempos_config(self) -> None:
        self.tiempo_ventana_osciloscopio = self.spin_tiempo_osciloscopio.value()
        self.frecuencia_muestreo_fs = int(self.combo_fs.currentData())
        self.actualizar_etiqueta_fs_ratio()
        for state in self.graph_states.values():
            self._actualizar_texto_ventana_grafica(state)
        if self.temporizador_monitoreo.isActive():
            self.reanudar_monitoreo()
        self.registrar_log(
            f"Configuración: refresco={self.tiempo_ventana_osciloscopio:.2f} s, "
            f"Fs={self.frecuencia_muestreo_fs} Hz"
        )

    def al_cambiar_parametros_ina(self) -> None:
        self.v_excitacion_puente = self.spin_vexc.value()

    def al_cambiar_rg(self, valor: float) -> None:
        """Rg es un único valor editable desde las pestañas 1 y 6."""
        self.rg_ohmios = float(valor)
        for spin in (self.spin_rg, self.spin_rg_colocada):
            spin.blockSignals(True)
            spin.setValue(valor)
            spin.blockSignals(False)
        ganancia = ganancia_ina114(self.rg_ohmios)
        self.label_ganancia_p1.setText(f"Ganancia teórica actual: G = {ganancia:.2f}")
        self.label_ganancia_teorica.setText(f"G = {ganancia:.2f}  [G = 1 + (50 kΩ / Rg)]")

    def al_cambiar_carpeta_almacenamiento(self) -> None:
        """Cambia la carpeta base; la sesión abierta se cierra y queda donde estaba."""
        nueva = QFileDialog.getExistingDirectory(
            self, "Seleccionar Carpeta Base de Sesiones", self.carpeta_base_secuencias
        )
        if not nueva or self.secuencia_activa:
            return
        self.cerrar_sesion()
        self.carpeta_base_secuencias = nueva
        self._actualizar_panel_sesion()
        self.registrar_log(f"Carpeta base de sesiones: {nueva}")
        self.cargar_historial_guardado()
