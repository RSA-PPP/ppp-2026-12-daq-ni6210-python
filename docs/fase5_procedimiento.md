# Procedimiento experimental de la Fase 5

Este procedimiento documenta la verificacion de los canales de desplazamiento,
su comportamiento multicanal y el uso de un potenciometro en un ensayo
estructural. La calibracion con coeficientes fisicos solo se debe ejecutar para
el modelo de potenciometro que se haya seleccionado para uso, con un patron de
desplazamiento independiente.

El alcance de esta fase sigue la Fase 5 de `docs/planificacion_rev.md`
(calibracion de desplazamiento y aplicacion estructural). La definicion de
filtrado y diagnostico digital de `docs/planificacion.md` no corresponde a esta
Fase 5.

## Canales y conexion

Los 12 potenciometros se configuran como entradas single-ended RSE, de `ai2` a
`ai15` segun `software/sensors_config.yaml`. La captura multicanal de diafonia
adquiere simultaneamente esos 12 canales. Los canales de deformacion CH01 y
CH02 son diferenciales y no forman parte de esa captura. Se pueden usar despues
en un ensayo estructural conjunto si el montaje lo requiere.

Antes de conectar, verifica el pinout, la referencia comun, la alimentacion de
cada potenciometro y que la salida permanezca dentro del rango electrico
configurado. No supongas que todos los potenciometros tienen el mismo recorrido,
curva o rango util.

## Hallazgos de la PCB prototipo

En las pruebas realizadas, las rutas de potenciometro POT1 (`ai2`), POT3
(`ai3`), POT8 (`ai13`) y POT9 (`ai6`) se reportan como no funcionales en la
PCB de acondicionamiento actual. El diagnostico del operador apunta
posiblemente a soldaduras o pistas abiertas; la causa concreta no se ha
confirmado. Este hallazgo corresponde a la PCB prototipo y **no se debe
describir como una averia de los pines de la NI USB-6210**.

La inyeccion de una señal conocida a entradas desconectadas sirve para
documentar que lectura produce la ruta en esa configuracion; no equivale a una
reparacion ni a una calibracion del sensor.

## Potenciometro observado en el ensayo de Fase 6

El archivo `data/evidence/fase5/experimento_CERO_001_20261218_115657.csv`
registra `ai15_RSE_V` (POT12 segun la configuracion actual) junto con los
canales diferenciales, a 1 kHz durante 107.599 s. En el archivo completo, el
voltaje de `ai15` va aproximadamente de -0.176 a 3.554 V, incluyendo el tramo
inicial cercano a cero. El operador identifica aproximadamente 0.9-3.4 V como
rango del tramo util observado en ese ensayo. Ese intervalo corresponde solo
al potenciometro y montaje de esa prueba; no es un rango universal ni coeficiente
de desplazamiento.

La variacion del potenciometro en ese registro fue manual. El objetivo fue
comprobar sus limites y decidir en que posicion conviene montarlo para que
desplazamientos posteriores queden dentro de una zona util de medida. No fue un
barrido de desplazamiento conocido ni un ensayo metrologico de linealidad.

La serie temporal generada para este archivo permite asociar los cambios con
los instantes del ensayo. El CSV no contiene etiquetas de evento ni una
referencia de desplazamiento en unidades fisicas; por tanto, por si solo no
determina pendiente mm/V ni valida linealidad metrologica respecto al
desplazamiento.

## Estado de checkpoints y evidencias actuales

- **CP 5.1:** no hay coeficientes mm/V aprobados para el potenciometro que se
  instalara en la aplicacion final. La captura de POT12 informa el rango de
  tension de un ensayo concreto, pero no sustituye posiciones de desplazamiento
  medidas con un patron. No actualices la configuracion con coeficientes
  genericos; primero confirma el sensor final y su referencia.
- **CP 5.2:** la captura `experimento_canales_001_20261218_162016.csv` conserva
  los 12 canales RSE durante 1 422 450 muestras a 1 kHz. El operador reporta
  etapas de entradas flotantes e inyeccion compartida. El informe debe añadir
  la secuencia/tiempos de esas etapas y distinguir las rutas de la PCB que no
  funcionaron de los pines de la NI USB-6210.
