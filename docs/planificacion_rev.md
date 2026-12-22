# Planificación de Prácticas Preprofesionales

**Proyecto:** Desarrollo y caracterización de un sistema de adquisición para medición de deformaciones y desplazamientos con NI USB-6210 y Python.

## 1. Antecedentes y justificación técnica

### Contexto del sistema

Se dispone de una tarjeta de acondicionamiento analógico destinada a trabajar conjuntamente con una tarjeta de adquisición National Instruments NI USB-6210. El sistema incorpora dos canales para puentes de Wheatstone con galgas extensométricas, acondicionados mediante amplificadores de instrumentación INA114AP, y catorce canales para señales analógicas de sensores potenciométricos u otros transductores compatibles.

El propósito principal del sistema es su utilización en bancos de ensayo de estructuras y sistemas experimentales en los que sea necesario medir deformaciones y desplazamientos. Su arquitectura también permite aplicaciones de campo, por ejemplo, mediciones puntuales de apertura o evolución de grietas en edificaciones y otras estructuras, siempre que los transductores empleados sean compatibles con los rangos eléctricos del acondicionamiento y de la NI USB-6210.

La NI USB-6210 proporciona la interfaz de adquisición y digitalización, mientras que el software en Python deberá encargarse de la configuración de canales, adquisición, tratamiento estadístico de las muestras, conversión a unidades de ingeniería, calibración, diagnóstico y almacenamiento de resultados.

### Condiciones técnicas y aspectos por caracterizar

- **Ganancia y constante de transducción:** La ganancia nominal de los INA114AP puede calcularse a partir de la resistencia de ajuste RG. Sin embargo, el valor teórico no sustituye la caracterización experimental. El trabajo deberá verificar en banco la respuesta real del canal completo y determinar o validar la constante de transducción que relacione la señal adquirida con la magnitud física medida.

- **Configuración de entradas analógicas:** Los dos canales destinados a galgas extensométricas se utilizarán en configuración diferencial, empleando cada uno sus dos terminales físicos correspondientes. Los demás canales trabajarán en configuración single-ended. La asignación física deberá documentarse y verificarse experimentalmente en la NI USB-6210.

- **Mediciones predominantemente puntuales:** El uso principal no corresponde a un sistema de registro continuo. Para cada medición se adquirirá una ventana de muestras y se evaluarán métodos de estimación representativa, como promedio, mediana, moda u otros procedimientos estadísticos adecuados. La selección del método, número de muestras y frecuencia de adquisición deberá justificarse mediante ensayos.

- **Modo de registro temporal complementario:** Además de las lecturas puntuales, se implementará y evaluará un modo de registro temporal configurable para ensayos en los que sea necesario observar la evolución de deformaciones o desplazamientos. Los parámetros de muestreo y almacenamiento se establecerán de acuerdo con las capacidades de la tarjeta y los resultados experimentales.

- **Saturación y límites de operación:** La detección de saturación no deberá basarse únicamente en el rango máximo de entrada de la NI USB-6210. En los canales acondicionados, el amplificador puede alcanzar sus límites de salida antes que la DAQ. El trabajo deberá caracterizar estos límites y establecer por software umbrales específicos por canal.

- **Calibración y trazabilidad:** Los coeficientes de calibración, ceros, ganancias efectivas, constantes de transducción y demás parámetros deberán almacenarse fuera del código fuente, de manera que puedan modificarse o actualizarse sin alterar la lógica del programa.

### Propuesta de solución

La práctica comprende la revisión del hardware existente, el desarrollo de una aplicación modular en Python utilizando NI-DAQmx, la caracterización experimental de los canales, el desarrollo del procedimiento de medición puntual, la implementación de un modo de registro temporal y la validación integral del sistema en banco.

El objetivo no es imponer a priori un algoritmo de procesamiento, sino determinar experimentalmente una estrategia de medición adecuada para las características del hardware y las aplicaciones estructurales previstas.

## 2. Objetivos

### Objetivo general

