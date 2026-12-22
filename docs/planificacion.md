---
titulo: "Plan de Trabajo de Prácticas Preprofesionales: Desarrollo de Sistema DAQ de 14 Canales para Sensores Geotécnicos de Presa con NI USB-6210 y Python"
proyecto: "Sistema de Adquisición, Calibración y Caracterización Metrológica de Sensores Geotécnicos en Python (NI USB-6210)"
codigo_proyecto: "RSA-PPP-2026-12"
area_tematica: "Instrumentación Virtual, Procesamiento Digital de Señales, Metrología Asistida por Computador, Python (NI-DAQmx) y Sensores Geotécnicos"
estado: "Fase 7 en cierre; Fase 5 con cierre parcial"
version: "2.0"
fecha_creacion: "2026-09-28"
fecha_actualizacion: "2026-12-22"

practicante:
  nombre: "Christopher Carchipulla"
  cedula: "N/D"
  correo: "christopher.carchipulla@ucuenca.edu.ec"
  carrera: "Ingeniería en Telecomunicaciones"
  institucion: "Universidad de Cuenca"

tutoria:
  tutor_institucional: "Ing. Milton Muñoz (Red Sísmica del Austro - RSA)"
  correo_tutor_institucional: "milton.munozc@ucuenca.edu.ec"

cronograma:
  duracion_total_horas: 144
  dedicacion_semanal_horas: 14
  duracion_semanas: 10.5
  fecha_inicio: "2026-10-01"
  fecha_fin_estimada: "2026-12-18"
  modalidad: "Presencial"

tecnologias:
  - "Hardware de Adquisición de Datos: National Instruments NI USB-6210 (16 entradas analógicas, resolución de 16 bits, hasta 250 kSPS, bus USB de alta velocidad)"
  - "Acondicionamiento Analógico Especializado: Amplificadores de instrumentación de precisión Burr-Brown/TI INA114AP para Puentes de Wheatstone"
  - "Sensores Geotécnicos e Instrumentación: 2 Canales de Puentes de Wheatstone (galgas extensométricas de deformación) y 12 Sensores potenciométricos lineales de desplazamiento"
  - "Entorno y Lenguaje de Programación: Python 3.10+ en entorno virtual (.venv), VS Code, Git/GitHub"
  - "Librerías de Control y Adquisición: NI-DAQmx (controlador oficial de National Instruments) y nidaqmx-python"
  - "Procesamiento Numérico y Visualización: NumPy, SciPy (filtros digitales pasabajas Butterworth y media móvil), Matplotlib para gráficas de evidencia; PySide6 y PyQtGraph para la interfaz de seis pestañas"
  - "Formatos de Datos y Configuración: YAML para parámetros y calibración; CSV estructurado para series temporales; JSON para métricas"
  - "Instrumental de Calibración: Multímetro digital de banco de 6.5 dígitos y caja de décadas de resistencias patrón (precisión 0.05%); el patrón de desplazamiento se definirá según los recursos disponibles y la aprobación del tutor"

repositorio:
  url: "https://github.com/RSA-PPP/ppp-2026-12-daq-ni6210-python"
  rama_base: "main"

topics:
  - rsa-ppp
  - ucuenca
  - dam-monitoring
  - daq
  - ni-usb-6210
  - strain-gauges
  - metrology
  - python
---

---

## 1. Antecedentes y Justificación Técnica

### 1.1. Contexto del Sistema y Estado Inicial del Artefacto
La Red Sísmica del Austro (RSA) dispone de instrumentación geotécnica especializada para la supervisión de deformaciones milimétricas y desplazamientos relativos en juntas, galerías y taludes de presas hidroeléctricas. Dentro de este instrumental, se cuenta con una tarjeta física de acondicionamiento de señales diseñada para conectar simultáneamente **14 transductores**:
* **2 canales para Puentes de Wheatstone:** Destinados a galgas extensométricas para medición de deformación inducida por esfuerzos estructurales. La señal diferencial de microvoltios producida por el desbalance del puente es amplificada por circuitos integrados de instrumentación de ultra bajo ruido **INA114AP**.
* **12 canales para sensores potenciométricos:** Diseñados para transductores lineales de desplazamiento de hilo o vástago, cuya variación resistiva genera una tensión proporcional a la posición relativa de bloques o fisuras.

