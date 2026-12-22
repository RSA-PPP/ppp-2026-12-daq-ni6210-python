# ppp-2026-12-daq-ni6210-python

> **Red Sísmica del Austro (RSA) — Universidad de Cuenca**  
> Prácticas Preprofesionales (PPP) • Instrumentación Virtual, Procesamiento Digital de Señales y Metrología

---

## 📋 Ficha Técnica del Proyecto

| Campo | Detalle |
| :--- | :--- |
| **Código Institucional** | `RSA-PPP-2026-12` |
| **Nombre del Proyecto** | Sistema de Adquisición, Calibración y Caracterización Metrológica de Sensores Geotécnicos en Python (NI USB-6210) |
| **Pasante** | Christopher Carchipulla (`christopher.carchipulla@ucuenca.edu.ec`) |
| **Carrera / Institución** | Ingeniería en Telecomunicaciones — Universidad de Cuenca |
| **Tutor Institucional** | Ing. Milton Muñoz (`milton.munozc@ucuenca.edu.ec`) — RSA |
| **Duración / Horas** | 144 horas (10.5 semanas) • Presencial |
| **Fecha de Ejecución** | 2026-10-01 al 2026-12-18 |
| **Estado** | `Fase 7 — en revisión del tutor` (Fase 5 con cierre parcial) |

---

## 🎯 Descripción General y Objetivos

La Red Sísmica del Austro (RSA) dispone de instrumental geotécnico para la supervisión de deformaciones milimétricas y desplazamientos relativos en presas hidroeléctricas. Este proyecto implementa una suite de instrumentación virtual completa y trazable en **Python 3.10+** gobernando una tarjeta de adquisición de datos **National Instruments NI USB-6210** (16 entradas analógicas, resolución de 16 bits hasta 250 kSPS).

El sistema digitaliza **14 transductores** (la tarjeta los multiplexa en un único ADC):
* **2 canales diferenciales (DIFF) para puentes de Wheatstone:** Destinados a galgas extensométricas de deformación estructural, con acondicionamiento analógico de ultra bajo ruido mediante amplificadores de instrumentación **INA114AP**.
* **12 canales RSE para sensores potenciométricos:** Destinados a transductores lineales de desplazamiento relativo (vástago/hilo).

La solución guarda la configuración de los transductores en **YAML**, registra siempre los voltajes crudos en CSV con un hilo de escritura propio y ofrece una interfaz de seis pestañas en **PySide6 + PyQtGraph** para monitorear, grabar, calibrar y analizar ensayos.

### Objetivos Clave
1. **Auditoría de Hardware y Entorno NI-DAQmx:** Validar circuitalmente las ganancias de los amplificadores INA114AP, verificar límites de tensión ($\pm 10\text{ V}$) y configurar el entorno de ejecución en Python con el driver oficial `nidaqmx`.
2. **Arquitectura de Software y Configuración Desacoplada:** Diseñar una arquitectura orientada a objetos modular gobernada por un archivo de configuración externo (`sensors_config.yaml`) para asignar canales, modos de conexión (RSE/NRSE/Diferencial) y parámetros de calibración.
3. **Módulo de Procesamiento para Puentes de Wheatstone:** Implementar equilibrado eléctrico, ajuste dinámico de cero y conversión analítica de microvoltios a microdeformación ($\mu\varepsilon$) con validación por resistencias patrón.
4. **Módulo de Calibración de Desplazamiento Potenciométrico:** Implementar la adquisición canal por canal de los 12 canales, evaluando diafonía (*cross-talk*) y ejecutando regresiones lineales metrológicas con un patrón de desplazamiento documentado.
5. **Registro Temporal y Persistencia Segura:** Grabar muestras crudas de forma continua en CSV, sin filtrar ni promediar, y detectar condiciones anómalas.
6. **Interfaz Gráfica y Ensayos Reales:** Integrar una interfaz desacoplada del hilo de muestreo y validarla con ensayos en prensa y en varillas.
7. **Documentación e Informe Final:** Elaborar el manual de usuario (MD y PDF) y el Informe Técnico Final.

> 📄 Para consultar el cronograma detallado semana a semana, la carga horaria y los checkpoints verificables, revisa el [Plan de Trabajo Oficial](docs/planificacion.md). Para usar el programa, consulta el [Manual de Usuario](docs/manual_usuario.md) ([PDF](docs/manual/manual_usuario.pdf)).