Desarrollar, caracterizar y validar experimentalmente un sistema de adquisición en Python basado en la NI USB-6210 para la medición de deformaciones y desplazamientos mediante puentes de Wheatstone y transductores analógicos, orientado principalmente a bancos de ensayo estructural y complementariamente a mediciones de campo.

### Objetivos específicos

1. Revisar y documentar el hardware de acondicionamiento, la asignación física de canales y la configuración diferencial/single-ended utilizada.
2. Calcular la ganancia nominal de los amplificadores INA114AP y caracterizar experimentalmente la ganancia efectiva y la constante de transducción de los canales de deformación.
3. Desarrollar una arquitectura modular en Python con configuración externa de canales, parámetros de adquisición y constantes de calibración.
4. Diseñar y evaluar un procedimiento de medición puntual basado en ventanas de muestras, comparando estadísticamente métodos de estimación y rechazo de valores atípicos.
5. Implementar un modo configurable de registro temporal para ensayos que requieran observar la evolución de la señal.
6. Caracterizar por software los límites operativos, saturación, desconexiones y condiciones anómalas de cada tipo de canal.
7. Validar el sistema mediante ensayos controlados de deformación y desplazamiento, documentando repetibilidad, linealidad, estabilidad y criterios de uso.

## 3. Plan de trabajo (144 horas)

La RSA proporcionará acceso a una rama de un repositorio en GitHub, con el fin de controlar el avance en el desarrollo de las prácticas preprofesionales. En dicha rama, todos los scripts y archivos de configuración deberán subirse mediante commits atómicos, cada uno correspondiente a un único cambio lógico y acompañado de un mensaje claro y descriptivo.

### Fase 1: Revisión del hardware, mapeo de canales y entorno NI-DAQmx

- **Duración:** 15 horas.
- **Objetivo:** Documentar la arquitectura eléctrica existente y establecer una base verificable para el desarrollo.

**Actividades técnicas:**

1. Revisión de esquemas y tarjeta de acondicionamiento: alimentación, excitación de puentes, INA114AP, conectores y señales disponibles.
2. Identificación y documentación de los dos canales de galgas en configuración diferencial y de los restantes canales en configuración single-ended.
3. Cálculo de la ganancia nominal de cada INA114AP a partir del valor de RG, sin asumir que este valor representa por sí solo la respuesta real del sistema.
4. Medición en banco de tensiones de alimentación, excitación, cero y rangos de salida del acondicionamiento.
5. Instalación y verificación de NI-DAQmx y nidaqmx-python; identificación programática de la NI USB-6210 y sus recursos.

**Checkpoints medibles para revisión:**

- **CP 1.1:** Mapa físico y funcional de canales verificado.
- **CP 1.2:** Memoria de cálculo de ganancias nominales y mediciones eléctricas iniciales.
- **CP 1.3:** Script de diagnóstico de la NI USB-6210 operativo.

### Fase 2: Arquitectura de software y configuración externa

- **Duración:** 24 horas.
- **Objetivo:** Implementar una base de software modular, reproducible y configurable.

**Actividades técnicas:**

1. Diseño de módulos para dispositivo DAQ, canales, configuración, adquisición, procesamiento, calibración y almacenamiento.
2. Creación de un archivo JSON con asignación física, tipo de conexión, rango, unidades, constantes y parámetros de adquisición.
3. Implementación separada de modos de medición puntual y registro temporal.
4. Validación de rangos, asignaciones físicas y conflictos de recursos antes de iniciar una tarea NI-DAQmx.
5. Implementación de almacenamiento de datos brutos, resultados procesados y metadatos de cada sesión.

**Checkpoints medibles para revisión:**

- **CP 2.1:** Configuración externa funcional sin parámetros críticos hardcoded.
- **CP 2.2:** Tareas NI-DAQmx creadas correctamente para canales diferenciales y single-ended.
- **CP 2.3:** Arquitectura documentada y repositorio reproducible.

### Fase 3: Caracterización de canales de deformación y constante de transducción

- **Duración:** 24 horas.
- **Objetivo:** Caracterizar experimentalmente los canales de puentes de Wheatstone y establecer la conversión confiable a deformación.