Para digitalizar estas variables con alto estándar metrológico, se dispone de una tarjeta de adquisición de datos **National Instruments NI USB-6210** (16 entradas analógicas, convertidor ADC de 16 bits de aproximaciones sucesivas con velocidad agregada de hasta 250 kSPS). Sin embargo, el sistema carece de una plataforma de software unificada, trazable y automatizada en **Python** que gobierne la digitalización multicanal, aplique el equilibrado y cero eléctrico, convierta voltajes a magnitudes de ingeniería ($\mu\varepsilon$ y mm) y audite continuamente la salud del cableado y los sensores.

### 1.2. Limitaciones Críticas o Cuellos de Botella Identificados
* **Cálculo Teórico Desvinculado de la Realidad del Circuito:** La ganancia real de los amplificadores INA114AP depende críticamente de la resistencia de ajuste $R_G$ ($G = 1 + 50\,\text{k}\Omega/R_G$). En los esquemas no se dispone de una validación experimental de dicha ganancia ni del cálculo de los umbrales de saturación analógica ante variaciones de la tensión de excitación.
* **Falta de Justificación en la Topología de Tierra (RSE, NRSE o Diferencial):** La tarjeta NI USB-6210 permite configurar los canales en modo referenciado (RSE/NRSE) o diferencial. Al usar todas las entradas en modo de terminal común, existe un alto riesgo de acoplamiento de bucles de masa (*ground loops*) e interferencia cruzada (*cross-talk*) entre los potenciometros y las etapas de alta ganancia de los puentes si no se establece un esquema riguroso de puesta a tierra.
* **Configuración 'Hardcoded' sin Trazabilidad Metrológica:** Los parámetros de calibración (pendiente, intercepto, factor de galga, cero inicial) se encontraban dispersos o fijados rígidamente dentro del código, impidiendo sustituir sensores en campo o actualizar coeficientes sin recompilar la aplicación.
* **Inexistencia de Filtrado Digital y Monitoreo en Tiempo Real:** La presencia de ruido industrial de 60 Hz y transitorios electromagnéticos en los cables de instrumentación de presas exige el diseño de etapas de filtrado digital deterministas (filtros IIR Butterworth o promedios móviles) y una interfaz de supervisión gráfica ágil que no degrade el determinismo temporal del motor de adquisición.
* **Carencia de Diagnóstico de Salud de Canal:** No existía detección automática de saturación (voltaje fuera de rango $\pm 10\text{ V}$), desconexiones de cable (*open-circuit*) o derivas excesivas de cero durante registros continuos.

### 1.3. Desacoplamiento del Alcance y Propuesta de Solución
La presente pasantía de **144 horas** aborda el diseño, desarrollo, calibración metrológica y validación de una suite de instrumentación virtual completa en **Python** gobernando la tarjeta NI USB-6210:
1. **Auditoría Circuital y Mapeo Físico:** Análisis de los planos esquemáticos, deducción matemática de ganancias y comprobación experimental en banco de las tensiones de excitación y límites seguros para la NI USB-6210.
2. **Arquitectura de Software Desacoplada:** Desarrollo en Python orientado a objetos con la librería oficial `nidaqmx`, aislando la lógica de adquisición en un motor modular e implementando un archivo de configuración externo (YAML) para la asignación y calibración de los 14 canales (2 DIFF y 12 RSE).
3. **Calibración y Procesamiento de Señales:** Algoritmos de tara/cero de software, conversión a unidades físicas ($\mu\varepsilon$ y mm), filtrado digital en tiempo real contra ruido de 60 Hz y registro sincronizado en CSV con archivos de diagnóstico.
4. **Validación Metrológica:** Pruebas progresivas en banco (sin sensores, con resistencias patrón de precisión y con un patrón de desplazamiento documentado) y ensayos reales en prensa y en varillas con registro temporal continuo.

---

## 2. Objetivos del Plan de Trabajo

> Desde esta sección, el documento sigue la planificación rectora de
> [`planificacion_rev.md`](planificacion_rev.md) (7 fases, 144 horas), con dos precisiones: la
> configuración es de **2 puentes diferenciales y 12 potenciómetros RSE** (14 canales) y el
> archivo de configuración es **YAML** (`software/sensors_config.yaml`), no JSON.

