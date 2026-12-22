# Manual de usuario

Sistema de adquisición con NI USB-6210 — Red Sísmica del Austro (RSA), Universidad de Cuenca. Versión 1.0, diciembre de 2026.

> Este manual también está disponible en [PDF](manual/manual_usuario.pdf).

## 1. Qué hace el programa

El programa lee los canales analógicos de una tarjeta NI USB-6210, los muestra en vivo, los graba en archivos CSV y permite volver a abrirlos para analizarlos. Está pensado para dos señales de puente (excitación y señal amplificada con INA114AP) y hasta doce potenciómetros.

Tres ideas ayudan a usarlo bien:

- **Los voltajes se guardan crudos.** Ningún filtro, promedio o calibración modifica las columnas de voltaje del CSV.
- **Abrir el programa no crea archivos.** La carpeta de sesión aparece con la primera grabación o calibración guardada.
- **La columna de carga es orientativa.** `Carga_Instantanea_Ton` usa la sensibilidad nominal de diseño (100 Ton = 4.85 V). No es una calibración y no debe reportarse como carga medida.

## 2. Instalación

### 2.1. Requisitos

- Windows 10 u 11 de 64 bits.
- Python 3.10 o posterior (probado con Python 3.13).
- Controlador NI-DAQmx de National Instruments, solo si se usará la tarjeta.
- Conexión a internet durante la instalación.

### 2.2. Pasos

1. Descargue o clone el repositorio.
2. Abra PowerShell en la carpeta del proyecto y ejecute:

```powershell
powershell -ExecutionPolicy Bypass -File .\instalar_entorno.ps1
```

3. Espere el mensaje «Entorno listo». El instalador crea `.venv`, instala las dependencias y muestra las tarjetas NI detectadas.
4. Abra el programa con doble clic en `iniciar_gui.bat`.

Si la ventana no aparece, ejecute lo siguiente para ver el error en la consola:

```powershell
.\iniciar_gui.bat --debug
```

## 3. Conexión de la tarjeta

Conecte y desconecte los sensores con la alimentación apagada. Ninguna entrada debe superar ±10 V respecto a AI GND.

| Canal | Modo | Terminales | Uso previsto |
| :--- | :--- | :--- | :--- |
| `ai0` | DIFF | 15 (AI 0, +) y 16 (AI 8, −) | Señal de excitación |
| `ai1` | DIFF | 17 (AI 1, +) y 18 (AI 9, −) | Señal amplificada (INA114AP) |
| `ai2`, `ai10` | RSE | 19 y 20 | POT 1 y POT 2 |
| `ai3`, `ai11` | RSE | 21 y 22 | POT 3 y POT 4 |
| `ai4`, `ai12` | RSE | 24 y 25 | POT 5 y POT 6 |
| `ai5`, `ai13` | RSE | 26 y 27 | POT 7 y POT 8 |
| `ai6`, `ai14` | RSE | 29 y 30 | POT 9 y POT 10 |
| `ai7`, `ai15` | RSE | 31 y 32 | POT 11 y POT 12 |

- En **DIFF** se mide la diferencia entre dos terminales. AI 8 y AI 9 son los retornos de `ai0` y `ai1`, por eso no aparecen como canales.
- En **RSE** se mide cada terminal respecto a AI GND. Los potenciómetros deben compartir esa referencia.
- En la PCB prototipo no funcionan las rutas de POT 1 (`ai2`), POT 3 (`ai3`), POT 8 (`ai13`) y POT 9 (`ai6`). Los pines de la tarjeta NI no están averiados.

## 4. Vista general

![Ventana al iniciar, sin sesión activa](manual/figuras/p0_inicio_sin_sesion.png)

La ventana tiene tres zonas:

- **Hardware:** busca la tarjeta, elige el dispositivo y el canal monitoreado, y activa la simulación.
- **Sesión de Calibración:** muestra la sesión y permite crear, cerrar o abrir carpetas y experimentos.
- **Pestañas 1 a 6:** monitoreo, osciloscopio, ratiométrico, calibración, historial y configuración.