**Actividades técnicas:**

1. Equilibrado y verificación de los puentes de Wheatstone en condiciones conocidas.
2. Caracterización experimental de la ganancia efectiva del canal mediante estímulos eléctricos o mecánicos controlados.
3. Determinación y validación de la constante de transducción del conjunto sensor-puente-acondicionador-DAQ.
4. Implementación de cero/tara y conversión de tensión a deformación utilizando los parámetros obtenidos en calibración.
5. Caracterización de linealidad, repetibilidad, offset, deriva y límites reales de salida del amplificador.
6. Definición de umbrales de saturación por software a partir de los límites reales del acondicionamiento, no únicamente del rango de la DAQ.

**Checkpoints medibles para revisión:**

- **CP 3.1:** Curvas experimentales de calibración de ambos canales.
- **CP 3.2:** Constantes de transducción documentadas y almacenadas en configuración.
- **CP 3.3:** Detección de saturación coherente con el hardware real.

### Fase 4: Desarrollo y evaluación de la medición puntual

- **Duración:** 24 horas.
- **Objetivo:** Determinar experimentalmente un procedimiento robusto para obtener una lectura representativa a partir de una ventana de muestras.

**Actividades técnicas:**

1. Adquisición de ventanas configurables variando frecuencia de muestreo y número de muestras.
2. Cálculo y comparación de promedio, mediana, moda cuando sea aplicable, desviación estándar, dispersión y otros estimadores útiles.
3. Evaluación de sensibilidad a ruido, valores atípicos y pequeñas perturbaciones de la señal.
4. Determinación experimental del tamaño de ventana y método de estimación más adecuados para cada tipo de medición.
5. Implementación de criterios de estabilidad que permitan indicar cuándo una lectura puntual es aceptable.
6. Registro conjunto del valor final, dispersión, número de muestras y parámetros utilizados.

**Checkpoints medibles para revisión:**

- **CP 4.1:** Informe comparativo de métodos estadísticos.
- **CP 4.2:** Procedimiento de medición puntual implementado y configurable.
- **CP 4.3:** Criterios cuantitativos de estabilidad y repetibilidad definidos.

### Fase 5: Calibración de canales de desplazamiento y aplicación estructural

- **Duración:** 24 horas.
- **Objetivo:** Caracterizar los canales analógicos destinados a desplazamiento y validar su utilización en bancos de ensayo y mediciones de campo.

**Actividades técnicas:**

1. Calibración de transductores potenciométricos mediante desplazamientos conocidos en banco.
2. Determinación de pendiente, intercepto, linealidad, repetibilidad e histéresis cuando corresponda.
3. Verificación de interferencia entre canales y comportamiento con múltiples entradas conectadas.
4. Aplicación del procedimiento de medición puntual desarrollado en la fase anterior.
5. Ensayo representativo de medición de desplazamiento/deformación estructural y planteamiento de aplicación a medición de grietas en campo.

**Checkpoints medibles para revisión:**

- **CP 5.1:** Coeficientes de calibración obtenidos y almacenados externamente.
- **CP 5.2:** Ensayo multicanal documentado.
- **CP 5.3:** Procedimiento de aplicación en banco y campo documentado.

### Fase 6: Registro temporal, diagnóstico y validación integral

- **Duración:** 21 horas.
- **Objetivo:** Incorporar capacidades complementarias de registro y diagnóstico y validar el sistema completo.

**Actividades técnicas:**

1. Implementación de registro temporal configurable, independiente del modo principal de medición puntual.
2. Evaluación de tasas de muestreo, almacenamiento y duración de registro apropiadas para las aplicaciones previstas.
3. Implementación de diagnóstico de saturación, desconexión, lecturas fuera de rango y condiciones anómalas.
4. Comparación entre datos brutos y procesados para evitar que el filtrado o promediado oculte fenómenos relevantes.
5. Pruebas integrales con varios canales y verificación de estabilidad del software y del enlace USB durante sesiones representativas de ensayo.