### 2.1. Objetivo General
Desarrollar, caracterizar y validar experimentalmente un sistema de adquisición en Python basado en la NI USB-6210 para la medición de deformaciones y desplazamientos mediante puentes de Wheatstone y transductores analógicos, orientado principalmente a bancos de ensayo estructural y complementariamente a mediciones de campo.

### 2.2. Objetivos Específicos
1. Revisar y documentar el hardware de acondicionamiento, la asignación física de canales y la configuración diferencial/single-ended.
2. Calcular la ganancia nominal de los INA114AP y caracterizar la ganancia efectiva y la constante de transducción de los canales de deformación.
3. Desarrollar una arquitectura modular en Python con configuración externa de canales, adquisición y calibración.
4. Diseñar y evaluar un procedimiento de medición puntual basado en ventanas de muestras, comparando estimadores y rechazo de valores atípicos.
5. Implementar un modo configurable de registro temporal para observar la evolución de la señal.
6. Caracterizar por software los límites operativos, la saturación, las desconexiones y las condiciones anómalas de cada tipo de canal.
7. Validar el sistema con ensayos controlados de deformación y desplazamiento, documentando repetibilidad, linealidad, estabilidad y criterios de uso.

---

## 3. Plan de Trabajo Detallado y Checkpoints

Leyenda: **[x]** con evidencia en el repositorio · **[~]** parcial · **[ ]** pendiente.

### Fase 1: Revisión del hardware, mapeo de canales y entorno NI-DAQmx
* **Duración:** 15 horas · **Tag:** `v0.1.0`
* **Actividades:**
  1. Revisión de esquemas y tarjeta de acondicionamiento: alimentación, excitación, INA114AP y conectores.
  2. Identificación de los dos canales diferenciales (`ai0`, `ai1`) y de los doce RSE (`ai2`–`ai7`, `ai10`–`ai15`).
  3. Cálculo de la ganancia nominal $G = 1 + 50\,\text{k}\Omega/R_G$, sin asumirla como respuesta real del canal.
  4. Medición en banco de alimentación, excitación, cero y rangos de salida.
  5. Instalación de NI-DAQmx y `nidaqmx-python`, e identificación programática de la NI USB-6210.
* **Checkpoints:**
  - [x] **CP 1.1:** Mapa físico y funcional de canales (`software/sensors_config.yaml`).
  - [x] **CP 1.2:** Ganancias nominales y mediciones eléctricas iniciales (informe técnico).
  - [x] **CP 1.3:** Script de diagnóstico operativo (`python/scripts/diagnostico_daq.py`).

### Fase 2: Arquitectura de software y configuración externa
* **Duración:** 24 horas · **Tag:** `v0.2.0`
* **Actividades:**
  1. Módulos para dispositivo, canales, configuración, adquisición, calibración y almacenamiento (`software/daq_core/`).
  2. Archivo **YAML** con asignación física, tipo de conexión, rango, unidades y constantes.
  3. Modos separados de medición puntual y registro temporal.
  4. Validación de rangos, asignaciones y conflictos antes de iniciar una tarea NI-DAQmx.
  5. Almacenamiento de datos crudos, resultados y metadatos de cada sesión.
* **Checkpoints:**
  - [x] **CP 2.1:** Configuración externa funcional.
  - [x] **CP 2.2:** Tareas NI-DAQmx para canales diferenciales y single-ended.
  - [x] **CP 2.3:** Arquitectura documentada y repositorio reproducible (completado en la Fase 6 con `instalar_entorno.ps1`).

### Fase 3: Caracterización de canales de deformación y constante de transducción
* **Duración:** 24 horas · **Tags:** `v0.3.0`, `v0.3.1`
* **Actividades:**
  1. Verificación de los puentes en condiciones conocidas.
  2. Caracterización de la ganancia efectiva con estímulos eléctricos controlados.
  3. Determinación de la constante de transducción del conjunto.
  4. Cero/tara y conversión de tensión a deformación.
  5. Linealidad, repetibilidad, offset, deriva y límites reales de salida.
  6. Umbrales de saturación a partir de los límites del acondicionamiento.