Al iniciar, el programa busca la tarjeta. Si no la encuentra, activa **Modo Simulación** y genera señales de prueba; el indicador naranja lo recuerda. Si conecta la tarjeta después, pulse **Buscar Tarjeta**.

La tecla `F11` oculta las dos zonas superiores para dar más espacio a las gráficas. `Esc` las recupera.

## 5. Primer ensayo, paso a paso

1. Conecte la tarjeta y los sensores, y abra el programa.
2. Compruebe que el indicador dice «NI-USB-6210 Detectada».
3. En la pestaña 6, habilite los canales conectados y pulse **Guardar configuración**.
4. En la pestaña 1, compruebe que cada tarjeta muestra un voltaje razonable.
5. Elija o escriba una etiqueta y pulse **Grabar Datos**.
6. Observe la señal en las pestañas 2 y 3 mientras dura el ensayo.
7. Vuelva a la pestaña 1 y pulse **Detener Grabación**.
8. En la pestaña 5, haga doble clic sobre el archivo para analizarlo.

## 6. Sesiones

Una sesión es una carpeta con los CSV de una jornada y un archivo `manifiesto_sesion.txt` que resume la configuración y los ensayos. Por defecto se guarda en `secuencias_calibracion/`, dentro del proyecto.

- **Estado inicial:** «Sin sesión activa (se crea al grabar o guardar)». Todavía no existe ninguna carpeta.
- **Primera grabación o calibración guardada:** se crea la carpeta. Los ensayos siguientes usan la misma.
- **Nueva Sesión:** pide un nombre y deja la sesión pendiente hasta el próximo guardado.
- **Cerrar sesión:** vuelve al estado inicial. No borra archivos. Está disponible cuando hay una sesión creada y no se está grabando.
- **Abrir Carpeta de Sesión:** abre la carpeta actual; si aún no existe, lo avisa y abre la carpeta base.

## 7. Pestaña 1: monitoreo y grabación

![Pestaña 1: división ratiométrica y grabación en curso](manual/figuras/p1_ajuste_ratio.png)

- **Canal principal:** muestra el promedio en grande. La barra va de 0 a 5 V.
- **Tarjetas de canales:** cada canal activo muestra su promedio, su variación pico a pico (Vpp) y su desviación (σ).
- **División directa y compensada:** divide el numerador entre el denominador. **Invertir división** los intercambia.
- **Ventana (N muestras):** cantidad de muestras que usa el cálculo; al lado se indica su duración.
- **Resistencia Rg:** calcula la ganancia nominal del INA114AP. Es el mismo valor que aparece en la pestaña 6.
- **Grabación de Datos:** elija una etiqueta o escriba otra. Queda en el nombre del archivo.

### 7.1. Compensación de 180°

Si el rizado de la excitación aparece invertido en la señal amplificada, la división directa lo refuerza. La compensación invierte solo la parte alterna de una de las señales y conserva su nivel medio, con lo que el rizado se cancela. **Desfase 180° AC en** elige a cuál se aplica.

Úsela solo si la tarjeta compensada muestra menos ruido RMS que la directa. En los cinco ensayos de la Fase 6 no hubo diferencia, porque la excitación casi no tenía rizado.

## 8. Pestaña 2: osciloscopio

![Pestaña 2: ensayo test3 abierto desde un CSV](manual/figuras/p2_osciloscopio_csv.png)

Muestra los voltajes durante una grabación o los de un CSV abierto. No dibuja nada si no se está grabando ni hay un archivo abierto.

- **Señales:** active o desactive cada canal. El botón **Canales** permite marcar todos o ninguno.
- **Vista:** *Todo junto*, *Cuadrícula* (una gráfica por señal) o *Principal + mini*.
- **Modo:** *Crudo* o *Suavizado*, con la ventana W en muestras. El suavizado solo afecta al dibujo.
- **Ajustar:** encuadra todos los datos. Con el ratón puede acercar y desplazar la gráfica.
- **Limpiar:** vacía la gráfica en vivo sin tocar el CSV. Conviene usarlo en capturas muy largas, porque los datos en pantalla ocupan memoria.
- **↗:** abre la gráfica en otra ventana; al cerrarla vuelve a su pestaña.