**Checkpoints medibles para revisión:**

- **CP 6.1:** Modo de registro temporal operativo y configurable.
- **CP 6.2:** Diagnóstico de canales validado mediante fallos inducidos.
- **CP 6.3:** Prueba integral multicanal completada sin pérdida atribuible al software.

### Fase 7: Documentación, manual de operación e informe final

- **Duración:** 12 horas.
- **Objetivo:** Consolidar los procedimientos, resultados experimentales y software desarrollado.

**Actividades técnicas:**

1. Elaboración del manual de conexión, configuración, calibración y medición.
2. Documentación del procedimiento de determinación de constantes de transducción y actualización de parámetros.
3. Guía para medición puntual, registro temporal, diagnóstico y solución de problemas.
4. Documentación de una aplicación típica en banco estructural y de los criterios para una medición puntual de grietas en campo.
5. Preparación del informe técnico final y organización del repositorio de código.

**Checkpoints medibles para revisión:**

- **CP 7.1:** Manual de operación y calibración.
- **CP 7.2:** Repositorio documentado y reproducible.
- **CP 7.3:** Informe técnico final con resultados y conclusiones experimentales.

## 4. Resumen de fases y cronograma semanal (144 horas)

El plan de trabajo comprende 144 horas distribuidas en bloques semanales a lo largo de 10.5 semanas para un seguimiento exhaustivo de avances mediante checkpoints cuantitativos:

| Fase | Semanas | Horas | Enfoque principal |
|---|---|---:|---|
| Fase 1 | Semana 1 | 15 h | Hardware, mapeo de canales y NI-DAQmx |
| Fase 2 | Semanas 2-3 | 24 h | Arquitectura de software y configuración |
| Fase 3 | Semanas 3-5 | 24 h | Puentes de Wheatstone y constante de transducción |
| Fase 4 | Semanas 5-6 | 24 h | Medición puntual y tratamiento estadístico |
| Fase 5 | Semanas 7-8 | 24 h | Calibración de desplazamiento y aplicación estructural |
| Fase 6 | Semanas 8-10 | 21 h | Registro temporal, diagnóstico y validación integral |
| Fase 7 | Semanas 10-11 | 12 h | Documentación e informe final |
| **Total** | **~10,5 semanas** | **144 h** | |

## 5. Entregables y criterios de éxito de la pasantía

- **Memoria técnica de hardware y mapeo de canales:** Asignación física verificada, configuración diferencial/single-ended, ganancias nominales y rangos eléctricos medidos.

- **Software modular en Python:** Adquisición mediante NI-DAQmx, configuración externa, medición puntual, registro temporal, conversión de unidades y almacenamiento.

- **Caracterización y calibración de canales:** Ganancia efectiva, constantes de transducción, ceros, coeficientes de desplazamiento, linealidad, repetibilidad y límites operativos.

- **Procedimiento de medición puntual:** Método seleccionado a partir de ensayos comparativos de ventanas de muestras y estimadores estadísticos, con criterios de estabilidad documentados.

- **Modo de registro temporal:** Registro configurable para ensayos que requieran evolución temporal, manteniendo disponibles los datos brutos para análisis posterior.

- **Sistema de diagnóstico:** Detección de saturación basada en los límites reales del acondicionamiento, lecturas fuera de rango y desconexiones.

- **Manual e informe final:** Procedimientos de conexión, calibración, operación en banco, aplicación de campo, solución de problemas y resultados de validación.

## 6. Consideraciones de diseño

Los valores definitivos de frecuencia de muestreo, tamaño de ventana, método estadístico, filtrado, umbrales de saturación y criterios de aceptación no se fijan como supuestos iniciales. Su determinación forma parte del trabajo experimental y deberá estar respaldada por los resultados obtenidos durante la caracterización y validación.

El sistema deberá conservar siempre la posibilidad de acceder a las mediciones originales en voltios, de forma que cualquier procesamiento, promediado, calibración o conversión a unidades de ingeniería sea trazable y pueda ser revisado posteriormente.