* **Resultado:** para $G$ nominal 251 (22 capturas, 500–1000 µV) la ganancia efectiva es **266.5574**, el offset **−0.0349582 V** y $R^2 = 0.9995$ (`data/evidence/fase3/`).
* **Checkpoints:**
  - [~] **CP 3.1:** Curva experimental de CH01; CH02 conserva la ganancia nominal porque se usa para otra señal.
  - [~] **CP 3.2:** Ganancia y offset almacenados en YAML. Es una calibración eléctrica: falta la constante mecánica con patrón.
  - [~] **CP 3.3:** Límites documentados; la saturación real del amplificador debe confirmarse en banco.

### Fase 4: Desarrollo y evaluación de la medición puntual
* **Duración:** 24 horas · **Tag:** `v0.4.0`
* **Actividades:**
  1. Ventanas configurables variando frecuencia y número de muestras.
  2. Comparación de media, mediana, media recortada, filtros IQR/MAD y moda.
  3. Sensibilidad a ruido, valores atípicos y perturbaciones.
  4. Selección del tamaño de ventana y del estimador.
  5. Criterios de estabilidad para aceptar una lectura.
  6. Registro del valor, dispersión, número de muestras y parámetros.
* **Resultado:** estimador `iqr_filtered_mean` con **N = 250** muestras a 1000 Hz (0.25 s). Los umbrales proceden de una sola captura continua, tomada con una fuente ruidosa: son referencias iniciales y no límites metrológicos (`data/evidence/fase4/informe_validacion_fase4.md`).
* **Checkpoints:**
  - [x] **CP 4.1:** Informe comparativo de métodos estadísticos.
  - [x] **CP 4.2:** Procedimiento implementado y configurable.
  - [~] **CP 4.3:** Criterios definidos; falta confirmarlos con más sesiones y una fuente estable.

### Fase 5: Calibración de canales de desplazamiento y aplicación estructural
* **Duración:** 24 horas · **Tag:** `v0.5.0` · **Estado: cierre parcial**
* **Actividades:**
  1. Calibración de transductores potenciométricos con desplazamientos conocidos.
  2. Pendiente, intercepto, linealidad, repetibilidad e histéresis.
  3. Interferencia entre canales y comportamiento con múltiples entradas.
  4. Aplicación del procedimiento de medición puntual.
  5. Ensayo representativo y planteamiento de medición de grietas en campo.
* **Motivo del cierre parcial:**
  * En la **PCB prototipo** no funcionan las rutas de POT1 (`ai2`), POT3 (`ai3`), POT8 (`ai13`) y POT9 (`ai6`). Se sospecha de soldaduras o pistas abiertas, sin confirmar. No es una avería de la NI USB-6210.
  * No hay coeficientes **mm/V aprobados**: faltó un patrón de desplazamiento independiente. Los valores 10 mm/V del YAML son provisionales y no deben usarse para reportar milímetros.
* **Por qué no bloqueó la Fase 6:** esos ensayos usaron `ai0`, `ai1` y `ai15` (POT12), cuyas rutas funcionan, y se analizan en voltios. La calibración puede añadirse después sin repetirlos, porque los CSV guardan siempre la lectura cruda.
* **Checkpoints:**
  - [ ] **CP 5.1:** Coeficientes de calibración obtenidos y almacenados.
  - [~] **CP 5.2:** Captura de los 14 canales durante 1422 s a 1 kHz, sin huecos en el archivo (`data/evidence/fase5/`); falta la secuencia de eventos del montaje.
  - [~] **CP 5.3:** Procedimiento de banco y propuesta de campo en [`fase5_procedimiento.md`](fase5_procedimiento.md), sin validación de campo.

### Fase 6: Registro temporal, interfaz gráfica y validación integral
* **Duración:** 21 horas · **Tag:** `v0.6.0`
* **Actividades realizadas:**
  1. **Compensación de fase de 180°** entre la fuente de excitación y la señal amplificada, disponible en vivo y sobre CSV.
  2. **Captura continua de 8 h** para evaluar la deriva: se reportó una magnitud inferior a 0.5 µV/min. *Observación experimental; el CSV está pendiente de adjuntar y no se verifica en este repositorio.*
  3. **Ensayos reales en prensa de 100 toneladas** con el transductor de presión manométrica Honeywell Sensotec `90002143 / 060-H109-03` (registros `ajuste_exp_oil_1` y `ajuste_exp_oil_2`).
  4. **Desarrollo e integración de la interfaz gráfica** de seis pestañas (`software/gui/`).
  5. **Deformación de dos varillas de distinto diámetro** con el potenciómetro OMEGA `LDI-119-200-A0110A` alimentado a 5 V: `test3` (sin desvío) y `test5` (el potenciómetro se desvió entre 88.7 s y 110.8 s; ese tramo no debe usarse). Falta registrar qué diámetro corresponde a cada ensayo.
