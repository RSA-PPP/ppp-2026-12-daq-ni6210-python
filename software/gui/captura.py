"""Monitoreo libre y grabación continua en CSV."""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

import numpy as np
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QMessageBox

from software.daq_core.ratiometria import series_ratiometricas
from software.daq_core.session_io import EscritorCsvSesion, validar_tasa_agregada
from software.gui import workers
from software.gui.models import ganancia_ina114

# Mayor que el timeout de lectura USB (10 s): el hilo siempre alcanza a salir.
ESPERA_DETENCION_MS = 12_000


class CapturaMixin:
    """Arranque, detención segura y reparto de bloques a la interfaz."""

    def _usar_simulacion(self) -> bool:
        return self.check_modo_simulacion.isChecked() or not workers.HAY_NIDAQMX

    def obtener_intervalo_monitoreo_ms(self) -> int:
        return max(50, int(self.tiempo_ventana_osciloscopio * 1000))

    def reanudar_monitoreo(self) -> None:
        self.temporizador_monitoreo.start(self.obtener_intervalo_monitoreo_ms())

    # -------------------------------------------------------------------- inicio

    def _motivo_para_no_iniciar(self) -> tuple[str, str] | None:
        activos = self.canales_habilitados()
        if self.analysis_mode or self.csv_load_worker is not None:
            return "Modo Análisis", "Cierre el experimento antes de iniciar una captura."
        if self.secuencia_activa:
            return "Captura activa", "Detenga la grabación actual antes de iniciar otra."
        if self.hay_cambios_sin_guardar():
            return (
                "Cambios sin guardar",
                "Guarde o revierta los cambios de canales en la Pestaña 6 antes de "
                "iniciar la captura.",
            )
        if not activos:
            return "Sin canales activos", "Habilite al menos un canal para grabar."
        try:
            validar_tasa_agregada(self.frecuencia_muestreo_fs, len(activos))
        except ValueError as error:
            return "Límite de la tarjeta", str(error)
        return None

    def _metadatos_captura(self, sec_id: int, etiqueta: str) -> list[tuple[str, object]]:
        canales = self.canales_habilitados()
        return [
            ("ID_Sesion", self.id_sesion_actual),
            ("ID_Secuencia", sec_id),
            ("Tipo_Ensayo", "CapturaCSV"),
            ("Etiqueta_Grabacion", etiqueta),
            ("Fecha_Hora_Inicio", datetime.now().isoformat()),
            ("Tarjeta_DAQ", "Simulacion" if self._usar_simulacion() else "NI-USB-6210"),
            ("Frecuencia_Muestreo_Fs_Hz", self.frecuencia_muestreo_fs),
            ("Rg_Ohmios", self.rg_ohmios),
            ("Ganancia_INA114", ganancia_ina114(self.rg_ohmios)),
            ("V_excitacion_puente_V", self.v_excitacion_puente),
            ("Sensibilidad_Nominal_Ton_V", self.sensibilidad_nominal_ton_v),
            (
                "Canales_Configurados",
                "; ".join(f"{c.nombre}({c.modo_terminal})" for c in canales),
            ),
            ("Nota_Voltajes_Crudos", "Lectura ADC directa; no filtrada ni promediada"),
        ]

    def iniciar_secuencia(self) -> bool:
        motivo = self._motivo_para_no_iniciar()
        if motivo is not None:
            QMessageBox.warning(self, *motivo)
            return False

        canales = self.canales_habilitados()
        principal = self.obtener_canal_monitoreado() or canales[0]
        etiqueta = self.combo_etiqueta_grabacion_p1.currentText().strip() or "CERO"
        sec_id = self.id_secuencia_actual + 1
        en_archivo = "".join(c if c.isalnum() or c in "_-" else "_" for c in etiqueta)[:32]
        nombre = f"experimento_{en_archivo}_{sec_id:03d}_{datetime.now():%Y%m%d_%H%M%S}.csv"

        creadas: list[Path] = []
        try:
            creadas = self._asegurar_sesion_materializada()
            escritor = EscritorCsvSesion(
                Path(self.carpeta_sesion_actual) / nombre,
                canales,
                principal.nombre,
                fs=self.frecuencia_muestreo_fs,
                sensibilidad_ton_v=self.sensibilidad_nominal_ton_v,
                metadatos=self._metadatos_captura(sec_id, etiqueta),
            )
        except OSError as error:
            self._revertir_materializacion(creadas)
            QMessageBox.critical(self, "Error al crear CSV", str(error))
            return False

        self.temporizador_monitoreo.stop()
        self.id_secuencia_actual = sec_id
        self.secuencia_activa = True
        self.escritor_csv = escritor
        self.etiqueta_captura = etiqueta
        self.canal_principal_secuencia = principal.nombre
        self.tiempo_inicio_secuencia = time.monotonic()
        self._reiniciar_datos_en_vivo()
        intervalo = self.obtener_intervalo_monitoreo_ms()
        hilo = workers.HiloAdquisicionContinua(
            dispositivo=self.nombre_dispositivo,
            canales=canales,
            fs=self.frecuencia_muestreo_fs,
            muestras_por_bloque=max(50, round(intervalo * self.frecuencia_muestreo_fs / 1000)),
            simulacion=self._usar_simulacion(),
            escritor=escritor,
            carga_simulada=self.spin_presion_patron.value(),
            parent=self,
        )
        hilo.bloque_listo.connect(self.al_recibir_bloque_continuo)
        hilo.progreso.connect(self.al_actualizar_progreso_crudo)
        hilo.error_adquisicion.connect(self.al_ocurrir_error_adquisicion)
        self.hilo_adquisicion = hilo
        hilo.start()

        self.actualizar_estado_botones()
        for state in self.graph_states.values():
            self._ajustar_temporizador_grafica(state)
        self.label_etiqueta_grabacion_p1.setStyleSheet(
            "color: white; font-weight: bold; background: #c0392b; padding: 6px;"
        )
        self.registrar_log(
            f"Captura CSV #{sec_id:03d} iniciada: {nombre} ({self.frecuencia_muestreo_fs} Hz)"
        )
        self.etiqueta_estado_global.setText(
            f"Grabando muestras crudas a {self.frecuencia_muestreo_fs} Hz..."
        )
        return True

    def _reiniciar_datos_en_vivo(self) -> None:
        self.historial_ratio_dir.clear()
        self.historial_ratio_comp.clear()
        self.buffers_crudos_ratio.clear()
        self.contexto_ratio.clear()
        self.muestras_graficadas = 0
        for state in self.graph_states.values():
            state["times"] = []
            state["data"] = {sid: [] for sid in state["ids"]}
            state["pending"] = True

    # ----------------------------------------------------------------- detención

    def detener_secuencia(self) -> bool:
        """Detiene la captura; ``False`` si el hilo sigue vivo y el cierre se difiere."""
        if not self.secuencia_activa:
            return True
        if self._cierre_diferido:
            return False
        hilo = self.hilo_adquisicion
        hilo.solicitar_detencion()
        if not hilo.wait(ESPERA_DETENCION_MS):
            # El hilo aún usa el CSV y la tarea NI: no se destruye ni se cierra nada.
            self._cierre_diferido = True
            hilo.finished.connect(self._finalizar_secuencia)
            self.boton_parar_grabacion_p1.setEnabled(False)
            aviso = "La tarjeta no responde; la captura se cerrará cuando termine la lectura."
            self.etiqueta_estado_global.setText(aviso)
            self.registrar_log(aviso)
            if hilo.isFinished():  # terminó entre la espera y la conexión
                self._finalizar_secuencia()
                return True
            QMessageBox.warning(self, "Detención en curso", aviso)
            return not self.secuencia_activa
        self._finalizar_secuencia()
        return True

    def _finalizar_secuencia(self) -> None:
        """Cierra el CSV y libera el hilo, que ya terminó."""
        hilo = self.hilo_adquisicion
        if hilo is None:
            return
        self.hilo_adquisicion = None
        # Entrega los bloques que el hilo dejó en la cola de eventos de esta ventana.
        QCoreApplication.sendPostedEvents(self, QEvent.MetaCall.value)
        self._cierre_diferido = False
        error = self.error_captura
        self.error_captura = None
        try:
            self.escritor_csv.finalizar(hilo.total_muestras)
        except RuntimeError as fallo:
            error = error or str(fallo)
        muestras = self.escritor_csv.muestras_escritas
        ruta = str(self.escritor_csv.ruta)
        self.escritor_csv = None
        self.historial_ratio_dir.clear()  # el monitoreo libre usa otra base de tiempo
        self.historial_ratio_comp.clear()
        hilo.deleteLater()
        self.secuencia_activa = False

        for state in self.graph_states.values():
            state["refresh_timer"].stop()
        self.refrescar_graficas_pendientes()
        duracion = muestras / self.frecuencia_muestreo_fs
        medio = self.ultimo_voltaje_monitoreado or 0.0
        self.agregar_secuencia_al_historial(
            self.id_secuencia_actual, muestras, duracion, ruta, medio
        )
        self.registrar_secuencia_en_manifiesto(
            self.id_secuencia_actual, muestras, duracion, Path(ruta).name, medio
        )
        self.actualizar_estado_botones()
        self.label_etiqueta_grabacion_p1.setText(f"Etiqueta: {self.etiqueta_captura}")
        self.label_etiqueta_grabacion_p1.setStyleSheet("color: #00f2fe; padding: 6px 10px;")
        self.registrar_log(
            f"Captura #{self.id_secuencia_actual:03d} finalizada: {muestras:,} muestras "
            f"crudas en {Path(ruta).name} "
            f"({time.monotonic() - self.tiempo_inicio_secuencia:.1f} s de reloj)"
        )
        self.etiqueta_estado_global.setText(
            f"Captura detenida; gráficas congeladas ({muestras:,} muestras)."
        )
        if self._cerrar_al_finalizar:
            self.close()
            return
        self.reanudar_monitoreo()
        if error is not None:
            self.registrar_log(f"Error en la adquisición: {error}")
            QMessageBox.critical(
                self,
                "Error de Adquisición DAQ",
                f"Se interrumpió la adquisición continua:\n\n{error}\n\n"
                f"Se conservan {muestras:,} muestras en:\n{ruta}",
            )

    # ------------------------------------------------------------ señales del hilo

    def al_actualizar_progreso_crudo(self, total: int) -> None:
        if self.secuencia_activa:
            self.label_etiqueta_grabacion_p1.setText(
                f"🔴 Grabando: {self.etiqueta_captura} ({total:,} muestras @ "
                f"{self.frecuencia_muestreo_fs} Hz)"
            )

    def al_ocurrir_error_adquisicion(self, mensaje: str) -> None:
        """Guarda el error; el cierre lo informa cuando el CSV ya está a salvo."""
        self.error_captura = mensaje
        if self.hilo_adquisicion is not None and not self._cierre_diferido:
            self.hilo_adquisicion.wait()  # el error es lo último que emite el hilo
            self._finalizar_secuencia()

    def al_recibir_bloque_continuo(
        self, bloque: dict[str, np.ndarray], t_relativo: float
    ) -> None:
        if not self.secuencia_activa:
            return
        self._mostrar_bloque(bloque, t_relativo, self.canal_principal_secuencia)
        self._graficar_bloque(bloque)

    # ------------------------------------------------------------ monitoreo libre

    def ejecutar_bloque_adquisicion(self) -> None:
        """Lectura periódica para la Pestaña 1 cuando no se está grabando."""
        canales = self.canales_habilitados()
        if self.secuencia_activa or self.analysis_mode or not canales:
            return
        fs = self.frecuencia_muestreo_fs
        n = max(1, round(min(self.tiempo_ventana_osciloscopio, 0.15) * fs))
        ahora = time.monotonic()
        if self._usar_simulacion():
            bloque = workers.simular_bloque(
                canales,
                ahora + np.arange(n) / fs,
                self.spin_presion_patron.value(),
                np.random.default_rng(),
            )
        else:
            try:
                bloque = workers.leer_bloque_finito(self.nombre_dispositivo, canales, fs, n)
            except Exception as error:
                if str(error) != self.ultimo_error_monitoreo:  # no repetirlo cada 100 ms
                    self.registrar_log(f"Error leyendo la NI-USB-6210: {error}")
                    self.etiqueta_estado_global.setText(
                        "No se pudo leer la tarjeta; revise la conexión (detalle en Pestaña 5)."
                    )
                self.ultimo_error_monitoreo = str(error)
                return
        self.ultimo_error_monitoreo = ""
        self._mostrar_bloque(bloque, ahora, self.canal_principal_nombre)

    def _mostrar_bloque(
        self, bloque: dict[str, np.ndarray], t_relativo: float, principal: str
    ) -> None:
        for nombre, muestras in bloque.items():
            self.ultimas_estadisticas_canales[nombre] = (
                float(np.mean(muestras)),
                float(np.ptp(muestras) * 1000.0),
                float(np.std(muestras) * 1000.0),
            )
        self.actualizar_tarjetas_canales_p1()
        self.alimentar_buffers_ratio_y_refrescar(bloque, t_relativo)
        if principal in bloque:
            self.ultimo_voltaje_monitoreado = float(np.mean(bloque[principal]))
            self.actualizar_visualizacion_fondo_escala(self.ultimo_voltaje_monitoreado)

    def _graficar_bloque(self, bloque: dict[str, np.ndarray]) -> None:
        n = next(iter(bloque.values())).size
        tiempos = (self.muestras_graficadas + np.arange(n)) / self.frecuencia_muestreo_fs
        self.muestras_graficadas += n
        self._append_graph_data(self.graph_states["raw"], tiempos, bloque)

        num, den = self.ratio_canal_num, self.ratio_canal_den
        if num not in bloque or den not in bloque:
            return
        ventana = self.ratio_ventana_muestras
        contexto = {}
        for nombre in {num, den}:
            # La compensación y su suavizado encadenan dos medias móviles causales.
            previo = self.contexto_ratio.get(nombre, bloque[nombre][:0])
            contexto[nombre] = np.concatenate((previo, bloque[nombre]))
            self.contexto_ratio[nombre] = contexto[nombre][-2 * ventana :]
        series = series_ratiometricas(
            contexto[num],
            contexto[den],
            ventana,
            desfase_en_numerador=self.ratio_canal_desfase_180 == "Numerador",
        )
        self._append_graph_data(
            self.graph_states["ratio"],
            tiempos,
            {clave: serie[-n:] for clave, serie in series.items()},
        )
