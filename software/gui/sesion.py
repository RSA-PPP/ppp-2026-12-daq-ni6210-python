"""Sesiones de trabajo diferidas: la carpeta nace al grabar o guardar."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from software.gui.models import ganancia_ina114

TEXTO_SIN_SESION = "Sin sesión activa (se crea al grabar o guardar)"
NOMBRE_MANIFIESTO = "manifiesto_sesion.txt"


class SesionMixin:
    """Panel de sesión y ciclo de vida de su carpeta y manifiesto."""

    def _inicializar_sesion(self, carpeta_base: str | Path) -> None:
        self.carpeta_base_secuencias = str(carpeta_base)
        self._olvidar_sesion()

    def _olvidar_sesion(self, nombre: str = "Calibracion") -> None:
        """Deja una sesión pendiente con ``nombre``, sin tocar el disco."""
        self.nombre_sesion_actual = nombre
        self.id_sesion_actual = ""
        self.carpeta_sesion_actual = ""
        self.sesion_materializada = False

    def crear_panel_sesion(self) -> QGroupBox:
        grupo = QGroupBox("Sesión de Calibración")
        layout = QVBoxLayout(grupo)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(3)
        fila_info = QHBoxLayout()
        fila_info.addWidget(QLabel("📁 Carpeta de Sesión:"))
        self.label_sesion_activa = QLabel()
        self.label_sesion_activa.setStyleSheet(
            "font-weight: bold; color: #00f2fe; padding: 4px 10px; background-color: #0b192c; "
            "border: 1px solid #1f6feb; border-radius: 4px; font-family: Consolas, monospace;"
        )
        self.label_sesion_activa.setMinimumWidth(0)
        self.label_sesion_activa.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        fila_info.addWidget(self.label_sesion_activa, stretch=1)
        layout.addLayout(fila_info)

        self.boton_nueva_sesion = QPushButton("➕ Nueva Sesión...")
        self.boton_nueva_sesion.setStyleSheet(
            "background-color: #1f6feb; color: white; font-weight: bold; padding: 4px 10px;"
        )
        self.boton_nueva_sesion.clicked.connect(self.solicitar_nueva_sesion_ui)
        self.boton_cerrar_sesion = QPushButton("Cerrar sesión")
        self.boton_cerrar_sesion.setToolTip(
            "Termina la sesión actual. Los archivos guardados permanecen en el disco."
        )
        self.boton_cerrar_sesion.setStyleSheet("padding: 4px 10px; font-weight: bold;")
        self.boton_cerrar_sesion.clicked.connect(self.cerrar_sesion)
        self.boton_abrir_experimento = QPushButton("Abrir Experimento")
        self.boton_abrir_experimento.setStyleSheet(
            "background-color: #7c3aed; color: white; font-weight: bold; padding: 4px 10px;"
        )
        self.boton_abrir_experimento.clicked.connect(lambda: self.abrir_experimento())
        self.boton_abrir_carpeta_sesion = QPushButton("📂 Abrir Carpeta de Sesión")
        self.boton_abrir_carpeta_sesion.setStyleSheet("padding: 4px 10px; font-weight: bold;")
        self.boton_abrir_carpeta_sesion.clicked.connect(self.abrir_carpeta_sesion_actual)
        self.boton_abrir_todas_sesiones = QPushButton("🗂️ Todas las Sesiones")
        self.boton_abrir_todas_sesiones.setStyleSheet("padding: 4px 8px;")
        self.boton_abrir_todas_sesiones.clicked.connect(self.abrir_carpeta_raiz_sesiones)
        fila_botones = QHBoxLayout()
        for boton in (
            self.boton_nueva_sesion,
            self.boton_cerrar_sesion,
            self.boton_abrir_experimento,
            self.boton_abrir_carpeta_sesion,
            self.boton_abrir_todas_sesiones,
        ):
            fila_botones.addWidget(boton)
        fila_botones.addStretch(1)
        layout.addLayout(fila_botones)
        return grupo

    def _actualizar_panel_sesion(self) -> None:
        if self.sesion_materializada:
            texto = f"{self.id_sesion_actual}  [{self.nombre_sesion_actual}]"
        elif self.nombre_sesion_actual != "Calibracion":
            texto = f"{TEXTO_SIN_SESION}  [{self.nombre_sesion_actual}]"
        else:
            texto = TEXTO_SIN_SESION
        self.label_sesion_activa.setText(texto)
        self.label_sesion_activa.setToolTip(self.carpeta_sesion_actual or texto)
        self.line_carpeta_secuencias.setText(
            self.carpeta_sesion_actual or self.carpeta_base_secuencias
        )
        self.boton_cerrar_sesion.setEnabled(
            self.sesion_materializada and not self.secuencia_activa
        )

    # ------------------------------------------------------------- ciclo de vida

    def _asegurar_sesion_materializada(self) -> list[Path]:
        """Crea carpeta y manifiesto si la sesión sigue pendiente.

        Devuelve las carpetas recién creadas para poder deshacerlas con
        :meth:`_revertir_materializacion` si falla el primer guardado.
        """
        if self.sesion_materializada:
            return []
        ahora = datetime.now()
        etiqueta = "".join(
            c for c in self.nombre_sesion_actual if c.isalnum() or c in "_-"
        )
        base = Path(self.carpeta_base_secuencias)
        identificador = f"sesion_{ahora:%Y%m%d_%H%M%S}_{etiqueta or 'Calibracion'}"
        carpeta = base / identificador
        intento = 2
        while carpeta.exists():
            carpeta = base / f"{identificador}_{intento}"
            intento += 1
        creadas = [
            ruta for ruta in (carpeta, base, *base.parents) if not ruta.exists()
        ]
        carpeta.mkdir(parents=True)
        self.id_sesion_actual = carpeta.name
        self.carpeta_sesion_actual = str(carpeta)
        try:
            self._escribir_manifiesto_inicial(ahora)
        except OSError:
            self._revertir_materializacion(creadas)
            raise
        self.sesion_materializada = True
        self._actualizar_panel_sesion()
        self.registrar_log(f"Sesión creada: {self.id_sesion_actual}")
        return creadas

    def _revertir_materializacion(self, creadas: list[Path]) -> None:
        """Elimina lo que creó una materialización fallida; nunca otros archivos."""
        if not creadas:
            return
        (Path(self.carpeta_sesion_actual) / NOMBRE_MANIFIESTO).unlink(missing_ok=True)
        for carpeta in creadas:
            try:
                carpeta.rmdir()  # falla si no está vacía
            except OSError:
                break
        self._olvidar_sesion(self.nombre_sesion_actual)
        self._actualizar_panel_sesion()

    def solicitar_nueva_sesion_ui(self) -> None:
        if self.secuencia_activa:
            QMessageBox.warning(
                self,
                "Captura en marcha",
                "Detenga la grabación antes de abrir una nueva sesión.",
            )
            return
        nombre, aceptado = QInputDialog.getText(
            self,
            "Nueva Sesión de Ensayos / Calibración",
            "Nombre de la nueva sesión (ej.: Jornada_Manana, Lote_ValvulaA).\n"
            "La carpeta se creará al grabar o guardar por primera vez:",
            text=f"Calibracion_{datetime.now():%H%M}",
        )
        if aceptado and nombre.strip():
            self.iniciar_nueva_sesion(nombre.strip())

    def iniciar_nueva_sesion(self, nombre: str) -> None:
        self._olvidar_sesion(nombre)
        self._actualizar_panel_sesion()
        self.registrar_log(f"Nueva sesión pendiente: {nombre} (sin carpeta todavía)")

    def cerrar_sesion(self) -> None:
        if not self.sesion_materializada or self.secuencia_activa:
            return
        cerrada = self.id_sesion_actual
        self._olvidar_sesion()
        self._actualizar_panel_sesion()
        self.registrar_log(f"Sesión cerrada: {cerrada}. Sus archivos se conservan.")

    # ------------------------------------------------------------------ carpetas

    def abrir_carpeta_sesion_actual(self) -> None:
        if self.sesion_materializada and os.path.isdir(self.carpeta_sesion_actual):
            os.startfile(self.carpeta_sesion_actual)
            return
        QMessageBox.information(
            self,
            "Sin carpeta de sesión",
            "La sesión todavía no tiene carpeta: se crea al grabar o guardar.\n"
            "Se abrirá la carpeta base de sesiones.",
        )
        self.abrir_carpeta_raiz_sesiones()

    def abrir_carpeta_raiz_sesiones(self) -> None:
        if os.path.isdir(self.carpeta_base_secuencias):
            os.startfile(self.carpeta_base_secuencias)
        else:
            self.registrar_log(
                f"La carpeta base aún no existe: {self.carpeta_base_secuencias}"
            )
            self.etiqueta_estado_global.setText(
                "La carpeta base se creará con la primera grabación."
            )

    # ---------------------------------------------------------------- manifiesto

    def _escribir_manifiesto_inicial(self, apertura: datetime) -> None:
        regla, guion = "=" * 80, "-" * 80
        lineas = [
            regla,
            "MANIFIESTO DE SESIÓN DE CALIBRACIÓN — PRENSA 100 TONELADAS",
            regla,
            f"ID de Sesión:              {self.id_sesion_actual}",
            f"Etiqueta / Descripción:    {self.nombre_sesion_actual}",
            f"Fecha y Hora de Apertura:  {apertura:%Y-%m-%d %H:%M:%S}",
            f"Directorio de Almacenaje:  {self.carpeta_sesion_actual}",
            guion,
            "CONFIGURACIÓN AL CREAR LA SESIÓN:",
            "  • Hardware DAQ:          National Instruments NI-USB-6210 (16 bits)",
            *(
                f"  • {canal.nombre:<5} {canal.modo_terminal:<4} ±{canal.rango_voltaje:g} V  "
                f"{canal.etiqueta} ({canal.pines})"
                for canal in self.canales_habilitados()
            ),
            f"  • Tensión Excitación:    Vexc = {self.v_excitacion_puente:.3f} V",
            f"  • INA114AP:              Rg = {self.rg_ohmios:.1f} Ω "
            f"(G nominal = {ganancia_ina114(self.rg_ohmios):.2f})",
            f"  • Sensibilidad nominal:  {self.sensibilidad_nominal_ton_v:.4f} Ton/V "
            "(referencia de diseño, no calibrada)",
            f"  • Frecuencia Fs:         {self.frecuencia_muestreo_fs} Hz",
            regla,
            "REGISTRO CRONOLÓGICO DE ENSAYOS Y ARCHIVOS DE ESTA SESIÓN:",
            guion,
        ]
        ruta = Path(self.carpeta_sesion_actual) / NOMBRE_MANIFIESTO
        ruta.write_text("\n".join(lineas) + "\n", encoding="utf-8")

    def _anexar_a_manifiesto(self, linea: str) -> None:
        """Añade una línea al manifiesto; nunca recrea la carpeta de sesión."""
        if not self.sesion_materializada:
            return
        ruta = Path(self.carpeta_sesion_actual) / NOMBRE_MANIFIESTO
        try:
            with open(ruta, "a", encoding="utf-8") as archivo:
                archivo.write(linea + "\n")
        except OSError as error:
            self.registrar_log(f"No se pudo actualizar el manifiesto: {error}")

    def registrar_secuencia_en_manifiesto(
        self, sec_id: int, muestras: int, duracion: float, archivo: str, v_medio: float
    ) -> None:
        self._anexar_a_manifiesto(
            f"• Ensayo #{sec_id:03d} | Hora: {datetime.now():%H:%M:%S} | "
            f"Duración: {duracion:.1f} s | V_medio: {v_medio:+.4f} V\n"
            f"    └── {archivo} ({muestras} muestras a {self.frecuencia_muestreo_fs} Hz)"
        )