* **Resultado de la compensación:** en los cinco registros disponibles el ruido del cociente `ai1/ai0` **no cambia** (menos de 0.03 %). La excitación casi no tiene rizado de 60 Hz (menos de 0.01 mV) y no está correlacionada con la señal, así que no hay componente en contrafase que cancelar. La función sirve cuando el rizado de la excitación aparece invertido en la señal.
* **Entregables y checkpoints:**
  - [x] **CP 6.1:** Gráficas de deformación de varillas y potenciómetro, con resumen y métricas (`data/evidence/fase6/`).
  - [x] **CP 6.2:** Interfaz de usuario con [manual de usuario](manual_usuario.md).
  - [x] **CP 6.3:** Repositorio reproducible en otro ordenador con Windows (`instalar_entorno.ps1`, `iniciar_gui.bat`).
  - [ ] **Evidencia pendiente:** CSV de la captura de 8 h.

### Fase 7: Documentación, manual de operación e informe final
* **Duración:** 12 horas · **Tag:** `v1.0.0`
* **Actividades:**
  1. Manual de operación en Markdown y PDF: instalación, conexión, recorrido de la interfaz, formatos y solución de problemas.
  2. Repositorio reproducible: dependencias, scripts de instalación y arranque, y pruebas automáticas.
  3. Informe técnico final con resultados, limitaciones y conclusiones.
* **Checkpoints:**
  - [x] **CP 7.1:** Manual de operación ([MD](manual_usuario.md) y [PDF](manual/manual_usuario.pdf)).
  - [x] **CP 7.2:** Repositorio documentado y reproducible.
  - [~] **CP 7.3:** Informe técnico final redactado; pendiente de revisión y aprobación del tutor.

---

## 4. Resumen de Fases y Cronograma (144 Horas)

| Fase | Semanas | Horas | Enfoque principal | Estado |
| :---: | :---: | :---: | :--- | :--- |
| **1** | 1 | **15 h** | Hardware, mapeo de canales y NI-DAQmx | Completada |
| **2** | 2–3 | **24 h** | Arquitectura de software y configuración YAML | Completada |
| **3** | 3–5 | **24 h** | Puentes de Wheatstone y ganancia efectiva | Completada (calibración eléctrica) |
| **4** | 5–6 | **24 h** | Medición puntual y tratamiento estadístico | Completada (umbrales iniciales) |
| **5** | 7–8 | **24 h** | Desplazamiento y aplicación estructural | Cierre parcial |
| **6** | 8–10 | **21 h** | Registro temporal, interfaz y ensayos reales | Completada (CSV de 8 h pendiente) |
| **7** | 10–11 | **12 h** | Manual, repositorio e informe final | En revisión del tutor |
| **Total** | **~10.5** | **144 h** | | |

---

## 5. Entregables

1. **Hardware y mapeo:** asignación de 2 canales DIFF y 12 RSE, ganancias nominales y mediciones eléctricas.
2. **Software modular en Python:** adquisición con NI-DAQmx, configuración YAML, medición puntual, registro temporal e interfaz gráfica.
3. **Caracterización:** ganancia efectiva y offset de CH01. Pendientes: coeficientes mm/V y curva de carga con patrón.
4. **Medición puntual:** estimador, ventana y criterios de estabilidad iniciales.
5. **Ensayos reales:** gráficas y métricas de prensa y varillas (`data/evidence/fase6/`).
6. **Manual de usuario e informe técnico final.**

## 6. Consideraciones de diseño

El sistema conserva siempre las mediciones originales en voltios, de modo que cualquier filtrado, promedio, calibración o conversión posterior pueda revisarse. La columna `Carga_Instantanea_Ton` de los CSV usa la sensibilidad nominal de diseño (100 Ton = 4.85 V); no es una calibración.
