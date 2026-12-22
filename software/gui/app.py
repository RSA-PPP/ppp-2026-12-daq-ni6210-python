"""Punto de entrada de la aplicación."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from software.gui.main_window import VentanaPrincipal


def crear_aplicacion() -> QApplication:
    """Aplicación en tema oscuro: los colores de lecturas y avisos se eligieron para él."""
    aplicacion = QApplication.instance() or QApplication(sys.argv)
    aplicacion.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    return aplicacion


def main() -> int:
    aplicacion = crear_aplicacion()
    ventana = VentanaPrincipal()
    ventana.show()
    ventana.reanudar_monitoreo()
    return aplicacion.exec()
