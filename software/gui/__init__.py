"""Interfaz gráfica de adquisición y análisis para la NI USB-6210."""

import os

# El entorno puede conservar PyQt5 de versiones previas; se fija el enlace a usar.
os.environ.setdefault("PYQTGRAPH_QT_LIB", "PySide6")