Con muchos puntos, la gráfica dibuja el mínimo y el máximo de cada tramo. Los picos no se pierden, aunque no se dibuje cada muestra.

## 9. Pestaña 3: osciloscopio ratiométrico

![Pestaña 3 en vivo, con señales simuladas en contrafase](manual/figuras/p3_ratiometrico_vivo.png)

Compara la división directa y la compensada, crudas y suavizadas. En vivo usa los canales y la ventana elegidos en la pestaña 1. La figura anterior es una simulación con rizado en contrafase: ahí la compensación sí reduce la oscilación.

![Pestaña 3 con el ensayo real test3](manual/figuras/p3_ratiometrico_csv.png)

Al analizar un CSV, el botón **División (CSV)** permite elegir numerador, denominador, desfase y ventana sin cambiar la pestaña 1. En el ensayo real las dos curvas se superponen.

## 10. Pestaña 4: calibración contra patrón

![Pestaña 4: puntos y recta de ejemplo, generados en simulación](manual/figuras/p4_calibracion_patron.png)

1. En **Canal Monitoreado**, elija el canal que va a calibrar.
2. Aplique una carga conocida y espere a que la lectura se estabilice.
3. Escriba el valor del patrón y su unidad, y pulse **Capturar Punto con Valor Actual**.
4. Repita con varias cargas, de subida y de bajada. Todos los puntos deben usar la misma unidad.
5. Pulse **Calcular Regresión Lineal** y revise la ecuación y el R².
6. Pulse **Guardar Calibración en Sesión**.

La recta se guarda como registro y no se aplica a los CSV ni a la configuración. Un R² alto no basta: revise también la repetibilidad y la histéresis.

## 11. Pestaña 5: historial

![Pestaña 5: lista de capturas y registro de eventos](manual/figuras/p5_historial.png)

Lista los CSV de la carpeta base. La columna **Formato** indica si se pueden abrir:

- **Compatible:** contiene muestras crudas. Ábralo con doble clic o con **Abrir en Modo Análisis**.
- **Heredado (solo consulta):** formato antiguo, por ejemplo `*_calibracion_promedios_0.1s.csv`. Se lista, pero no se puede analizar.

El panel inferior registra lo ocurrido desde que se abrió el programa.

### 11.1. Modo análisis

Al abrir un CSV aparece una franja morada y las pestañas 1, 4 y 6 se bloquean. Para volver, pulse **Cerrar Experimento / Volver a Modo Vivo**. Durante la carga, el mismo botón permite cancelarla. Si el archivo supera 500 MB, el programa pide confirmación.

## 12. Pestaña 6: configuración

![Pestaña 6: canales y cambios sin guardar](manual/figuras/p6_configuracion.png)

Marque los canales que quiere usar, edite sus etiquetas y elija el rango del ADC.

| Modo | Rangos disponibles |
| :--- | :--- |
| DIFF | ±0.2, ±1, ±5 y ±10 V |
| RSE | ±5 y ±10 V |

- **Guardar configuración** muestra la lista de cambios y pide confirmación.
- **Revertir cambios** descarta lo que no se ha guardado.
- El indicador dice «Sin cambios» o «● Cambios sin guardar». No se puede grabar con cambios pendientes.
- Si cambia un rango, el programa pregunta aparte si también debe escribirlo en `sensors_config.yaml`. Responda **No** si el cambio es solo para esta sesión.

![Pestaña 6: tiempos, INA114AP, carpeta y referencia](manual/figuras/p6_configuracion_parametros.png)