- **CP 5.3:** este procedimiento define el metodo de banco y una propuesta de
  uso en campo. Para dejar constancia del ensayo de banco, completa la seccion
  de aplicacion con el montaje real, la referencia utilizada, resultados y
  limitaciones. No se afirma una validacion de campo que no se haya ejecutado.

## Actividad 1: capturar puntos de calibracion

No se deben obtener ni actualizar coeficientes para potenciometros genericos o
provisionales que posiblemente no se empleen en la Fase 6. Cuando se seleccione
el sensor que realmente se instalara, mide el desplazamiento con una referencia
fisica independiente (perilla graduada, regla, calibre o micrometro). Registra
su resolucion, toma posiciones distribuidas por el recorrido util, mide en
sentido `up` y `down` y repite ciclos para estimar repetibilidad. No deduzcas
milimetros unicamente a partir del voltaje.

Ejemplo para un punto:

Usa este ejemplo solo si `CH03_POT1` es el modelo/sensor seleccionado para la
aplicacion final y `5.0 mm` es una posicion medida con el patron:

```powershell
.venv\Scripts\python.exe python\scripts\adquirir_potenciometro.py --channel-id CH03_POT1 --displacement-mm 5.0 --direction up --samples 100 --reference-instrument "perilla graduada" --reference-resolution-mm 0.1
```

Repite el comando para cada posicion, direccion y ciclo, reemplazando el canal
y el desplazamiento por los valores medidos. La tasa por defecto procede de
`sampling_rate_hz` en la configuracion; `--rate` la puede sobreescribir.

Se escriben dos archivos locales en `data/raw_samples/`:

- `potentiometer_calibration.csv`: una fila por posicion adquirida, con ID de
  ejecucion, hora, canal fisico, direccion, desplazamiento de referencia,
  instrumento/resolucion, Fs y estadisticas de la ventana.
- `potentiometer_calibration_samples.csv`: una fila por muestra ADC, con los
  mismos identificadores de punto, `sample_index` y voltaje crudo `voltage_v`.

Los archivos de `data/raw_samples/` estan ignorados por Git para evitar subir
datos grandes accidentalmente. Conserva una copia de seguridad de los CSV
experimentales.

## Validacion continua de canales y formato de captura

Para registrar una prueba continua de todos los canales configurados (dos
entradas diferenciales y doce potenciometros RSE) en el formato de la captura
anterior:

```powershell
.venv\Scripts\python.exe python\scripts\capturar_validacion_canales_fase5.py --rate 1000 --duration-seconds 60 --label canales
```

El capturador escribe en `data/raw_samples/` un preambulo de metadatos y una
tabla con `Indice_Muestra`, `Tiempo_Hardware_s`, `Voltaje_ai0_DIFF_V`,
`Carga_Instantanea_Ton`, `ai1_DIFF_V` y una columna de voltaje por cada entrada
RSE, en el orden de canales configurado. La carga se deja vacia si no se entrega
`--load-sensitivity-ton-per-v`; no se debe inferir ni reutilizar una sensibilidad
sin confirmar su calibracion. `--rg-ohms` permite registrar el valor medido de
RG. La escritura usa un hilo separado, una cola acotada y falla explicitamente
si no puede persistir todos los bloques.

Para analizar el CSV experimental ya guardado y generar las graficas:

```powershell
.venv\Scripts\python.exe python\scripts\analizar_validacion_canales_fase5.py --input data\evidence\fase5\experimento_canales_001_20261218_162016.csv
```

El analizador procesa el archivo por bloques y genera en `data/evidence/fase5/`:

- `fase5_validacion_canales_metricas.json`: metadatos, tasa, duracion,
  continuidad de indices/tiempos y estadisticas por entrada.
