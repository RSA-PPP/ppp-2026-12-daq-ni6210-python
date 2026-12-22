"""Pestañas 2 y 3: osciloscopio multicanal y ratiométrico, en vivo o desde CSV."""

from __future__ import annotations

import math
import os
from collections import deque

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from software.daq_core.csv_stream import leer_csv_experimento
from software.daq_core.ratiometria import (
    media_movil,
    reducir_envolvente,
    series_ratiometricas,
)
from software.gui.workers import CargadorCSVWorker

ETIQUETAS_RATIO = {
    "direct_raw": "Directa cruda (V/V)",
    "direct_smooth": "Directa suavizada (V/V)",
    "comp_raw": "Compensada 180° cruda (V/V)",
    "comp_smooth": "Compensada 180° suavizada (V/V)",
}
CASILLAS_RATIO = {
    "direct_raw": "Directa cruda",
    "direct_smooth": "Directa suav.",
    "comp_raw": "Comp. 180° cruda",
    "comp_smooth": "Comp. 180° suav.",
}
BYTES_AVISO_CSV = 500 * 1024 * 1024
PESTANIAS_GRAFICAS = {1: "raw", 2: "ratio"}


class VentanaGraficaIndependiente(QMainWindow):
    """Aloja una gráfica desacoplada; al cerrarse, la devuelve a su pestaña."""

    def __init__(self, titulo: str, al_cerrar, parent=None) -> None:
        super().__init__(parent)
        self._al_cerrar = al_cerrar
        self.devuelta = False
        self.setWindowTitle(titulo)
        self.resize(1000, 700)

    def closeEvent(self, evento) -> None:
        if not self.devuelta:
            self.devuelta = True
            self._al_cerrar()
        evento.accept()