Más abajo se ajustan el refresco visual, la frecuencia de muestreo (Fs), la tensión de excitación, la resistencia Rg y la carpeta de sesiones. El último cuadro muestra la calibración eléctrica de referencia de CH01: ganancia efectiva 266.5574 y offset −0.0349582 V. Es informativo y no modifica las lecturas.

### 12.1. Límite de velocidad

La tarjeta tiene un solo convertidor que recorre los canales. El límite total es de **250 000 muestras por segundo**: Fs multiplicada por el número de canales activos. Las opciones de la interfaz (hasta 5000 Hz y 14 canales, 70 000 muestras por segundo) quedan por debajo; si una configuración lo superara, el programa no iniciaría la grabación.

### 12.2. Mezcla de rangos (*ghosting*)

Si un canal de ±0.2 V o ±1 V sigue a otro de ±10 V, la entrada puede no asentarse a tiempo y mostrar parte de la señal anterior. Para evitarlo, use rangos parecidos, baje Fs, emplee fuentes de baja impedancia y deje deshabilitados los canales sin conectar.

## 13. Archivos CSV

Cada captura se llama `experimento_ETIQUETA_NNN_FECHA_HORA.csv`. Empieza con líneas de metadatos marcadas con `#`:

```text
# Frecuencia_Muestreo_Fs_Hz,1000
# Rg_Ohmios,1000.0
# Rangos_ADC_V,ai0=10; ai1=10; ai2=10
```

Después viene una fila por muestra:

| Columna | Contenido |
| :--- | :--- |
| `Indice_Muestra` | Número de muestra, desde 0 |
| `Tiempo_Hardware_s` | Índice dividido entre Fs |
| `Voltaje_ai0_DIFF_V` | Canal monitoreado, en voltios |
| `Carga_Instantanea_Ton` | Conversión nominal del canal monitoreado; no calibrada |
| `ai1_DIFF_V`, `ai2_RSE_V`… | Resto de canales activos, en voltios |

Una hora a 1000 Hz genera 3.6 millones de filas. Con tres canales ocupa alrededor de 280 MB, así que compruebe el espacio en disco antes de una captura larga.

## 14. Solución de problemas

| Síntoma | Qué hacer |
| :--- | :--- |
| Aparece «SIMULADOR_USB6210» con la tarjeta conectada | Compruebe el cable y que la tarjeta aparezca en NI MAX; luego pulse **Buscar Tarjeta**. |
| «NI-DAQmx no disponible» en el registro | Instale el controlador NI-DAQmx y reinicie el equipo. |
| «No se pudo leer la tarjeta» | Cierre otros programas que la usen (NI MAX, LabVIEW) y revise el detalle en la pestaña 5. |
| No se puede grabar | Guarde o revierta los cambios de la pestaña 6, cierre el modo análisis y habilite algún canal. |
| «Límite de la tarjeta» | Baje Fs o deshabilite canales. |
| Lecturas cercanas a ±7 V, o que cambian solas, sin sensor | La entrada está al aire. Conecte el sensor o deshabilite el canal. |
| Rizado de 60 Hz | Revise el blindaje, la referencia común y la fuente. El suavizado solo mejora la vista. |
| «Denominador 0/NaN» | El denominador elegido no tiene señal. Cambie los canales de la división. |
| «Linea N: …» al abrir un CSV | El archivo está dañado en esa línea. Trabaje sobre una copia y conserve el original. |
| «La tarjeta no responde» al detener | Espere. El CSV se cierra solo cuando termina la lectura, normalmente en unos segundos. |
| No existe `.venv` | Ejecute de nuevo `instalar_entorno.ps1`. |

## 15. Limitaciones conocidas

- No hay coeficientes mm/V aprobados: los potenciómetros se leen en voltios.
- No hay una curva de carga o presión obtenida con patrón. La referencia de CH01 es una calibración eléctrica.
- La interfaz no avisa automáticamente de la saturación del INA114AP. Vigile los voltajes cercanos al límite de salida del amplificador.
- Los canales se leen uno tras otro. No use el sistema para medir desfases rápidos entre ellos.
