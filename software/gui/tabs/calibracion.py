"""Pestaña 4: calibración contra una medida patrón."""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from software.gui.models import ganancia_ina114

COLUMNAS_TABLA = [
    "Pto #",
    "Carga Patrón",
    "Unidad",
    "V prom. (V)",
    "Vin (mV)",
    "Rg (Ω)",
    "Ganancia G",
]
COLUMNAS_CSV = [
    "Pto_Num",
    "Carga_Patron",
    "Unidad",
    "V_Promedio_V",
    "Vin_Puente_mV",
    "Rg_Ohmios",
    "Ganancia_G",
]
ECUACION_VACIA = "Ecuación: Carga = (---) · V_medido + (---)  |  R² = ---"


class CalibracionMixin:
    """Captura de puntos, regresión lineal y guardado en la sesión."""

    def crear_pestania_calibracion_patron(self) -> QWidget:
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(6, 6, 6, 6)

        divisor = QSplitter(Qt.Horizontal)

        panel_izq = QWidget()
        layout_izq = QVBoxLayout(panel_izq)
        layout_izq.setContentsMargins(0, 0, 0, 0)
        layout_izq.setSpacing(6)

        grupo_reg = QGroupBox("Registro de Puntos de Calibración contra Medida Patrón")
        layout_reg = QVBoxLayout(grupo_reg)

        fila_patron = QHBoxLayout()
        fila_patron.addWidget(QLabel("Carga Patrón en Prensa:"))

        self.spin_presion_patron = QDoubleSpinBox()
        self.spin_presion_patron.setRange(-500.0, 50000.0)
        self.spin_presion_patron.setValue(0.0)
        self.spin_presion_patron.setDecimals(2)
        fila_patron.addWidget(self.spin_presion_patron)

        self.combo_unidad_patron = QComboBox()
        self.combo_unidad_patron.addItems(["Ton", "bar", "psi", "kN", "kg/cm²"])
        self.combo_unidad_patron.currentIndexChanged.connect(self.al_cambiar_unidad_patron)
        fila_patron.addWidget(self.combo_unidad_patron)

        self.boton_capturar_punto_patron = QPushButton('📥 Capturar Punto con Valor Actual')
        self.boton_capturar_punto_patron.setStyleSheet("background-color: #1e90ff; color: white; font-weight: bold;")
        self.boton_capturar_punto_patron.clicked.connect(self.capturar_punto_calibracion)
        fila_patron.addWidget(self.boton_capturar_punto_patron)

        layout_reg.addLayout(fila_patron)

        self.tabla_calibracion_patron = QTableWidget()
        self.tabla_calibracion_patron.setColumnCount(7)
        self.tabla_calibracion_patron.setHorizontalHeaderLabels(COLUMNAS_TABLA)
        self.tabla_calibracion_patron.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tabla_calibracion_patron.setAlternatingRowColors(True)
        layout_reg.addWidget(self.tabla_calibracion_patron)

        acciones_reg = QHBoxLayout()
        self.boton_calcular_regresion = QPushButton("📐 Calcular Regresión Lineal (y = m·x + b)")
        self.boton_calcular_regresion.setStyleSheet("background-color: #8e44ad; color: white; font-weight: bold;")
        self.boton_calcular_regresion.clicked.connect(self.calcular_regresion_lineal)
        acciones_reg.addWidget(self.boton_calcular_regresion)

        self.boton_guardar_calibracion_sesion = QPushButton("💾 Guardar Calibración en Sesión")
        self.boton_guardar_calibracion_sesion.setStyleSheet("background-color: #27ae60; color: white; font-weight: bold;")
        self.boton_guardar_calibracion_sesion.clicked.connect(self.guardar_calibracion_patron_sesion)
        acciones_reg.addWidget(self.boton_guardar_calibracion_sesion)

        self.boton_limpiar_tabla_patron = QPushButton('🗑 Limpiar Tabla')
        self.boton_limpiar_tabla_patron.clicked.connect(self.limpiar_tabla_patron)
        acciones_reg.addWidget(self.boton_limpiar_tabla_patron)

        layout_reg.addLayout(acciones_reg)

        self.label_resultado_ecuacion = QLabel(ECUACION_VACIA)
        self.label_resultado_ecuacion.setStyleSheet(
            "font-size: 13px; font-weight: bold; color: #f1c40f; padding: 6px; "
            "background-color: #1e272e; border-radius: 4px;"
        )
        layout_reg.addWidget(self.label_resultado_ecuacion)

        layout_izq.addWidget(grupo_reg)

        panel_der = QWidget()
        layout_der = QVBoxLayout(panel_der)
        layout_der.setContentsMargins(0, 0, 0, 0)

        self.grafico_calibracion_xy = pg.PlotWidget()
        self.grafico_calibracion_xy.setTitle(
            "<span style='color: #f1c40f; font-size: 13px; font-weight: bold;'>Curva de Calibración: Carga Patrón vs. Voltaje Promedio</span>"
        )
        self.grafico_calibracion_xy.setLabel("bottom", "Voltaje Promedio Medido", units="V")
        self.grafico_calibracion_xy.setLabel("left", "Carga Patrón", units="Ton")
        self.grafico_calibracion_xy.showGrid(x=True, y=True, alpha=0.3)
        self.grafico_calibracion_xy.addLegend(offset=(10, 10))

        self.curva_puntos_patron = pg.ScatterPlotItem(
            size=10, pen=pg.mkPen(None), brush=pg.mkBrush(255, 215, 0, 230), symbol="o", name="Puntos Medidos"
        )
        self.grafico_calibracion_xy.addItem(self.curva_puntos_patron)

        self.curva_linea_ajuste = self.grafico_calibracion_xy.plot(
            [], [], pen=pg.mkPen(color="#00ffff", width=2, style=Qt.DashLine), name="Recta de Calibración"
        )
        layout_der.addWidget(self.grafico_calibracion_xy)

        divisor.addWidget(panel_izq)
        divisor.addWidget(panel_der)
        divisor.setStretchFactor(0, 5)
        divisor.setStretchFactor(1, 5)

        layout.addWidget(divisor)
        return widget

    def capturar_punto_calibracion(self) -> None:
        canal = self.obtener_canal_monitoreado()
        if canal is None or self.ultimo_voltaje_monitoreado is None:
            QMessageBox.warning(
                self, "Sin Medición", "Debe tener un canal activo y adquiriendo datos."
            )
            return
        voltaje = self.ultimo_voltaje_monitoreado
        ganancia = ganancia_ina114(self.rg_ohmios)
        unidad = self.combo_unidad_patron.currentText()
        fila = self.tabla_calibracion_patron.rowCount()
        valores = (
            str(fila + 1),
            f"{self.spin_presion_patron.value():.3f}",
            unidad,
            f"{voltaje:.6f}",
            f"{voltaje / ganancia * 1000.0:.4f}",
            f"{self.rg_ohmios:.1f}",
            f"{ganancia:.2f}",
        )
        self.tabla_calibracion_patron.insertRow(fila)
        for columna, valor in enumerate(valores):
            self.tabla_calibracion_patron.setItem(fila, columna, QTableWidgetItem(valor))
        self.registrar_log(
            f"Punto calibración [{canal.nombre}]: {valores[1]} {unidad} -> {voltaje:.6f} V"
        )
        self.actualizar_grafico_xy_patron()

    def limpiar_tabla_patron(self) -> None:
        self.tabla_calibracion_patron.setRowCount(0)
        self.curva_puntos_patron.setData([])
        self.curva_linea_ajuste.setData([], [])
        self.label_resultado_ecuacion.setText(ECUACION_VACIA)

    def al_cambiar_unidad_patron(self) -> None:
        self.grafico_calibracion_xy.setLabel(
            "left", "Carga Patrón", units=self.combo_unidad_patron.currentText()
        )

    def _puntos_patron(self) -> tuple[np.ndarray, np.ndarray]:
        """Voltajes y cargas de las filas numéricas (la tabla es editable)."""
        puntos = []
        for fila in range(self.tabla_calibracion_patron.rowCount()):
            try:
                puntos.append(
                    [
                        float(self.tabla_calibracion_patron.item(fila, columna).text())
                        for columna in (3, 1)
                    ]
                )
            except (AttributeError, ValueError):
                continue
        voltajes, cargas = np.array(puntos, dtype=np.float64).reshape(-1, 2).T
        return voltajes, cargas

    def actualizar_grafico_xy_patron(self) -> None:
        voltajes, cargas = self._puntos_patron()
        self.curva_puntos_patron.setData(x=voltajes, y=cargas)

    def calcular_regresion_lineal(self) -> None:
        voltajes, cargas = self._puntos_patron()
        unidades = {
            self.tabla_calibracion_patron.item(fila, 2).text()
            for fila in range(self.tabla_calibracion_patron.rowCount())
        }
        if len(unidades) > 1:
            QMessageBox.warning(
                self, "Unidades mezcladas", "Todos los puntos deben usar la misma unidad."
            )
            return
        if voltajes.size < 2 or np.ptp(voltajes) == 0:
            QMessageBox.warning(
                self,
                "Puntos Insuficientes",
                "Registre al menos 2 puntos con voltajes distintos para la regresión.",
            )
            return
        pendiente, intercepto = np.polyfit(voltajes, cargas, 1)
        residuos = cargas - (pendiente * voltajes + intercepto)
        total = float(np.sum((cargas - cargas.mean()) ** 2))
        r2 = 1.0 - float(np.sum(residuos**2)) / total if total > 0 else 1.0
        unidad = unidades.pop()
        signo = "+" if intercepto >= 0 else "-"
        self.label_resultado_ecuacion.setText(
            f"Carga [{unidad}] = {pendiente:.4f} · V {signo} {abs(intercepto):.4f}  |  "
            f"Sensibilidad: {pendiente:.4f} {unidad}/V  |  R² = {r2:.5f}"
        )
        eje = np.array([voltajes.min(), voltajes.max()])
        self.curva_linea_ajuste.setData(eje, pendiente * eje + intercepto)
        self.actualizar_grafico_xy_patron()
        self.registrar_log(
            f"Regresión: m={pendiente:.4f} {unidad}/V, b={intercepto:.4f}, R²={r2:.5f}"
        )

    def guardar_calibracion_patron_sesion(self) -> None:
        """Guarda los puntos y la recta en la sesión, creándola si hace falta."""
        tabla = self.tabla_calibracion_patron
        if tabla.rowCount() == 0:
            QMessageBox.warning(
                self, "Sin Puntos", "No hay puntos de calibración en la tabla para guardar."
            )
            return
        ahora = datetime.now()
        creadas: list[Path] = []
        try:
            creadas = self._asegurar_sesion_materializada()
            ruta = (
                Path(self.carpeta_sesion_actual)
                / f"calibracion_patron_{ahora:%Y%m%d_%H%M%S}.csv"
            )
            with open(ruta, "w", newline="", encoding="utf-8") as archivo:
                escritor = csv.writer(archivo)
                escritor.writerow(["# CALIBRACION DE SENSOR CONTRA MANOMETRO PATRON"])
                escritor.writerow(["# ID_Sesion", self.id_sesion_actual])
                escritor.writerow(["# Nombre_Sesion", self.nombre_sesion_actual])
                escritor.writerow(["# Fecha_Hora", ahora.isoformat()])
                escritor.writerow(
                    ["# Ecuacion_Ajuste", self.label_resultado_ecuacion.text()]
                )
                escritor.writerow([])
                escritor.writerow(COLUMNAS_CSV)
                for fila in range(tabla.rowCount()):
                    celdas = (tabla.item(fila, c) for c in range(tabla.columnCount()))
                    escritor.writerow([celda.text() if celda else "" for celda in celdas])
        except OSError as error:
            self._revertir_materializacion(creadas)
            QMessageBox.critical(
                self, "Error al Guardar", f"No se pudo guardar la calibración:\n{error}"
            )
            return
        self._anexar_a_manifiesto(f"• Calibración contra patrón: {ruta.name}")
        self.registrar_log(f"Calibración contra patrón guardada: {ruta.name}")
        QMessageBox.information(
            self,
            "Calibración Guardada en Sesión",
            f"Se guardaron {tabla.rowCount()} puntos de calibración en:\n\n{ruta}",
        )
