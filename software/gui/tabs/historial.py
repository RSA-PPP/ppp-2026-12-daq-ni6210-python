"""Pestaña 5: historial de sesiones y registro de eventos."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QMessageBox,
    QPushButton,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from software.gui.workers import HistorialCsvWorker

COLUMNAS = [
    "ID",
    "Sesión",
    "Fecha / Hora",
    "Tipo",
    "Formato",
    "Muestras (Fs)",
    "Duración (s)",
    "Voltaje Medio (V)",
    "Archivo CSV",
]
FORMATO_COMPATIBLE = "Compatible"
FORMATO_HEREDADO = "Heredado (solo consulta)"


class CeldaHolgada(QStyledItemDelegate):
    """El estilo de Windows 11 recorta el texto si la columna mide justo su contenido."""

    def sizeHint(self, opcion, indice):
        tamano = super().sizeHint(opcion, indice)
        tamano.setWidth(tamano.width() + 14)
        return tamano


class HistorialMixin:
    """Tabla de CSV guardados y bitácora de la aplicación."""

    def crear_pestania_historial(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)
        barra = QHBoxLayout()
        self.boton_abrir_carpeta_secuencias = QPushButton("Abrir Carpeta de Sesión Actual")
        self.boton_abrir_carpeta_secuencias.clicked.connect(self.abrir_carpeta_sesion_actual)
        self.boton_abrir_raiz_hist = QPushButton("Ver Raíz de Sesiones")
        self.boton_abrir_raiz_hist.clicked.connect(self.abrir_carpeta_raiz_sesiones)
        self.boton_nueva_sesion_hist = QPushButton("Nueva Sesión...")
        self.boton_nueva_sesion_hist.clicked.connect(self.solicitar_nueva_sesion_ui)
        self.boton_actualizar_historial = QPushButton("Actualizar Lista")
        self.boton_actualizar_historial.clicked.connect(self.cargar_historial_guardado)
        self.boton_analizar_historial = QPushButton("Abrir en Modo Análisis")
        self.boton_analizar_historial.clicked.connect(self.abrir_fila_historial_seleccionada)
        for boton in (
            self.boton_abrir_carpeta_secuencias,
            self.boton_abrir_raiz_hist,
            self.boton_nueva_sesion_hist,
            self.boton_actualizar_historial,
            self.boton_analizar_historial,
        ):
            barra.addWidget(boton)
        barra.addStretch(1)
        layout.addLayout(barra)

        tabla = QTableWidget(0, len(COLUMNAS))
        tabla.setHorizontalHeaderLabels(COLUMNAS)
        cabecera = tabla.horizontalHeader()
        cabecera.setSectionResizeMode(QHeaderView.ResizeToContents)
        tabla.setItemDelegate(CeldaHolgada(tabla))
        cabecera.setStretchLastSection(True)
        tabla.setAlternatingRowColors(True)
        tabla.setEditTriggers(QTableWidget.NoEditTriggers)
        tabla.setSelectionBehavior(QTableWidget.SelectRows)
        tabla.cellDoubleClicked.connect(lambda fila, _columna: self.abrir_fila_historial(fila))
        self.tabla_historial_secuencias = tabla
        layout.addWidget(tabla)

        grupo_log = QGroupBox("Registro de Eventos y Auditoría")
        log_layout = QVBoxLayout(grupo_log)
        self.caja_log = QTextEdit()
        self.caja_log.setReadOnly(True)
        self.caja_log.setStyleSheet(
            "background-color: #101014; color: #a9b1d6; "
            "font-family: Consolas, monospace; font-size: 11px;"
        )
        log_layout.addWidget(self.caja_log)
        layout.addWidget(grupo_log)
        return widget

    def cargar_historial_guardado(self) -> None:
        if self.historial_worker is not None:
            return
        self.historial_worker = HistorialCsvWorker(self.carpeta_base_secuencias, self)
        self.historial_worker.cargado.connect(self._al_cargar_historial_guardado)
        self.historial_worker.finished.connect(self.historial_worker.deleteLater)
        self.historial_worker.start()

    def _al_cargar_historial_guardado(self, registros: list) -> None:
        self.historial_worker = None
        self.tabla_historial_secuencias.setRowCount(0)
        for registro in registros:
            self._agregar_fila_historial(registro)

    def _agregar_fila_historial(self, registro: dict, posicion: int | None = None) -> None:
        tabla = self.tabla_historial_secuencias
        fila = tabla.rowCount() if posicion is None else posicion
        tabla.insertRow(fila)
        medio = registro.get("mean")
        compatible = registro["compatible"]
        valores = (
            f"#{registro['id']}",
            registro["session"],
            registro["date"],
            registro["type"],
            FORMATO_COMPATIBLE if compatible else FORMATO_HEREDADO,
            "—" if registro["samples"] is None else f"{registro['samples']:,}",
            "—" if registro["duration"] is None else f"{registro['duration']:.2f}",
            "—" if medio is None else f"{medio:+.6f}",
            registro["file"],
        )
        for columna, valor in enumerate(valores):
            celda = QTableWidgetItem(str(valor))
            celda.setData(Qt.UserRole, registro["path"])
            if not compatible:
                celda.setForeground(QColor("#ff9f43"))
                celda.setToolTip(
                    "Formato heredado (por ejemplo, promedios de 0.1 s): "
                    "se lista, pero no se puede abrir en modo análisis."
                )
            tabla.setItem(fila, columna, celda)

    def agregar_secuencia_al_historial(
        self, sec_id: int, muestras: int, duracion: float, ruta: str, v_medio: float
    ) -> None:
        self._agregar_fila_historial(
            {
                "id": f"{sec_id:03d}",
                "session": self.id_sesion_actual,
                "date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "type": "CapturaCSV",
                "compatible": True,
                "samples": muestras,
                "duration": duracion,
                "mean": v_medio,
                "file": Path(ruta).name,
                "path": ruta,
            },
            posicion=0,
        )

    def abrir_fila_historial_seleccionada(self) -> None:
        self.abrir_fila_historial(self.tabla_historial_secuencias.currentRow())

    def abrir_fila_historial(self, fila: int) -> None:
        tabla = self.tabla_historial_secuencias
        if not 0 <= fila < tabla.rowCount():
            return
        ruta = tabla.item(fila, 0).data(Qt.UserRole)
        if tabla.item(fila, 4).text() == FORMATO_HEREDADO:
            QMessageBox.information(
                self,
                "Formato heredado",
                "Este CSV usa un formato anterior y no contiene las muestras crudas que "
                f"necesita el modo análisis:\n{ruta}",
            )
        elif not os.path.isfile(ruta):
            QMessageBox.warning(
                self, "CSV no encontrado", f"No se encontró el CSV seleccionado:\n{ruta}"
            )
        elif self.analysis_mode:
            self.cerrar_experimento()
            self.abrir_experimento(ruta)
        else:
            self.abrir_experimento(ruta)

    def registrar_log(self, mensaje: str) -> None:
        self.caja_log.append(f"[{datetime.now():%H:%M:%S.%f}"[:-3] + f"] {mensaje}")