class GraficasMixin:
    """Estado y dibujo de las gráficas de voltaje y de relación."""

    def crear_pestania_osciloscopio(self) -> QWidget:
        return self._crear_panel_osciloscopio("raw")

    def crear_pestania_ratiometrico(self) -> QWidget:
        return self._crear_panel_osciloscopio("ratio")

    def _crear_panel_osciloscopio(self, tipo: str) -> QWidget:
        es_ratio = tipo == "ratio"
        root = QWidget()
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(3, 3, 3, 3)
        root_layout.setSpacing(3)

        canales = self.canales_habilitados()
        ids = list(ETIQUETAS_RATIO) if es_ratio else [c.nombre for c in canales]
        labels = dict(ETIQUETAS_RATIO) if es_ratio else {c.nombre: c.etiqueta for c in canales}

        panel = QWidget(root)
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.setSpacing(3)
        barra = QFrame(panel)
        barra.setObjectName(f"barra_{tipo}")
        barra.setStyleSheet(
            "QFrame#barra_raw, QFrame#barra_ratio { background:#20232e; border-radius:5px; }"
            "QLabel { color:#c0caf5; }"
        )
        barra_layout = QVBoxLayout(barra)
        barra_layout.setContentsMargins(6, 4, 6, 4)
        barra_layout.setSpacing(2)

        fila_senales = QHBoxLayout()
        fila_senales.setContentsMargins(0, 0, 0, 0)
        fila_senales.setSpacing(4)
        fila_senales.addWidget(QLabel("Señales:"))
        chips_host = QWidget(barra)
        chips_layout = QHBoxLayout(chips_host)
        chips_layout.setContentsMargins(0, 0, 0, 0)
        chips_layout.setSpacing(4)
        chips_layout.addStretch(1)
        fila_senales.addWidget(chips_host, 1)
        menu_canales = QMenu(root)
        boton_canales = QToolButton(barra)
        boton_canales.setText("Canales (0/0) ▾")
        boton_canales.setPopupMode(QToolButton.InstantPopup)
        boton_canales.setMenu(menu_canales)
        fila_senales.addWidget(boton_canales)
        barra_layout.addLayout(fila_senales)

        fila_controles = QHBoxLayout()
        fila_controles.setContentsMargins(0, 0, 0, 0)
        fila_controles.setSpacing(5)
        fila_controles.addWidget(QLabel("Vista:"))
        vista = QComboBox(barra)
        for texto, dato in (("Todo junto", "overlay"), ("Cuadrícula", "separate"),
                            ("Principal + mini", "lateral")):
            vista.addItem(texto, dato)
        vista.setMinimumWidth(150)
        vista.setMaximumWidth(222)
        vista_font = vista.font()
        vista_font.setPointSize(9)
        vista.setFont(vista_font)
        vista.setItemData(vista.findData("lateral"), "Principal + mini", Qt.ToolTipRole)
        fila_controles.addWidget(vista)
        etiqueta_focus = QLabel("Principal:")
        focus = QComboBox(barra)
        focus.setMaximumWidth(105)
        fila_controles.addWidget(etiqueta_focus)
        fila_controles.addWidget(focus)
        etiqueta_modo = QLabel("Modo:")
        fila_controles.addWidget(etiqueta_modo)
        modo = QComboBox(barra)
        modo.addItem("Crudo", "raw")
        modo.addItem("Suavizado", "smooth")
        modo.setMinimumWidth(110)
        modo.setMaximumWidth(120)
        fila_controles.addWidget(modo)
        spin_ventana = QSpinBox(barra)
        spin_ventana.setRange(10, 100000)
        spin_ventana.setValue(1000)
        spin_ventana.setPrefix("W: ")
        spin_ventana.setMinimumWidth(115)
        spin_ventana.setMaximumWidth(125)
        fila_controles.addWidget(spin_ventana)
        etiqueta_tiempo = QLabel("(= 1.00 s)")
        fila_controles.addWidget(etiqueta_tiempo)
        suavizado = QComboBox(barra)
        suavizado.addItem("Causal", "causal")
        suavizado.addItem("Centrada", "centered")
        suavizado.setMinimumWidth(105)
        suavizado.setMaximumWidth(115)
        fila_controles.addWidget(suavizado)
        boton_ajustar = QPushButton("Ajustar", barra)
        boton_limpiar = QPushButton("Limpiar", barra)
        boton_popout = QPushButton("↗", barra)
        boton_popout.setToolTip("Ventana aparte: desacoplar esta gráfica; cerrar la ventana la trae de vuelta.")
        for button in (boton_ajustar, boton_limpiar, boton_popout):
            button.setMaximumHeight(27)
            if button is boton_popout:
                button.setFixedWidth(34)
            fila_controles.addWidget(button)
        status = QLabel("En espera", barra)
        status.setToolTip("En espera: inicia “Grabar Datos” en Pestaña 1 o abre un CSV. Se muestra el conteo exacto de puntos y Fs cuando hay datos.")
        status_font = status.font()
        status_font.setPointSize(9)
        status.setFont(status_font)
        status.setMinimumWidth(180)
        status.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        status.setWordWrap(False)
        fila_controles.addWidget(status)
        chip_live = QToolButton(barra)
        chip_live.setText("P1: ai0 / ai1 | N=1000")
        chip_live.setMaximumWidth(160)
        chip_live.setToolTip("Configuración ratiométrica en vivo. Clic para abrir Pestaña 1.")
        chip_live.clicked.connect(lambda: self.pestanias.setCurrentIndex(0))
        boton_ratio_csv = QPushButton("⚙ División (CSV)", barra)
        boton_ratio_csv.setToolTip("Configura numerador, denominador, desfase y ventana para el CSV")
        chip_csv_config = QLabel(barra)
        chip_csv_config.setObjectName("chipConfiguracionCSV")
        chip_csv_config.setMinimumWidth(0)
        chip_csv_font = chip_csv_config.font()
        chip_csv_font.setPointSize(7)
        chip_csv_config.setFont(chip_csv_font)
        chip_csv_config.setToolTip("Configuración ratiométrica aplicada al análisis CSV")
        chip_csv_config.hide()
        if es_ratio:
            fila_controles.addWidget(chip_live)
            fila_senales.addWidget(chip_csv_config)
            fila_senales.addWidget(boton_ratio_csv)
        else:
            chip_live.hide()
        boton_ratio_csv.hide()
        fila_controles.addStretch(1)
        barra_layout.addLayout(fila_controles)
        panel_layout.addWidget(barra, 0)

        plots_host = QWidget(panel)
        plots_layout = QGridLayout(plots_host)
        plots_layout.setContentsMargins(0, 0, 0, 0)
        plots_layout.setSpacing(4)
        empty_label = QLabel("", plots_host)
        empty_label.setAlignment(Qt.AlignCenter)
        empty_label.setStyleSheet("color:#8b9bb4; font-size:15px; background:#16161e;")
        empty_label.hide()
        panel_layout.addWidget(plots_host, 1)
        root_layout.addWidget(panel, 1)

        selected = {"direct_raw", "comp_raw"} if es_ratio else set(ids)
        state = {
            "kind": tipo, "root": root, "root_layout": root_layout, "panel": panel,
            "checks": {}, "labels": labels, "ids": ids, "selected": selected,
            "view": vista, "focus": focus, "focus_label": etiqueta_focus,
            "mode": modo, "mode_label": etiqueta_modo, "window": spin_ventana, "window_time": etiqueta_tiempo,
            "smoothing": suavizado, "chips_host": chips_host, "chips_layout": chips_layout,
            "channel_menu": menu_canales, "channel_button": boton_canales,
            "plot_menu_actions": {}, "plots_host": plots_host, "plots_layout": plots_layout,
            "empty_label": empty_label, "plots": [], "times": [],
            "data": {sid: [] for sid in ids}, "pending": False,
            "series_modes": {sid: "raw" for sid in ids},
            "status": status, "is_ratio": es_ratio,
            "render_queue": deque(), "render_timer": QTimer(root),
            "refresh_timer": QTimer(root), "popout": None,
            "placeholder": None,
            "ratio_live_chip": chip_live if es_ratio else None,
            "ratio_csv_chip": chip_csv_config if es_ratio else None,
            "ratio_csv_button": boton_ratio_csv if es_ratio else None,
            "ratio_dialog": None,
        }
        state["render_timer"].setInterval(50)
        state["render_timer"].timeout.connect(lambda s=state: self._habilitar_siguiente_plot(s))
        state["refresh_timer"].setInterval(100)
        state["refresh_timer"].timeout.connect(
            lambda s=state: self.refrescar_graficas_pendientes(s["kind"])
        )
        self.graph_states[tipo] = state

        self._crear_casillas(state)
        vista.currentIndexChanged.connect(lambda _=0, s=state: self._al_cambiar_vista_grafica(s))
        focus.currentIndexChanged.connect(lambda _=0, s=state: self._reconstruir_plots(s))
        modo.currentIndexChanged.connect(lambda _=0, s=state: self._al_cambiar_modo_curvas(s))
        spin_ventana.valueChanged.connect(lambda _=0, s=state: self._actualizar_texto_ventana_grafica(s))
        suavizado.currentIndexChanged.connect(lambda _=0, s=state: self._reajustar_grafica(s))
        boton_ajustar.clicked.connect(lambda _=False, s=state: self._reajustar_grafica(s))
        boton_limpiar.clicked.connect(lambda _=False, s=state: self.limpiar_graficas(s["kind"]))
        boton_popout.clicked.connect(lambda _=False, s=state: self.desacoplar_grafica(s))
        if es_ratio:
            self._crear_dialogo_ratio_csv(root, state)
        self._actualizar_texto_ventana_grafica(state)
        self._actualizar_controles_contextuales(state)
        self._reconstruir_plots(state)
        return root

    def _color_grafica(self, sid: str, indice: int = 0) -> str:
        numero = int(sid[2:]) if sid.startswith("ai") else indice
        return pg.intColor(numero, hues=16).name()

    # ---------------------------------------------------------- selección de señales

    def _crear_casillas(self, state: dict) -> None:
        """Rehace las casillas y el menú a partir de ``ids`` y ``selected``."""
        for casilla in state["checks"].values():
            casilla.hide()
            casilla.deleteLater()
        state["checks"] = {}
        for indice, sid in enumerate(state["ids"]):
            color = self._color_grafica(sid, indice)
            etiqueta = state["labels"][sid]
            texto = CASILLAS_RATIO[sid] if state["is_ratio"] else f"{sid} · {etiqueta}"
            casilla = QCheckBox(texto, state["chips_host"])
            canal = self.obtener_canal_por_nombre(sid)
            casilla.setToolTip(
                f"{sid} — {etiqueta} ({canal.pines})" if canal is not None else etiqueta
            )
            casilla.setChecked(sid in state["selected"])
            casilla.setStyleSheet(
                f"QCheckBox{{color:{color};font-weight:bold;padding:2px 5px;border-radius:8px;}}"
                "QCheckBox::indicator{width:12px;height:12px;border:1px solid #d8dee9;"
                "border-radius:2px;}"
                f"QCheckBox::indicator:checked{{background-color:{color};}}"
            )
            casilla.toggled.connect(
                lambda visible, clave=sid, s=state: self._al_cambiar_serie_visible(
                    s, clave, visible
                )
            )
            state["checks"][sid] = casilla
        self._reconstruir_menu_canales(state)
        self._actualizar_chips_canales(state)

    def _reconstruir_menu_canales(self, state: dict) -> None:
        menu = state["channel_menu"]
        menu.clear()
        menu.addAction("Marcar todos").triggered.connect(
            lambda _=False, s=state: self._seleccionar_canales(s, set(s["ids"]))
        )
        menu.addAction("Desmarcar todos").triggered.connect(
            lambda _=False, s=state: self._seleccionar_canales(s, set())
        )
        menu.addSeparator()
        acciones = {}
        for indice, sid in enumerate(state["ids"]):
            accion = QAction(f"{sid} · {state['labels'][sid]}", menu)
            accion.setCheckable(True)
            accion.setChecked(sid in state["selected"])
            muestra = QPixmap(12, 12)
            muestra.fill(QColor(self._color_grafica(sid, indice)))
            accion.setIcon(QIcon(muestra))
            accion.toggled.connect(state["checks"][sid].setChecked)
            menu.addAction(accion)
            acciones[sid] = accion
        state["plot_menu_actions"] = acciones

    def _actualizar_chips_canales(self, state: dict) -> None:
        """Muestra las casillas que caben; el resto queda en el menú «Canales»."""
        layout, host = state["chips_layout"], state["chips_host"]
        while layout.count():
            widget = layout.takeAt(0).widget()
            if widget is not None:
                widget.hide()
        ids, casillas = state["ids"], state["checks"]
        disponible = max(320, host.width())
        visibles, usado = set(), 0
        for sid in ids:
            necesario = casillas[sid].sizeHint().width() + 8
            cabe = usado + necesario <= disponible and (len(ids) <= 6 or len(visibles) < 5)
            if state["is_ratio"] or cabe:
                visibles.add(sid)
                usado += necesario
                layout.addWidget(casillas[sid])
                casillas[sid].show()
        layout.addStretch(1)
        state["visible_chip_ids"] = visibles
        self._actualizar_resumen_canales(state)

    def _actualizar_resumen_canales(self, state: dict) -> None:
        total = len(state["ids"])
        state["channel_button"].setText(f"Canales ({len(state['selected'])}/{total}) ▾")
        state["channel_button"].setVisible(
            total > 3 or len(state["visible_chip_ids"]) < total
        )
        for sid, accion in state["plot_menu_actions"].items():
            accion.blockSignals(True)
            accion.setChecked(sid in state["selected"])
            accion.blockSignals(False)

    def _seleccionar_canales(self, state: dict, nuevos: set) -> None:
        """Aplica una selección completa redibujando una sola vez."""
        state["selected"] = set(nuevos)
        for sid, casilla in state["checks"].items():
            casilla.blockSignals(True)
            casilla.setChecked(sid in nuevos)
            casilla.blockSignals(False)
        self._actualizar_resumen_canales(state)
        self._reconstruir_plots(state)

    def _al_cambiar_serie_visible(self, state: dict, sid: str, visible: bool) -> None:
        if sid not in state["checks"]:
            return
        if visible:
            state["selected"].add(sid)
        else:
            state["selected"].discard(sid)
        self._actualizar_resumen_canales(state)
        self._reconstruir_plots(state)

    # --------------------------------------------------------- división para CSV

    def _crear_dialogo_ratio_csv(self, root: QWidget, state: dict) -> None:
        dialogo = QDialog(root)
        dialogo.setWindowTitle("División ratiométrica para CSV")
        form = QFormLayout(dialogo)
        self.combo_analysis_num = QComboBox(dialogo)
        self.combo_analysis_den = QComboBox(dialogo)
        self.combo_analysis_phase = QComboBox(dialogo)
        self.combo_analysis_phase.addItem("Desfase AC en denominador", "Denominador")
        self.combo_analysis_phase.addItem("Desfase AC en numerador", "Numerador")
        self.spin_analysis_ratio_window = QSpinBox(dialogo)
        self.spin_analysis_ratio_window.setRange(10, 100_000)
        self.spin_analysis_ratio_window.setValue(self.ratio_ventana_muestras)
        self.combo_analysis_smoothing = QComboBox(dialogo)
        self.combo_analysis_smoothing.addItem("Causal", "Causal")
        self.combo_analysis_smoothing.addItem("Centrada", "Centrada")
        form.addRow("Numerador:", self.combo_analysis_num)
        form.addRow("Denominador:", self.combo_analysis_den)
        form.addRow("Desfase 180° AC:", self.combo_analysis_phase)
        form.addRow("Ventana N muestras:", self.spin_analysis_ratio_window)
        form.addRow("Ventana deslizante:", self.combo_analysis_smoothing)
        aplicar = QPushButton("Aplicar", dialogo)
        aplicar.clicked.connect(lambda: self._aplicar_configuracion_ratio_csv(state))
        form.addRow(aplicar)
        state["ratio_dialog"] = dialogo
        state["ratio_csv_button"].clicked.connect(dialogo.show)

    def _leer_configuracion_ratio_csv_controles(self) -> dict[str, object]:
        return {
            "num": self.combo_analysis_num.currentData() or "",
            "den": self.combo_analysis_den.currentData() or "",
            "phase": self.combo_analysis_phase.currentData(),
            "window": self.spin_analysis_ratio_window.value(),
            "smoothing": self.combo_analysis_smoothing.currentData(),
        }

    def _aplicar_configuracion_ratio_csv(self, state: dict) -> None:
        self.analysis_ratio_applied = self._leer_configuracion_ratio_csv_controles()
        self._actualizar_controles_contextuales(state)
        self._marcar_grafica_pendiente(state)
        self.refrescar_graficas_pendientes("ratio")
        state["ratio_dialog"].accept()

    def _analysis_ratio_series(self) -> dict[str, np.ndarray]:
        config = self.analysis_ratio_applied
        if not config or not {config["num"], config["den"]} <= self.analysis_data.keys():
            return {}
        return series_ratiometricas(
            self.analysis_data[config["num"]],
            self.analysis_data[config["den"]],
            config["window"],
            desfase_en_numerador=config["phase"] == "Numerador",
            centrada=config["smoothing"] == "Centrada",
        )

    # --------------------------------------------------------- controles de la barra

    def _actualizar_texto_ventana_grafica(self, state: dict) -> None:
        fs = self.analysis_fs or self.frecuencia_muestreo_fs
        state["window_time"].setText(f"(= {state['window'].value() / fs:.2f} s)")
        self._actualizar_controles_contextuales(state)
        self._marcar_grafica_pendiente(state)
        if not self.secuencia_activa:
            self.refrescar_graficas_pendientes(state["kind"])

    def _actualizar_controles_contextuales(self, state: dict) -> None:
        lateral = state["view"].currentData() == "lateral"
        state["focus_label"].setVisible(lateral)
        state["focus"].setVisible(lateral)
        # En P3 el suavizado ya son series propias; su ventana se fija en P1 o en el CSV.
        suavizado = not state["is_ratio"] and "smooth" in state["series_modes"].values()
        for clave in ("mode", "mode_label"):
            state[clave].setVisible(not state["is_ratio"])
        for clave in ("window", "window_time", "smoothing"):
            state[clave].setVisible(suavizado)
        if not state["is_ratio"]:
            return
        state["ratio_live_chip"].setVisible(not self.analysis_mode)
        state["ratio_csv_button"].setVisible(self.analysis_mode)
        state["ratio_csv_chip"].setVisible(self.analysis_mode)
        state["ratio_live_chip"].setText(
            f"P1: {self.ratio_canal_num or '---'} / {self.ratio_canal_den or '---'} | "
            f"N={self.ratio_ventana_muestras}"
        )
        state["ratio_live_chip"].setToolTip(
            f"Desfase 180° AC aplicado al {self.ratio_canal_desfase_180.lower()}; ventana de "
            f"{self.ratio_ventana_muestras} muestras. Clic para ir a Pestaña 1."
        )
        config = self.analysis_ratio_applied
        if config:
            state["ratio_csv_chip"].setText(
                f"CSV: {config['num']} / {config['den']} | N={config['window']} "
                f"({config['smoothing']})"
            )

    def _al_cambiar_modo_curvas(self, state: dict) -> None:
        state["series_modes"] = dict.fromkeys(state["ids"], state["mode"].currentData())
        self._actualizar_controles_contextuales(state)
        self._marcar_grafica_pendiente(state)
        self.refrescar_graficas_pendientes(state["kind"])

    def _al_cambiar_vista_grafica(self, state: dict) -> None:
        self._actualizar_controles_contextuales(state)
        self._reconstruir_plots(state)

    def _state_visible(self, state: dict) -> bool:
        ventana = state["popout"]
        if ventana is not None and ventana.isVisible():
            return True
        return (
            PESTANIAS_GRAFICAS.get(self.pestanias.currentIndex()) == state["kind"]
            and state["root"].isVisible()
        )

    # -------------------------------------------------------------------- gráficas

    def _vaciar_plots(self, state: dict) -> None:
        self._cancelar_render_estado(state)
        layout, vacio = state["plots_layout"], state["empty_label"]
        while layout.count():
            widget = layout.takeAt(0).widget()
            if widget is vacio:
                widget.hide()
            elif widget is not None:
                widget.hide()
                widget.deleteLater()
        for columna in range(layout.columnCount()):
            layout.setColumnStretch(columna, 0)
        for fila in range(layout.rowCount()):
            layout.setRowStretch(fila, 0)
        state["plots"] = []

    def _crear_plot(self, state: dict, grupo: list[str], superpuestas: bool) -> dict:
        contenedor = QWidget(state["plots_host"])
        contenedor.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        layout = QVBoxLayout(contenedor)
        layout.setContentsMargins(0, 0, 0, 0)
        plot = pg.PlotWidget(parent=contenedor)
        plot.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        plot.setUpdatesEnabled(False)
        plot.showGrid(x=True, y=True, alpha=0.25)
        plot.setLabel("bottom", "Tiempo", units="s")
        if state["is_ratio"]:
            plot.setLabel("left", "Relación (V/V)")
        else:
            plot.setLabel("left", "Voltaje", units="V")
        if superpuestas:
            plot.setTitle(
                "División directa y compensada 180°" if state["is_ratio"] else "Voltaje (V)"
            )
            plot.addLegend(offset=(8, 8))
        else:
            plot.setTitle(state["labels"][grupo[0]])
        plot.disableAutoRange()
        curvas = {
            sid: plot.plot(
                [],
                [],
                pen=pg.mkPen(self._color_grafica(sid, state["ids"].index(sid)), width=1),
                name=state["labels"][sid],
            )
            for sid in grupo
        }
        texto = pg.TextItem("", color="#8b9bb4", anchor=(0.5, 0.5))
        plot.addItem(texto, ignoreBounds=True)
        texto.hide()
        layout.addWidget(plot)
        return {"widget": plot, "container": contenedor, "curves": curvas, "empty_text": texto}

    def _reconstruir_plots(self, state: dict) -> None:
        self._vaciar_plots(state)
        layout = state["plots_layout"]
        seleccion = [sid for sid in state["ids"] if sid in state["selected"]]
        vista = state["view"].currentData()

        foco = state["focus"]
        foco.blockSignals(True)
        previo = foco.currentData()
        foco.clear()
        for sid in seleccion:
            foco.addItem(state["labels"][sid], sid)
        foco.setCurrentIndex(max(0, foco.findData(previo)) if seleccion else -1)
        foco.blockSignals(False)

        state["pending"] = True
        if not seleccion:
            state["empty_label"].setText("Selecciona al menos una señal en la barra superior")
            layout.addWidget(state["empty_label"], 0, 0)
            state["empty_label"].show()
            self.refrescar_graficas_pendientes(state["kind"])
            return

        superpuestas = vista == "overlay"
        grupos = [seleccion] if superpuestas else [[sid] for sid in seleccion]
        state["plots"] = [self._crear_plot(state, grupo, superpuestas) for grupo in grupos]
        contenedores = [info["container"] for info in state["plots"]]
        n = len(contenedores)
        if vista == "lateral" and n > 1:
            layout.addWidget(contenedores.pop(foco.currentIndex()), 0, 0, n - 1, 1)
            for fila, contenedor in enumerate(contenedores):
                layout.addWidget(contenedor, fila, 1)
                layout.setRowStretch(fila, 1)
            layout.setColumnStretch(0, 3)
            layout.setColumnStretch(1, 1)
        else:
            columnas = math.ceil(math.sqrt(n))
            for i, contenedor in enumerate(contenedores):
                layout.addWidget(contenedor, i // columnas, i % columnas)
                layout.setRowStretch(i // columnas, 1)
                layout.setColumnStretch(i % columnas, 1)
        layout.activate()
        self.refrescar_graficas_pendientes(state["kind"])

    def desacoplar_grafica(self, state: dict) -> None:
        if state["popout"] is not None:
            state["popout"].raise_()
            state["popout"].activateWindow()
            return
        state["root_layout"].removeWidget(state["panel"])
        aviso = QWidget(state["root"])
        layout = QVBoxLayout(aviso)
        layout.addStretch(1)
        mensaje = QLabel("La gráfica está abierta en una ventana independiente.")
        mensaje.setAlignment(Qt.AlignCenter)
        layout.addWidget(mensaje)
        regresar = QPushButton("↩ Traer de vuelta")
        regresar.clicked.connect(lambda: self._devolver_grafica(state))
        layout.addWidget(regresar, alignment=Qt.AlignCenter)
        layout.addStretch(1)
        state["root_layout"].addWidget(aviso, 1)
        state["placeholder"] = aviso
        ventana = VentanaGraficaIndependiente(
            "Osciloscopio ratiométrico" if state["is_ratio"] else "Osciloscopio — señales crudas",
            lambda: self._devolver_grafica(state),
            self,
        )
        state["popout"] = ventana
        ventana.setCentralWidget(state["panel"])
        ventana.show()
        self._programar_render(state)

    def _devolver_grafica(self, state: dict) -> None:
        ventana = state["popout"]
        if ventana is None:
            return
        state["popout"] = None
        self._cancelar_render_estado(state)
        panel = ventana.takeCentralWidget()
        if not ventana.devuelta:
            ventana.devuelta = True
            ventana.close()
        ventana.deleteLater()
        state["root_layout"].removeWidget(state["placeholder"])
        state["placeholder"].deleteLater()
        state["placeholder"] = None
        state["root_layout"].addWidget(panel, 1)
        panel.show()
        self._programar_render(state)

    def _reajustar_grafica(self, state: dict) -> None:
        self._marcar_grafica_pendiente(state)
        self.refrescar_graficas_pendientes(state["kind"])

    def limpiar_graficas(self, tipo: str) -> None:
        """Vacía la gráfica en vivo; no afecta al CSV ni a un experimento abierto."""
        state = self.graph_states[tipo]
        state["times"].clear()
        for bloques in state["data"].values():
            bloques.clear()
        self._reajustar_grafica(state)

    def _marcar_grafica_pendiente(self, state: dict) -> None:
        state["pending"] = True

    def _append_graph_data(
        self, state: dict, tiempos: np.ndarray, valores: dict[str, np.ndarray]
    ) -> None:
        state["times"].append(tiempos)
        for sid in state["ids"]:
            state["data"][sid].append(valores[sid])
        self._marcar_grafica_pendiente(state)

    @staticmethod
    def _unir(bloques: list[np.ndarray]) -> np.ndarray:
        """Junta los bloques en vivo y guarda el resultado para el próximo refresco."""
        if len(bloques) > 1:
            bloques[:] = [np.concatenate(bloques)]
        return bloques[0] if bloques else np.empty(0)

    def refrescar_graficas_pendientes(self, solo_tipo: str | None = None) -> None:
        for state in self.graph_states.values():
            if (
                state["pending"]
                and solo_tipo in (None, state["kind"])
                and self._state_visible(state)
            ):
                state["pending"] = False
                self._refrescar_estado(state)

    def _refrescar_estado(self, state: dict) -> None:
        error = None
        if self.analysis_mode:
            tiempos = self.analysis_time
            series = self.analysis_data
            if state["is_ratio"]:
                try:
                    series = self._analysis_ratio_series()
                except Exception as exc:
                    series, error = {}, f"Error al calcular la división: {exc}"
        else:
            tiempos = self._unir(state["times"])
            series = {sid: self._unir(state["data"][sid]) for sid in state["ids"]}

        ordenado = tiempos.size < 2 or bool(np.all(np.diff(tiempos) >= 0))
        invalid_ratio = (
            state["is_ratio"]
            and self.analysis_mode
            and bool(state["selected"])
            and not any(np.isfinite(series.get(sid, np.empty(0))).any() for sid in state["selected"])
        )
        if error is None and tiempos.size:
            if not ordenado:
                error = "Eje X no monótono: se omitió la gráfica sin reordenar las muestras."
            elif invalid_ratio and len(self.analysis_data) < 2:
                error = "Faltan 2 canales para calcular la división."
            elif invalid_ratio:
                error = "Denominador 0/NaN: no hay valores finitos para graficar."

        for info in state["plots"]:
            # Cada gráfica tiene su propio error para no contaminar a las demás.
            plot_error = error
            ya_visible = info["widget"].updatesEnabled()
            info["widget"].setUpdatesEnabled(False)
            try:
                if plot_error is None:
                    plot_error = self._dibujar_plot(state, info, tiempos, series)
                else:
                    for curva in info["curves"].values():
                        curva.setData([], [])
            except Exception as exc:
                plot_error = f"Error al actualizar la gráfica: {exc}"
            self._mostrar_aviso_plot(info, plot_error)
            info["widget"].setUpdatesEnabled(ya_visible)
        self._programar_render(state)
        self._actualizar_status(state, tiempos, error)

    def _dibujar_plot(
        self, state: dict, info: dict, tiempos: np.ndarray, series: dict[str, np.ndarray]
    ) -> str | None:
        """Dibuja las curvas de una gráfica; devuelve un aviso si queda vacía."""
        plot = info["widget"]
        # El ancho aún no es fiable si la pestaña no se ha mostrado.
        max_puntos = max(4000, 2 * plot.viewport().width())
        limites = []
        for sid, curva in info["curves"].items():
            valores = series.get(sid, np.empty(0))
            if valores.size != tiempos.size or not tiempos.size:
                curva.setData([], [])
                continue
            if not state["is_ratio"] and state["series_modes"][sid] == "smooth":
                valores = media_movil(
                    valores,
                    state["window"].value(),
                    centrada=state["smoothing"].currentData() == "centered",
                )
            x, y = reducir_envolvente(tiempos, valores, max_puntos)
            curva.setData(x, y, skipFiniteCheck=True)
            if y.size:
                limites += [y.min(), y.max()]
        if not limites:
            return (
                "No hay valores finitos para mostrar en esta gráfica."
                if tiempos.size
                else "En espera: no hay datos para mostrar"
            )
        minimo, maximo = min(limites), max(limites)
        margen = max((maximo - minimo) * 0.05, abs(maximo) * 1e-6, 1e-9)
        plot.setYRange(minimo - margen, maximo + margen, padding=0)
        plot.setXRange(tiempos[0], max(tiempos[-1], tiempos[0] + 1e-3), padding=0.01)
        return None

    @staticmethod
    def _mostrar_aviso_plot(info: dict, mensaje: str | None) -> None:
        texto = info["empty_text"]
        texto.setVisible(mensaje is not None)
        if mensaje is not None:
            texto.setText(mensaje)
            texto.setPos(info["widget"].getViewBox().viewRect().center())

    def _actualizar_status(self, state: dict, tiempos: np.ndarray, error: str | None) -> None:
        detalle = ""
        if not state["selected"]:
            texto = "Sin señales"
        elif error is not None:
            texto = error
        elif tiempos.size:
            fs = self.analysis_fs or self.frecuencia_muestreo_fs
            texto = f"{tiempos.size:,} pts | {fs / 1000:g} kHz"
            detalle = f"{tiempos.size:,} muestras exactas | Fs = {fs:g} Hz"
        else:
            texto = "En espera — CSV o graba"
            detalle = "Inicia “Grabar Datos” en Pestaña 1 o abre un CSV."
        state["status"].setText(texto)
        state["status"].setToolTip(detalle or texto)

    # ---------------------------------------------------- repintado escalonado

    def _programar_render(self, state: dict) -> None:
        """Muestra las gráficas recién creadas de una en una para no congelar la ventana.

        Las que ya se muestran no pasan por la cola: con refrescos cada 100 ms, las
        últimas de una cuadrícula nunca llegarían a repintarse.
        """
        state["render_queue"] = deque(
            info["widget"] for info in state["plots"] if not info["widget"].updatesEnabled()
        )
        if state["render_queue"] and not state["render_timer"].isActive():
            state["render_timer"].start()

    def _habilitar_siguiente_plot(self, state: dict) -> None:
        if state["render_queue"]:
            state["render_queue"].popleft().setUpdatesEnabled(True)
        if not state["render_queue"]:
            state["render_timer"].stop()

    def _cancelar_render_estado(self, state: dict) -> None:
        state["render_timer"].stop()
        while state["render_queue"]:
            state["render_queue"].popleft().setUpdatesEnabled(True)

    def al_cambiar_pestania_grafica(self, indice: int) -> None:
        activo = PESTANIAS_GRAFICAS.get(indice)
        for tipo, state in self.graph_states.items():
            if tipo == activo:
                self._actualizar_chips_canales(state)
                self._ajustar_temporizador_grafica(state)
                self.refrescar_graficas_pendientes(tipo)
            elif state["popout"] is None:
                state["refresh_timer"].stop()
                self._cancelar_render_estado(state)

    def _ajustar_temporizador_grafica(self, state: dict) -> None:
        if self.secuencia_activa and self._state_visible(state):
            state["refresh_timer"].start(max(100, self.obtener_intervalo_monitoreo_ms()))
        else:
            state["refresh_timer"].stop()

    # ------------------------------------------------------------- modo análisis

    def abrir_experimento(self, ruta: str | None = None) -> None:
        if self.csv_load_worker is not None:
            self.csv_load_worker.requestInterruption()
            self.etiqueta_estado_global.setText("Cancelando la carga del CSV...")
            return
        if self.analysis_mode:
            self.cerrar_experimento()
            return
        if self.secuencia_activa:
            QMessageBox.warning(
                self, "Captura activa", "Detenga la grabación antes de abrir un experimento."
            )
            return
        if ruta is None:
            ruta, _ = QFileDialog.getOpenFileName(
                self,
                "Abrir experimento CSV",
                self.carpeta_base_secuencias,
                "CSV (*.csv);;Todos los archivos (*)",
                options=QFileDialog.Option.DontUseNativeDialog,
            )
        if not ruta or not self._confirmar_csv_grande(ruta):
            return
        self.boton_abrir_experimento.setText("Cancelar carga")
        self.boton_grabar_p1.setEnabled(False)
        self.etiqueta_estado_global.setText("Cargando CSV en segundo plano...")
        hilo = CargadorCSVWorker(ruta, self)
        hilo.cargado.connect(self._al_cargar_csv_experimento)
        hilo.error.connect(self._al_fallar_carga_csv)
        hilo.cancelado.connect(self._al_cancelar_carga_csv)
        hilo.progreso.connect(self._al_avanzar_carga_csv)
        hilo.finished.connect(hilo.deleteLater)
        self.csv_load_worker = hilo
        hilo.start()

    def _confirmar_csv_grande(self, ruta: str) -> bool:
        try:
            tamano = os.path.getsize(ruta)
        except OSError:
            return True  # el lector informará el error concreto
        if tamano <= BYTES_AVISO_CSV:
            return True
        respuesta = QMessageBox.question(
            self,
            "CSV de gran tamaño",
            f"El archivo ocupa {tamano / 1024**2:,.0f} MB. La carga puede tardar y usar bastante "
            "memoria, aunque se puede cancelar en cualquier momento.\n\n¿Desea abrirlo?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        return respuesta == QMessageBox.Yes

    def cargar_csv_experimento(self, ruta: str) -> None:
        """Carga síncrona para scripts y pruebas; la interfaz usa ``abrir_experimento``."""
        self._al_cargar_csv_experimento(leer_csv_experimento(ruta))

    def _al_cargar_csv_experimento(self, datos: dict) -> None:
        self.csv_load_worker = None
        self.analysis_time = datos["time"]
        self.analysis_data = datos["channels"]
        self.analysis_fs = datos["fs"]
        self.analysis_path = datos["path"]
        self._cambiar_modo_analisis(True)
        self.etiqueta_estado_global.setText(f"Analizando: {self.analysis_path}")
        self.registrar_log(
            f"Experimento abierto en modo análisis: {self.analysis_path} "
            f"({self.analysis_time.size:,} muestras)"
        )

    def _al_avanzar_carga_csv(self, porcentaje: int) -> None:
        if self.csv_load_worker is not None:
            self.etiqueta_estado_global.setText(f"Cargando CSV... {porcentaje} %")

    def _terminar_carga_fallida(self, estado: str) -> None:
        self.csv_load_worker = None
        self.boton_abrir_experimento.setText("Abrir Experimento")
        self.actualizar_estado_botones()
        self.etiqueta_estado_global.setText(estado)

    def _al_fallar_carga_csv(self, mensaje: str) -> None:
        self._terminar_carga_fallida("No se pudo abrir el CSV")
        QMessageBox.critical(self, "No se pudo abrir el experimento", mensaje)

    def _al_cancelar_carga_csv(self) -> None:
        self._terminar_carga_fallida("Carga del CSV cancelada")

    def cerrar_experimento(self) -> None:
        self.analysis_time = np.empty(0)
        self.analysis_data = {}
        self.analysis_fs = None
        self.analysis_path = None
        self.analysis_ratio_applied = None
        self._cambiar_modo_analisis(False)
        self.registrar_log("Experimento cerrado; regreso al modo vivo.")

    def _cambiar_modo_analisis(self, activo: bool) -> None:
        self.analysis_mode = activo
        self.label_modo_analisis.setVisible(activo)
        self.boton_abrir_experimento.setText(
            "Cerrar Experimento / Volver a Modo Vivo" if activo else "Abrir Experimento"
        )
        for indice in (0, 3, 5):
            self.pestanias.setTabEnabled(indice, not activo)
        if activo:
            self._actualizar_series_grafica_analisis()
        else:
            self._actualizar_series_grafica_vivo()
        self.pestanias.setCurrentIndex(1)
        self.actualizar_etiquetas_canal_monitoreado_ui()

    def _reiniciar_series(self, state: dict, ids: list[str], labels: dict[str, str]) -> None:
        state["ids"], state["labels"] = ids, labels
        state["times"] = []
        state["data"] = {sid: [] for sid in ids}
        modo = "raw" if state["is_ratio"] else state["mode"].currentData()
        state["series_modes"] = dict.fromkeys(ids, modo)
        self._crear_casillas(state)
        self._actualizar_texto_ventana_grafica(state)
        self._reconstruir_plots(state)

    def _actualizar_series_grafica_analisis(self) -> None:
        nombres = list(self.analysis_data)
        for combo, preferido, alterno in (
            (self.combo_analysis_num, self.ratio_canal_num, 0),
            (self.combo_analysis_den, self.ratio_canal_den, min(1, len(nombres) - 1)),
        ):
            combo.clear()
            for sid in nombres:
                combo.addItem(sid, sid)
            combo.setCurrentIndex(nombres.index(preferido) if preferido in nombres else alterno)
        self.combo_analysis_phase.setCurrentIndex(
            self.combo_analysis_phase.findData(self.ratio_canal_desfase_180)
        )
        self.spin_analysis_ratio_window.setValue(self.ratio_ventana_muestras)
        self.combo_analysis_smoothing.setCurrentIndex(
            self.combo_analysis_smoothing.findData("Centrada")
        )
        self.graph_states["ratio"]["ratio_csv_button"].setEnabled(len(nombres) >= 2)
        self.analysis_ratio_applied = self._leer_configuracion_ratio_csv_controles()

        etiquetas = {}
        for sid in nombres:
            canal = self.obtener_canal_por_nombre(sid)
            etiquetas[sid] = canal.etiqueta if canal is not None else sid
        crudo, ratio = self.graph_states["raw"], self.graph_states["ratio"]
        crudo["selected"] = set(nombres)
        crudo["smoothing"].setCurrentIndex(crudo["smoothing"].findData("centered"))
        self._reiniciar_series(crudo, nombres, etiquetas)
        ratio["selected"] = {"direct_raw", "comp_raw"}
        self._reiniciar_series(ratio, list(ETIQUETAS_RATIO), dict(ETIQUETAS_RATIO))

    def _actualizar_series_grafica_vivo(self) -> None:
        crudo, ratio = self.graph_states["raw"], self.graph_states["ratio"]
        canales = self.canales_habilitados()
        ids = [canal.nombre for canal in canales]
        # Se respeta la selección previa y se muestran los canales recién habilitados.
        crudo["selected"] = (crudo["selected"] & set(ids)) | (set(ids) - set(crudo["ids"]))
        self._reiniciar_series(crudo, ids, {c.nombre: c.etiqueta for c in canales})
        self._reiniciar_series(ratio, list(ETIQUETAS_RATIO), dict(ETIQUETAS_RATIO))