- `fase5_validacion_canales_resumen.csv`: rango, media, desviacion y porcentaje
  de muestras dentro de bandas descriptivas cercanas a 0, 3 y 5 V.
- `fase5_validacion_canales_resumen_temporal.csv`: estadisticas por ventanas de
  diez segundos.
- `fase5_canales_tiempo_completo.png` y
  `fase5_potenciometros_distribucion.png`: vista de la captura completa y
  ocupacion global de las bandas de voltaje.
- `fase5_potenciometros_timeline.png`: una serie temporal separada para cada
  canal de potenciometro presente en el archivo (una de cada 100 muestras).

La captura del 18 de diciembre contiene 1 422 450 filas a 1 kHz (1422.449 s).
Los indices de muestra y tiempos del archivo son estrictamente consecutivos,
sin huecos detectables en la tabla. Esto acredita integridad interna del CSV,
no demuestra por si solo que el DAQ no perdio conversiones antes de escribir.
La fecha de inicio almacenada es ISO 8601, pero no incluye zona horaria.

En el registro aparecen transiciones breves hacia 3 V y 5 V en varias entradas
RSE. El analizador no clasifica automaticamente esos tramos como flotantes,
sensor conectado o inyeccion compartida: el CSV no contiene marcas temporales
de cada cambio de montaje. Describe en el informe la secuencia observada y
asocia manualmente los tiempos de evento antes de interpretar el acoplamiento.

Para analizar el registro del potenciometro de Fase 6 y producir su grafica
temporal dedicada, ejecuta:

```powershell
.venv\Scripts\python.exe python\scripts\analizar_validacion_canales_fase5.py --input data\evidence\fase5\experimento_CERO_001_20261218_115657.csv --output-dir data\evidence\fase5\analisis_experimento_CERO
```

La comparacion entre voltaje y tiempo documenta el rango observado en ese
ensayo. Los coeficientes de desplazamiento solo se pueden calcular si tambien
se dispone de posiciones fisicas conocidas y sincronizadas para ese mismo
potenciometro.

## Actividad 2: ajustar y revisar la calibracion

Despues de adquirir puntos de desplazamiento fisicamente referenciados para el
potenciometro seleccionado (reemplaza el ID del ejemplo por el del sensor
elegido), ejecuta:

```powershell
.venv\Scripts\python.exe python\scripts\calibrar_potenciometros.py --channel-id CH03_POT1
```

El analizador usa `voltage_mean_v` y `displacement_mm` del CSV resumen. Genera
en `data/evidence/fase5/`:

- `potentiometer_calibration_results.json` y
  `potentiometer_calibration_summary.csv`: pendiente, intercepto, R2,
  no-linealidad, histéresis y repetibilidad cuando hay repeticiones en la misma
  posicion y direccion.
- `potentiometer_calibration_points.csv`: puntos medidos con valor ajustado y
  residuo.
- `chxx_potx_calibracion.png`: curva de calibracion y grafica de residuos.

Revisa los puntos, residuos y repetibilidad antes de usar los coeficientes. El
analizador informa conformidad segun los criterios configurados de R2 e
histeresis; la repetibilidad se reporta aparte y aun requiere una decision
experimental documentada. Solo despues de aprobar el resultado:

```powershell
.venv\Scripts\python.exe python\scripts\calibrar_potenciometros.py --channel-id CH03_POT1 --update-config
```

La opcion actualiza unicamente ese canal y deja un respaldo
`software/sensors_config.yaml.bak`. Si los criterios automaticos no se cumplen,
la configuracion no se actualiza.

## Actividad 3: captura de diafonia con los 12 canales

El capturador pide, para cada canal fuente, fijar los canales victima, medir una
linea base simultanea y luego mover solo la fuente mientras conserva todos los
demás potenciometros inmoviles. Por defecto hace un ensayo con cada uno de los
12 canales como fuente y evalua los otros 11 como victimas. El CSV conserva
todas las muestras crudas de los 12 canales para ambas fases:

Los canales se adquieren en una misma tarea multicanal, pero la NI USB-6210
multiplexa sus entradas analogicas; no son 12 ADC con conversion exactamente
simultanea. Por eso el movimiento se hace lentamente y el analisis se usa para
detectar acoplamientos de baja frecuencia, no para estudiar desfases rapidos
entre canales.

```powershell
.venv\Scripts\python.exe python\scripts\capturar_potenciometros_multicanal.py
```

Para ensayar solo algunas fuentes y declarar victimas concretas:

```powershell
.venv\Scripts\python.exe python\scripts\capturar_potenciometros_multicanal.py --source-ids CH03_POT1 CH06_POT4 --victim-ids CH04_POT2 CH05_POT3 CH07_POT5
```

El archivo `data/raw_samples/potentiometers_multichannel_crosstalk.csv` tiene
una fila por instante y columnas `CHxx_POTx_V` para los 12 canales, mas
`run_id`, `trial_index`, fuente, victimas, fase (`baseline`/`movement`), Fs,
indice de muestra y tiempo de fase. Las adquisiciones de fases distintas se
separan deliberadamente: las pausas de operador no son muestras continuas.
`--replace` reemplaza explicitamente el CSV; sin esa opcion, agrega otra sesion
si el encabezado coincide.

Este esquema conserva la etiqueta de cada fase para calcular diafonia y por eso
es deliberadamente distinto del CSV crudo continuo. Para la captura tabular
compatible con `experimento_canales_001_20261218_162016.csv`, utiliza
`capturar_validacion_canales_fase5.py`; no mezcles ambos tipos de tabla en el
mismo archivo.

Analiza y grafica la captura:

```powershell
.venv\Scripts\python.exe python\scripts\analizar_diafonia_potenciometros.py
```

Se generan `fase5_diafonia_resumen.csv`, una figura de series temporales por
ensayo y una matriz de indicadores de acoplamiento por sesion en
`data/evidence/fase5/`. La pendiente V/V y su expresion en dB son indicadores
descriptivos, no un veredicto automatico: revisa el montaje y confirma que las
victimas permanecieron mecanicamente inmoviles.

## Actividad 4: aplicar la medicion puntual

Despues de actualizar la calibracion de un canal, usa el procedimiento de Fase
4 para adquirir una lectura puntual en una posicion conocida. Por ejemplo:

```powershell
.venv\Scripts\python.exe python\scripts\fase4_medicion_puntual.py --mode live --pot-channel CH03_POT1 --reference-displacement-mm 5.0
```

El resultado conserva voltaje crudo, valor convertido, dispersion, parametros
de ventana/estimador, estabilidad y error respecto a la posicion fisica
indicada. La referencia en milimetros debe provenir de la escala mecanica, no
del voltaje.

Los umbrales de estabilidad del perfil de Fase 4 se estimaron con CH01; no los
consideres automaticamente validados para potenciómetros. Antes de concluir
aceptacion, define limites adecuados para cada canal usando sus ventanas
repetidas, y pasa esos limites por las opciones `--max-std-v`,
`--max-iqr-v`, `--max-range-v` y `--max-trend-v-per-s`.

## Actividad 5: ensayo estructural y aplicacion

Usa un montaje de banco que aplique un desplazamiento/apertura conocido y
repetible. Si la configuracion lo permite, registra simultaneamente
desplazamiento (potenciometro) y deformacion (CH01/CH02 diferencial). Para cada
ciclo documenta:

- Estructura, ubicacion, montaje y canal/sensor.
- Referencia mecanica, resolucion, posiciones y secuencia de carga/descarga.
- Configuracion DAQ, tasa, ventana, estimador y criterios de estabilidad.
- Datos crudos, valores convertidos, error frente a referencia y repeticiones.
- Limitaciones, incertidumbre, condiciones de rechazo y cualquier fallo.

Para proponer uso en campo, describe el montaje, rango esperado, proteccion
mecanica/ambiental, metodo de referencia, procedimiento de lectura y
limitaciones. Presenta esto como procedimiento propuesto hasta que exista una
validacion de campo real.