---

## 🏗️ Arquitectura del Sistema y Flujo de Trabajo

```text
 Sensores                        Acondicionamiento            Adquisición
 2 puentes de Wheatstone ------> INA114AP ----------------+
 (ai0, ai1 en DIFF)                                       +-> NI USB-6210 -- USB --+
 12 potenciómetros ------------> alimentación a 5 V ------+   16 bits, 250 kS/s    |
 (ai2-ai7, ai10-ai15 en RSE)                                  en total             |
                                                                                   v
 +------------------------------ Software en Python ------------------------------------+
 |  software/gui       Interfaz PySide6: monitoreo, osciloscopio, ratiométrico,         |
 |                     calibración contra patrón, historial y configuración             |
 |  software/daq_core  Configuración YAML, motor de adquisición, sesiones CSV,          |
 |                     lector rápido y cálculo ratiométrico (sin dependencias de Qt)    |
 |  python/scripts     Medición puntual, calibración y análisis por fase                |
 +--------------------------------------------------------------------------------------+
                 |                                                |
                 v                                                v
   secuencias_calibracion/ (CSV crudos, locales)     data/evidence/ (gráficas y métricas)
```

---

## 📈 Estado por Fases

| Fase | Resultado principal | Estado |
| :---: | :--- | :--- |
| **1** | Mapeo de canales, mediciones eléctricas y diagnóstico de la NI USB-6210 | Completada |
| **2** | Núcleo `daq_core` y configuración externa en YAML | Completada |
| **3** | Canal CH01: ganancia efectiva 266.56, offset −0.035 V, R² = 0.9995 | Completada |
| **4** | Lectura puntual con `iqr_filtered_mean`, N = 250 a 1 kHz | Completada; umbrales iniciales |
| **5** | Captura de los 14 canales; 4 rutas de la PCB no funcionan y no hay mm/V aprobados | Cierre parcial |
| **6** | Ensayos en prensa y varillas, compensación de 180° e interfaz de 6 pestañas | Completada; CSV de 8 h pendiente |
| **7** | Manual, repositorio reproducible e informe final | En revisión |

![Ensayos de varilla](data/evidence/fase6/fase6_varillas_puente_vs_potenciometro.png)

---

## 📂 Estructura del Repositorio

> [!IMPORTANT]
> **Estructura Raíz Inmutable:** Para mantener la coherencia con los lineamientos institucionales de la RSA, la estructura de carpetas raíz no debe ser alterada ni renombrada sin previa coordinación con el tutor.

```text
ppp-2026-12-daq-ni6210-python/
├── data/
│   ├── evidence/              # Gráficas, resúmenes y métricas por fase (los CSV crudos no se versionan)
│   └── raw_samples/           # Volcados locales de datos brutos
│
├── docs/
│   ├── hardware/              # Esquemáticos y PCB del acondicionador
│   ├── manual/                # Manual en LaTeX y PDF, con sus capturas
│   ├── manual_usuario.md      # Manual de usuario
│   ├── fase5_procedimiento.md # Procedimiento y hallazgos de la Fase 5
│   ├── planificacion.md       # Plan de trabajo (144 h), checkpoints y estado
│   └── planificacion_rev.md   # Planificación rectora
│
├── software/
│   ├── daq_core/              # Núcleo sin Qt: configuración, adquisición, sesiones CSV y ratiometría
│   ├── gui/                   # Interfaz PySide6
│   │   ├── main_window.py     # Ventana principal y barra de hardware
│   │   ├── captura.py         # Monitoreo, grabación y detención segura
│   │   ├── sesion.py          # Sesiones que se crean al primer guardado
│   │   ├── workers.py         # Hilos de adquisición y de lectura de CSV
│   │   ├── models.py          # Canales y sincronización con el YAML
│   │   └── tabs/              # Una pestaña (o par de pestañas) por archivo
│   ├── tests/                 # Pruebas automáticas
│   └── sensors_config.yaml    # Configuración maestra de los 14 canales
│
├── python/
│   ├── scripts/               # Captura, calibración, análisis y arranque de la interfaz
│   └── requirements.txt       # Dependencias de Python
│
├── instalar_entorno.ps1       # Crea .venv e instala las dependencias
├── iniciar_gui.bat            # Abre la interfaz
└── README.md
```

---

