"""Pestaña 1: lectura en vivo de los canales, panel ratiométrico y grabación."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from software.daq_core.ratiometria import (
    compensar_fase_180_ac,
    dividir,
    metricas_ventana,
)

ESTILO_DISPLAY = (
    "font-size: 32px; font-weight: bold; color: #00f2fe; font-family: Consolas, monospace; "
    "background-color: #0b0c10; padding: 10px 14px; border: 2px solid #1f2833; border-radius: 8px;"
)
ESTILO_DISPLAY_BLOQUEADO = (
    "font-size: 32px; font-weight: bold; color: #ff4757; font-family: Consolas, monospace; "
    "background-color: #1a0000; padding: 10px 14px; border: 2px solid #ff4757; border-radius: 8px;"
)


class MonitoreoMixin:
    """Visualización del canal principal, tarjetas dinámicas y división en vivo."""

    def crear_pestania_ajuste_fondo_escala(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        self.grupo_semaforo_p1 = QGroupBox("Visualización del Canal Principal")
        layout_sem = QVBoxLayout(self.grupo_semaforo_p1)
        layout_sem.setContentsMargins(8, 4, 8, 4)
        layout_sem.setSpacing(3)
        self.display_voltaje_fondo_escala = QLabel("+0.000000 V")
        self.display_voltaje_fondo_escala.setAlignment(Qt.AlignCenter)
        self.display_voltaje_fondo_escala.setMinimumHeight(52)
        self.display_voltaje_fondo_escala.setStyleSheet(ESTILO_DISPLAY)
        layout_sem.addWidget(self.display_voltaje_fondo_escala)
        self.barra_nivel_fondo_escala = QProgressBar()
        self.barra_nivel_fondo_escala.setRange(0, 5000)
        self.barra_nivel_fondo_escala.setValue(0)
        self.barra_nivel_fondo_escala.setMinimumHeight(16)
        self.barra_nivel_fondo_escala.setTextVisible(False)
        self.barra_nivel_fondo_escala.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        layout_sem.addWidget(self.barra_nivel_fondo_escala)
        layout.addWidget(self.grupo_semaforo_p1)

        self.grupo_canales_vivos_p1 = QGroupBox("Lectura Simultánea de Canales Activos")
        self.layout_canales_vivos_p1 = QGridLayout(self.grupo_canales_vivos_p1)
        self.layout_canales_vivos_p1.setContentsMargins(8, 10, 8, 8)
        self.layout_canales_vivos_p1.setSpacing(8)
        layout.addWidget(self.grupo_canales_vivos_p1)

        self.grupo_ratiometrico_p1 = self.crear_panel_ratiometrico_p1()
        layout.addWidget(self.grupo_ratiometrico_p1)

        grupo_param = QGroupBox("Parámetros de Experimentación")
        grid = QGridLayout(grupo_param)
        grid.addWidget(QLabel("Resistencia Rg Colocada (Medida):"), 0, 0)
        self.spin_rg_colocada = QDoubleSpinBox()
        self.spin_rg_colocada.setRange(1.0, 100000.0)
        self.spin_rg_colocada.setValue(self.rg_ohmios)
        self.spin_rg_colocada.setDecimals(1)
        self.spin_rg_colocada.setSuffix(" Ω (Pines 1 y 8)")
        self.spin_rg_colocada.valueChanged.connect(self.al_cambiar_rg)
        grid.addWidget(self.spin_rg_colocada, 0, 1)
        self.label_ganancia_p1 = QLabel("Ganancia teórica actual: G = 51.00")
        self.label_ganancia_p1.setStyleSheet("font-size: 13px; font-weight: bold; color: #00f2fe;")
        self.label_ganancia_p1.setWordWrap(True)
        grid.addWidget(self.label_ganancia_p1, 1, 0, 1, 3)
        layout.addWidget(grupo_param)

        grupo_grab = QGroupBox("Grabación de Datos")
        layout_grab = QHBoxLayout(grupo_grab)
        layout_grab.addWidget(QLabel("Etiqueta:"))
        self.combo_etiqueta_grabacion_p1 = QComboBox()
        self.combo_etiqueta_grabacion_p1.setEditable(True)
        self.combo_etiqueta_grabacion_p1.setMinimumWidth(170)
        self.combo_etiqueta_grabacion_p1.addItems(["CERO", "MAXIMO (Fondo de Escala)"])
        self.combo_etiqueta_grabacion_p1.currentTextChanged.connect(
            self.al_cambiar_etiqueta_grabacion_p1
        )
        layout_grab.addWidget(self.combo_etiqueta_grabacion_p1)
        self.boton_grabar_p1 = QPushButton("▶ Grabar Datos")
        self.boton_grabar_p1.clicked.connect(lambda: self.iniciar_secuencia())
        layout_grab.addWidget(self.boton_grabar_p1)
        self.boton_parar_grabacion_p1 = QPushButton("⏹ Detener Grabación")
        self.boton_parar_grabacion_p1.setEnabled(False)
        self.boton_parar_grabacion_p1.clicked.connect(self.detener_secuencia)
        layout_grab.addWidget(self.boton_parar_grabacion_p1)
        self.label_etiqueta_grabacion_p1 = QLabel("Etiqueta: CERO")
        self.label_etiqueta_grabacion_p1.setWordWrap(True)
        layout_grab.addWidget(self.label_etiqueta_grabacion_p1, stretch=1)
        layout.addWidget(grupo_grab)
        layout.addStretch()
        scroll.setWidget(widget)
        return scroll

    def _crear_tarjeta_ratio_ui(self, titulo_inicial: str, color_acento: str) -> dict[str, QWidget]:
        tarjeta = QFrame()
        tarjeta.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tarjeta.setStyleSheet(
            f"QFrame {{ background-color: #101521; border: 1px solid {color_acento}; border-radius: 6px; }}"
        )
        vbox = QVBoxLayout(tarjeta)
        vbox.setContentsMargins(6, 4, 6, 4)
        vbox.setSpacing(2)

        lbl_titulo = QLabel(titulo_inicial)
        lbl_titulo.setWordWrap(True)
        lbl_titulo.setStyleSheet(f"border: none; font-size: 12px; font-weight: bold; color: {color_acento};")
        vbox.addWidget(lbl_titulo)

        lbl_valor = QLabel("--- V/V")
        lbl_valor.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        lbl_valor.setStyleSheet(
            f"border: none; font-size: 18px; font-weight: bold; color: {color_acento}; "
            "font-family: Consolas, monospace; padding: 2px 0px;"
        )
        vbox.addWidget(lbl_valor)

        lbl_rms = QLabel("Ruido RMS AC (detrend): --- mV/V")
        lbl_rms.setWordWrap(True)
        lbl_rms.setStyleSheet("border: none; font-size: 11px; color: #c0caf5;")
        vbox.addWidget(lbl_rms)

        lbl_vpp = QLabel("Variación Pico-Pico: --- mV/V")
        lbl_vpp.setWordWrap(True)
        lbl_vpp.setStyleSheet("border: none; font-size: 11px; color: #c0caf5;")
        vbox.addWidget(lbl_vpp)

        lbl_deriva = QLabel("Deriva lineal: --- µ/min")
        lbl_deriva.setWordWrap(True)
        lbl_deriva.setStyleSheet("border: none; font-size: 11px; color: #ff9f43;")
        vbox.addWidget(lbl_deriva)

        lbl_estado = QLabel("Ventana: 0 / 1000 muestras")
        lbl_estado.setWordWrap(True)
        lbl_estado.setStyleSheet("border: none; font-size: 10px; color: #8b9bb4;")
        vbox.addWidget(lbl_estado)

        return {
            "frame": tarjeta,
            "titulo": lbl_titulo,
            "valor": lbl_valor,
            "rms": lbl_rms,
            "vpp": lbl_vpp,
            "deriva": lbl_deriva,
            "estado": lbl_estado,
        }

    def crear_panel_ratiometrico_p1(self) -> QGroupBox:
        grupo = QGroupBox("Procesamiento Ratiométrico en Vivo (Ventana Deslizante por Muestras)")
        vbox = QVBoxLayout(grupo)
        vbox.setContentsMargins(6, 6, 6, 4)
        vbox.setSpacing(4)

        # Controles de configuración ratiométrica
        grid_ctrl = QGridLayout()
        grid_ctrl.setContentsMargins(0, 0, 0, 0)
        grid_ctrl.setSpacing(6)

        grid_ctrl.addWidget(QLabel("Ventana (N muestras):"), 0, 0)
        self.spin_ventana_ratio = QSpinBox()
        self.spin_ventana_ratio.setRange(10, 100000)
        self.spin_ventana_ratio.setSingleStep(50)
        self.spin_ventana_ratio.setValue(self.ratio_ventana_muestras)
        self.spin_ventana_ratio.setSuffix(" muestras")
        self.spin_ventana_ratio.valueChanged.connect(self.al_cambiar_config_ratio)
        grid_ctrl.addWidget(self.spin_ventana_ratio, 0, 1)
        self.label_info_fs_ratio = QLabel("")
        self.label_info_fs_ratio.setWordWrap(True)
        self.label_info_fs_ratio.setStyleSheet("font-size: 10px; font-weight: bold; color: #7aa2f7;")
        self.label_info_fs_ratio.setToolTip("Duración de la ventana a la Fs actual")
        grid_ctrl.addWidget(self.label_info_fs_ratio, 0, 4)

        grid_ctrl.addWidget(QLabel("Desfase 180° AC en:"), 0, 2)
        self.combo_ratio_desfase = QComboBox()
        self.combo_ratio_desfase.addItem("Denominador", "Denominador")
        self.combo_ratio_desfase.addItem("Numerador", "Numerador")
        self.combo_ratio_desfase.currentIndexChanged.connect(self.al_cambiar_config_ratio)
        self.combo_ratio_desfase.setMaximumWidth(180)
        grid_ctrl.addWidget(self.combo_ratio_desfase, 0, 3)

        grid_ctrl.addWidget(QLabel("Numerador:"), 1, 0)
        self.combo_ratio_num = QComboBox()
        self.combo_ratio_num.setMinimumWidth(120)
        self.combo_ratio_num.setMaximumWidth(220)
        self.combo_ratio_num.currentIndexChanged.connect(self.al_cambiar_config_ratio)
        grid_ctrl.addWidget(self.combo_ratio_num, 1, 1)
        self.boton_invertir_ratio = QPushButton("⇄ Invertir división")
        self.boton_invertir_ratio.setMinimumHeight(26)
        self.boton_invertir_ratio.setStyleSheet("font-weight: bold; padding: 2px 8px;")
        self.boton_invertir_ratio.clicked.connect(self.invertir_canales_ratio)
        grid_ctrl.addWidget(self.boton_invertir_ratio, 1, 2)
        grid_ctrl.addWidget(QLabel("Denominador:"), 1, 3)
        self.combo_ratio_den = QComboBox()
        self.combo_ratio_den.setMinimumWidth(120)
        self.combo_ratio_den.setMaximumWidth(220)
        self.combo_ratio_den.currentIndexChanged.connect(self.al_cambiar_config_ratio)
        grid_ctrl.addWidget(self.combo_ratio_den, 1, 4)

        vbox.addLayout(grid_ctrl)

        # Dos tarjetas lado a lado (responsivas en resizeEvent)
        self.layout_tarjetas_ratio_p1 = QGridLayout()
        self.layout_tarjetas_ratio_p1.setContentsMargins(0, 2, 0, 0)
        self.layout_tarjetas_ratio_p1.setSpacing(8)

        self.tarjeta_ratio_dir = self._crear_tarjeta_ratio_ui("División Directa (Num / Den)", "#00f2fe")
        self.tarjeta_ratio_comp = self._crear_tarjeta_ratio_ui("División Compensada 180° (Num / Den')", "#2ed573")

        self.layout_tarjetas_ratio_p1.addWidget(self.tarjeta_ratio_dir["frame"], 0, 0)
        self.layout_tarjetas_ratio_p1.addWidget(self.tarjeta_ratio_comp["frame"], 0, 1)
        self.layout_tarjetas_ratio_p1.setColumnStretch(0, 1)
        self.layout_tarjetas_ratio_p1.setColumnStretch(1, 1)
        vbox.addLayout(self.layout_tarjetas_ratio_p1)

        return grupo

    def al_cambiar_etiqueta_grabacion_p1(self, texto: str) -> None:
        if not self.secuencia_activa:
            self.label_etiqueta_grabacion_p1.setText(f"Etiqueta: {texto.strip() or 'CERO'}")

    def _calcular_columnas_tarjetas_p1(self, n_canales: int) -> int:
        if n_canales <= 1:
            return 1
        ancho = self.grupo_canales_vivos_p1.width()
        if ancho <= 100:
            ancho = self.width()
        if ancho >= 1150 and n_canales >= 4:
            return 4
        if ancho >= 800 and n_canales >= 3:
            return 3
        if ancho >= 520:
            return 2
        return 1

    def actualizar_etiqueta_fs_ratio(self) -> None:
        segundos = self.ratio_ventana_muestras / self.frecuencia_muestreo_fs
        self.label_info_fs_ratio.setText(f"= {segundos:.3f} s a {self.frecuencia_muestreo_fs} Hz")

    def actualizar_combos_ratio(self) -> None:
        canales_activos = self.canales_habilitados()
        prev_num = self.ratio_canal_num
        prev_den = self.ratio_canal_den

        self.combo_ratio_num.blockSignals(True)
        self.combo_ratio_den.blockSignals(True)
        self.combo_ratio_num.clear()
        self.combo_ratio_den.clear()

        if not canales_activos:
            self.combo_ratio_num.addItem("⛔ Sin canales activos", "")
            self.combo_ratio_den.addItem("⛔ Sin canales activos", "")
            self.ratio_canal_num = ""
            self.ratio_canal_den = ""
        else:
            for c in canales_activos:
                texto = f"{c.nombre} [{c.modo_terminal}]"
                self.combo_ratio_num.addItem(texto, c.nombre)
                self.combo_ratio_den.addItem(texto, c.nombre)

            idx_num = self.combo_ratio_num.findData(prev_num)
            if idx_num < 0:
                idx_num = 0
            self.combo_ratio_num.setCurrentIndex(idx_num)
            self.ratio_canal_num = str(self.combo_ratio_num.currentData() or "")

            idx_den = self.combo_ratio_den.findData(prev_den)
            if idx_den < 0:
                # Elegir un canal distinto al numerador por defecto si hay >= 2 activos
                idx_den = 1 if (len(canales_activos) >= 2 and idx_num == 0) else 0
            self.combo_ratio_den.setCurrentIndex(idx_den)
            self.ratio_canal_den = str(self.combo_ratio_den.currentData() or "")

        self.combo_ratio_num.setEnabled(len(canales_activos) >= 1)
        self.combo_ratio_den.setEnabled(len(canales_activos) >= 1)
        self.boton_invertir_ratio.setEnabled(len(canales_activos) >= 2)

        self.combo_ratio_num.blockSignals(False)
        self.combo_ratio_den.blockSignals(False)

        if self.ratio_canal_num != prev_num or self.ratio_canal_den != prev_den:
            self.historial_ratio_dir.clear()
            self.historial_ratio_comp.clear()

        self.recalcular_y_mostrar_ratio()

    def al_cambiar_config_ratio(self) -> None:
        nuevo_n = int(self.spin_ventana_ratio.value())
        cambio_ventana = nuevo_n != self.ratio_ventana_muestras
        if cambio_ventana:
            self.ratio_ventana_muestras = nuevo_n
            self.buffers_crudos_ratio = {
                nombre: datos[-nuevo_n:]
                for nombre, datos in self.buffers_crudos_ratio.items()
            }

        nuevo_num = str(self.combo_ratio_num.currentData() or "")
        nuevo_den = str(self.combo_ratio_den.currentData() or "")
        nuevo_desfase = str(self.combo_ratio_desfase.currentData() or "Denominador")

        cambio_par = (
            cambio_ventana
            or nuevo_num != self.ratio_canal_num
            or nuevo_den != self.ratio_canal_den
            or nuevo_desfase != self.ratio_canal_desfase_180
        )

        self.ratio_canal_num = nuevo_num
        self.ratio_canal_den = nuevo_den
        self.ratio_canal_desfase_180 = nuevo_desfase

        if cambio_par:
            self.historial_ratio_dir.clear()
            self.historial_ratio_comp.clear()

        self.actualizar_etiqueta_fs_ratio()
        self.recalcular_y_mostrar_ratio()
        self._actualizar_controles_contextuales(self.graph_states["ratio"])

    def invertir_canales_ratio(self) -> None:
        num_actual = self.combo_ratio_num.currentData()
        den_actual = self.combo_ratio_den.currentData()
        if not num_actual or not den_actual:
            return

        idx_nuevo_num = self.combo_ratio_num.findData(den_actual)
        idx_nuevo_den = self.combo_ratio_den.findData(num_actual)
        if idx_nuevo_num >= 0 and idx_nuevo_den >= 0:
            self.combo_ratio_num.blockSignals(True)
            self.combo_ratio_den.blockSignals(True)
            self.combo_ratio_num.setCurrentIndex(idx_nuevo_num)
            self.combo_ratio_den.setCurrentIndex(idx_nuevo_den)
            self.combo_ratio_num.blockSignals(False)
            self.combo_ratio_den.blockSignals(False)
            self.al_cambiar_config_ratio()

    def _aplicar_estado_tarjeta_ratio(
        self,
        tarjeta: dict[str, QWidget],
        titulo: str,
        metricas: dict[str, float] | None,
        m_muestras: int,
        n_ventana: int,
        mensaje_inactivo: str | None = None,
    ) -> None:
        lbl_titulo = tarjeta["titulo"]
        lbl_valor = tarjeta["valor"]
        lbl_rms = tarjeta["rms"]
        lbl_vpp = tarjeta["vpp"]
        lbl_deriva = tarjeta["deriva"]
        lbl_estado = tarjeta["estado"]

        lbl_titulo.setText(titulo)
        if mensaje_inactivo is not None:
            lbl_valor.setText(mensaje_inactivo)
            lbl_rms.setText("Ruido RMS AC (detrend): ---")
            lbl_vpp.setText("Variación Pico-Pico: ---")
            lbl_deriva.setText("Deriva lineal: ---")
            lbl_estado.setText(f"Ventana: 0 / {n_ventana} muestras")
            return

        if metricas is None:
            lbl_valor.setText("⚠ |Den| < 1e-9 V")
            lbl_rms.setText("Ruido RMS AC (detrend): ---")
            lbl_vpp.setText("Variación Pico-Pico: ---")
            lbl_deriva.setText("Deriva lineal: ---")
            lbl_estado.setText(f"Ventana: {m_muestras} / {n_ventana} muestras")
            return

        lbl_valor.setText(f"{metricas['promedio']:+.6f} V/V")
        rms = metricas["rms_ac"]
        texto_rms = f"{rms * 1e6:.2f} µV/V" if rms < 1e-3 else f"{rms * 1e3:.4f} mV/V"
        lbl_rms.setText(f"Ruido RMS AC (detrend): {texto_rms}")
        lbl_vpp.setText(f"Variación Pico-Pico: {metricas['vpp'] * 1e3:.4f} mV/V")
        lbl_deriva.setText(f"Deriva lineal: {metricas['deriva_u_min']:+.2f} µ/min")
        lbl_estado.setText(f"Ventana: {m_muestras} / {n_ventana} muestras")

    def alimentar_buffers_ratio_y_refrescar(
        self, bloque: dict[str, np.ndarray], t_relativo: float
    ) -> None:
        n = self.ratio_ventana_muestras
        for nombre, muestras in bloque.items():
            previas = self.buffers_crudos_ratio.get(nombre, muestras[:0])
            self.buffers_crudos_ratio[nombre] = np.concatenate((previas, muestras))[-n:]
        self.recalcular_y_mostrar_ratio(t_marca=t_relativo)

    def recalcular_y_mostrar_ratio(self, t_marca: float | None = None) -> None:
        """Actualiza ambas tarjetas; ``t_marca`` añade el punto al historial de deriva."""
        num, den = self.ratio_canal_num, self.ratio_canal_den
        n = self.ratio_ventana_muestras
        en_numerador = self.ratio_canal_desfase_180 == "Numerador"
        marcas = ("'", "") if en_numerador else ("", "'")
        tarjetas = (
            (self.tarjeta_ratio_dir, f"División Directa ({num or '---'} / {den or '---'})"),
            (
                self.tarjeta_ratio_comp,
                f"División Compensada 180° ({num or '---'}{marcas[0]} / {den or '---'}{marcas[1]})",
            ),
        )
        activos = {canal.nombre for canal in self.canales_habilitados()}
        v_num = self.buffers_crudos_ratio.get(num, np.empty(0))
        v_den = self.buffers_crudos_ratio.get(den, np.empty(0))
        m = min(v_num.size, v_den.size)
        mensaje = None
        if len(activos) < 2 or not {num, den} <= activos:
            mensaje = "⏸ Requiere 2 canales activos"
        elif m == 0:
            mensaje = "Esperando muestras..."
        if mensaje:
            for tarjeta, titulo in tarjetas:
                self._aplicar_estado_tarjeta_ratio(tarjeta, titulo, None, 0, n, mensaje)
            return

        v_num, v_den = v_num[-m:], v_den[-m:]
        directa = dividir(v_num, v_den)
        if en_numerador:
            v_num = compensar_fase_180_ac(v_num)
        else:
            v_den = compensar_fase_180_ac(v_den)
        historiales = (self.historial_ratio_dir, self.historial_ratio_comp)
        for (tarjeta, titulo), serie, historial in zip(
            tarjetas, (directa, dividir(v_num, v_den)), historiales
        ):
            serie = serie[np.isfinite(serie)]
            if t_marca is not None and serie.size:
                historial.append((t_marca, float(serie.mean())))
            self._aplicar_estado_tarjeta_ratio(
                tarjeta, titulo, metricas_ventana(serie, historial), m, n
            )

    def reacomodar_tarjetas_ratio_p1(self) -> None:
        ancho = self.grupo_ratiometrico_p1.width()
        if ancho <= 100:
            ancho = self.width()
        cols = 2 if ancho >= 640 else 1
        if cols == self._cols_tarjetas_ratio_p1:
            return
        self._cols_tarjetas_ratio_p1 = cols
        self.layout_tarjetas_ratio_p1.removeWidget(self.tarjeta_ratio_dir["frame"])
        self.layout_tarjetas_ratio_p1.removeWidget(self.tarjeta_ratio_comp["frame"])
        if cols == 2:
            self.layout_tarjetas_ratio_p1.addWidget(self.tarjeta_ratio_dir["frame"], 0, 0)
            self.layout_tarjetas_ratio_p1.addWidget(self.tarjeta_ratio_comp["frame"], 0, 1)
            self.layout_tarjetas_ratio_p1.setColumnStretch(0, 1)
            self.layout_tarjetas_ratio_p1.setColumnStretch(1, 1)
        else:
            self.layout_tarjetas_ratio_p1.addWidget(self.tarjeta_ratio_dir["frame"], 0, 0)
            self.layout_tarjetas_ratio_p1.addWidget(self.tarjeta_ratio_comp["frame"], 1, 0)
            self.layout_tarjetas_ratio_p1.setColumnStretch(0, 1)
            self.layout_tarjetas_ratio_p1.setColumnStretch(1, 0)

    def _limpiar_layout_grid(self, layout: QGridLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def reconstruir_tarjetas_canales_p1(self) -> None:
        self._limpiar_layout_grid(self.layout_canales_vivos_p1)
        self.tarjetas_canales_p1.clear()

        canales_activos = self.canales_habilitados()
        if not canales_activos:
            self._cols_tarjetas_p1 = 1
            aviso = QLabel(
                "⛔ No hay canales activos. Active uno o más canales en la pestaña '6. Configuración & Canales'."
            )
            aviso.setAlignment(Qt.AlignCenter)
            aviso.setWordWrap(True)
            aviso.setStyleSheet(
                "font-size: 12px; font-weight: bold; color: #ff4757; padding: 10px; "
                "background-color: #1a0000; border: 1px dashed #ff4757; border-radius: 6px;"
            )
            self.layout_canales_vivos_p1.addWidget(aviso, 0, 0)
            return

        cols = self._calcular_columnas_tarjetas_p1(len(canales_activos))
        self._cols_tarjetas_p1 = cols

        for idx, c in enumerate(canales_activos):
            es_principal = c.nombre == self.canal_principal_nombre
            color_modo = "#00ffff" if c.modo_terminal == "DIFF" else "#39ff14"
            borde = "#00f2fe" if es_principal else "#2f3b52"
            grosor_borde = "2px" if es_principal else "1px"
            fondo = "#0f1724" if es_principal else "#121620"

            tarjeta = QFrame()
            tarjeta.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            tarjeta.setStyleSheet(
                f"QFrame {{ background-color: {fondo}; border: {grosor_borde} solid {borde}; border-radius: 6px; }}"
            )
            vbox = QVBoxLayout(tarjeta)
            vbox.setContentsMargins(10, 8, 10, 8)
            vbox.setSpacing(3)

            badge_princ = "  ★ PRINCIPAL" if es_principal else ""
            lbl_titulo = QLabel(f"{c.nombre} [{c.modo_terminal}]{badge_princ}")
            lbl_titulo.setWordWrap(True)
            lbl_titulo.setStyleSheet(
                f"border: none; font-size: 12px; font-weight: bold; color: {color_modo};"
            )
            vbox.addWidget(lbl_titulo)

            lbl_etq = QLabel(c.etiqueta)
            lbl_etq.setWordWrap(True)
            lbl_etq.setStyleSheet("border: none; font-size: 11px; color: #c0caf5;")
            vbox.addWidget(lbl_etq)

            lbl_valor = QLabel("+0.00000 V")
            lbl_valor.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            lbl_valor.setStyleSheet(
                f"border: none; font-size: 21px; font-weight: bold; color: {color_modo}; "
                "font-family: Consolas, monospace; padding: 2px 0px;"
            )
            vbox.addWidget(lbl_valor)

            pines = c.pines
            lbl_detalle = QLabel(f"{pines} | Esperando lectura...")
            lbl_detalle.setWordWrap(True)
            lbl_detalle.setStyleSheet("border: none; font-size: 10px; color: #8b9bb4;")
            vbox.addWidget(lbl_detalle)

            fila = idx // cols
            col = idx % cols
            self.layout_canales_vivos_p1.addWidget(tarjeta, fila, col)
            self.tarjetas_canales_p1[c.nombre] = {
                "frame": tarjeta,
                "valor": lbl_valor,
                "detalle": lbl_detalle,
                "pines": pines,
            }

        for col_idx in range(cols):
            self.layout_canales_vivos_p1.setColumnStretch(col_idx, 1)

        self.actualizar_tarjetas_canales_p1()

    def actualizar_tarjetas_canales_p1(self) -> None:
        for ch_nom, refs in self.tarjetas_canales_p1.items():
            stats = self.ultimas_estadisticas_canales.get(ch_nom)
            lbl_valor, lbl_detalle = refs["valor"], refs["detalle"]
            pines = str(refs["pines"])
            if stats is not None:
                promedio, vpp_mv, sigma_mv = stats
                lbl_valor.setText(f"{promedio:+.5f} V")
                lbl_detalle.setText(f"{pines} | Vpp: {vpp_mv:.2f} mV | σ: {sigma_mv:.2f} mV")

    def actualizar_etiquetas_canal_monitoreado_ui(self) -> None:
        canal = self.obtener_canal_monitoreado()
        if canal is None:
            self.display_voltaje_fondo_escala.setText("BLOQUEADO")
            self.display_voltaje_fondo_escala.setStyleSheet(ESTILO_DISPLAY_BLOQUEADO)
            self.barra_nivel_fondo_escala.setValue(0)
            estado = "⛔ Monitoreo bloqueado: no hay canales habilitados en '6. Configuración & Canales'."
        else:
            self.display_voltaje_fondo_escala.setStyleSheet(ESTILO_DISPLAY)
            activos = ", ".join(c.nombre for c in self.canales_habilitados())
            estado = (
                f"Monitoreando: {canal.nombre} ({canal.modo_terminal} — {canal.pines}) | "
                f"Canales activos: [{activos}]"
            )
        if not self.secuencia_activa and not self.analysis_mode:
            self.etiqueta_estado_global.setText(estado)
        self.reconstruir_tarjetas_canales_p1()
        self.actualizar_estado_botones()

    def al_cambiar_canal_monitoreado(self) -> None:
        canal = self.obtener_canal_por_nombre(self.combo_canal_monitoreado.currentData())
        if canal is None or not canal.habilitado:
            self.actualizar_combo_canales_monitoreo()
            return
        self.canal_principal_nombre = canal.nombre
        self.actualizar_etiquetas_canal_monitoreado_ui()
        estadisticas = self.ultimas_estadisticas_canales.get(canal.nombre)
        if estadisticas is not None:
            self.ultimo_voltaje_monitoreado = estadisticas[0]
            self.actualizar_visualizacion_fondo_escala(estadisticas[0])
        if self.temporizador_monitoreo.isActive():
            QTimer.singleShot(10, self.ejecutar_bloque_adquisicion)
        self.registrar_log(
            f"Canal monitoreado seleccionado: {canal.nombre} ({canal.modo_terminal})"
        )

    def actualizar_visualizacion_fondo_escala(self, voltaje: float) -> None:
        self.display_voltaje_fondo_escala.setText(f"{voltaje:+.6f} V")
        self.barra_nivel_fondo_escala.setValue(int(np.clip(voltaje * 1000.0, 0.0, 5000.0)))
        self.barra_nivel_fondo_escala.setStyleSheet(
            "QProgressBar { background: #0b0c10; border: 1px solid #1f2833; border-radius: 4px; }"
            "QProgressBar::chunk { background-color: #ff9f43; border-radius: 3px; }"
        )