## 🛠️ Herramientas y Requisitos de Desarrollo

* **Hardware / Instrumental:**
  - Tarjeta de Adquisición de Datos National Instruments **NI USB-6210**.
  - Tarjeta de Acondicionamiento Analógico con amplificadores Burr-Brown / TI **INA114AP**.
  - Multímetro digital de banco de 6.5 dígitos y caja de décadas de resistencias patrón (precisión $\pm 0.05\%$).
  - Patrón o mecanismo de desplazamiento conocido, estable y documentado, definido con el tutor.
* **Controladores y Drivers:**
  - Controlador oficial **NI-DAQmx** instalado en el sistema operativo.
* **Entorno de Programación:**
  - Windows 10/11 y Python 3.10+ en entorno virtual (`.venv`); desarrollado y probado con Python 3.13.
  - Dependencias en `python/requirements.txt`: `nidaqmx`, `PySide6`, `pyqtgraph`, `numpy`, `scipy`, `pandas`, `matplotlib`, `PyYAML` y `pytest`.

---

## 🚀 Puesta en Marcha

### 1. Clonar el Repositorio
```bash
git clone git@github.com-rsa:RSA-PPP/ppp-2026-12-daq-ni6210-python.git
cd ppp-2026-12-daq-ni6210-python
```

### 2. Instalar el entorno
```powershell
powershell -ExecutionPolicy Bypass -File .\instalar_entorno.ps1
```
Crea `.venv`, instala las dependencias y comprueba `nidaqmx`, `PySide6` y la tarjeta. El controlador NI-DAQmx se instala aparte; sin él, la interfaz funciona en modo simulación.

### 3. Abrir la interfaz
```powershell
.\iniciar_gui.bat
```
Con `.\iniciar_gui.bat --debug` se ven los errores en la consola. El [Manual de Usuario](docs/manual_usuario.md) explica cada pestaña.

### 4. Medición puntual consolidada de la fase 4
El flujo consolidado captura `CH01`, `CH02` y un potenciometro manual o aleatorio,
evalúa estabilidad, guarda muestras/resultados y genera una gráfica temporal:

```powershell
python python\scripts\fase4_medicion_puntual.py `
  --pot-channel random `
  --profile data\evidence\fase4_profile.yaml `
  --data-mode append `
  --save-profile
```

Los parámetros ajustables se encuentran en
[`data/evidence/fase4_profile.yaml`](data/evidence/fase4_profile.yaml). Use
`--pot-channel CH03_POT1` para seleccionar manualmente un potenciometro y
`--data-mode replace` para descartar las ejecuciones anteriores. Los resultados
se guardan en `data/evidence/fase4_results.csv`, las muestras en
`data/raw_samples/fase4_windows.csv` y la gráfica en `data/evidence/`.

### 5. Pruebas y análisis de la Fase 6
```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe python\scripts\analizar_ensayos_fase6.py
```
El análisis necesita los CSV crudos en `data/evidence/fase6/`. No se versionan por su tamaño; pídalos al responsable del proyecto. Los resultados ya generados sí están en esa carpeta.

---

## 🛡️ Reglas de Trabajo y Control de Versiones

Para asegurar la calidad y trazabilidad del proyecto durante las prácticas:

1. **Rama Principal:** La rama activa de trabajo es **`main`**. Realiza commits frecuentes y atómicos al finalizar cada bloque o jornada de trabajo.
2. **Formato de Commits:** Utiliza la convención estándar en minúsculas:
   - `feat: [nueva funcionalidad, clase o módulo de adquisición implementado]`
   - `fix: [corrección de bug en cálculo, filtrado, calibración o script]`
   - `docs: [actualización de documentación técnica, esquemas o bitácora]`
   - `test: [incorporación o ejecución de pruebas de estrés y calibración]`
   - `refactor: [optimización de código sin cambio de comportamiento]`
3. **Integridad de Datos:** No subas archivos temporales pesados de pruebas o series temporales masivas sin comprimir. Apóyate en las reglas definidas en `.gitignore`.

---

## 📞 Contacto y Soporte Institucional

* **Tutor Institucional:** Ing. Milton Muñoz (`milton.munozc@ucuenca.edu.ec`)
* **Institución:** [Red Sísmica del Austro (RSA)](https://redsismicaaustro.github.io/RSA-Metodologias) — Universidad de Cuenca
