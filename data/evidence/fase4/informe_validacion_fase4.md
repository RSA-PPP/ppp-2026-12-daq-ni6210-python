# Validación de medición puntual — Fase 4

La comparación offline utilizó ventanas históricas de CH01 y CH02 y la captura continua de CH01 a 1000 Hz. Se evaluaron media, mediana, media recortada, media filtrada por IQR, media filtrada por MAD y moda de histograma. Para cada ventana se comparó la estimación perturbada con la media de la señal original; se inyectaron ruido gaussiano equivalente al 25 % de la escala robusta y picos impulsivos en el 1.0 % de las muestras, con amplitud de 10 escalas robustas. El análisis incluyó datos limpios, ruido, picos y perturbación combinada.

El método seleccionado por menor error absoluto normalizado en la condición combinada fue **iqr_filtered_mean** (score 0.0417528; error absoluto medio 953.723 µV). La moda se estimó con histograma de ancho Freedman–Diaconis, por lo que se interpreta como estimador exploratorio y no como reemplazo de un modelo probabilístico de la señal.

Para CH01 se eligió **N = 250 muestras**, equivalente a **0.250 s** a 1000 Hz. Es el menor tamaño evaluado cuya SEM mediana no supera el objetivo configurable de precisión; la SEM observada fue 963.160 µV y la desviación entre estimaciones de ventanas fue 6283.118 µV. El barrido consideró N = 50, 100, 250, 500, 1000, 2000, 5000 muestras.

Los límites recomendados se derivaron del percentil 95 de ventanas CH01 de N=250, con margen multiplicativo 1.10: σ ≤ 0.0582286 V (52.011 µε), IQR ≤ 0.0548391 V (48.984 µε), rango ≤ 0.338709 V y deriva ≤ 0.0405573 V/s (36.227 µε/s). La ventana se rechaza si se incumple cualquiera de estos límites, si el intervalo entre muestras se desvía más de 25 % de 1/fs o si DataEngine reporta muestras descartadas. La auditoría observó 22/22 registros continuos y 0 intervalos por encima de tolerancia; un hueco de 70 ms frente a 1 ms nominal excedería el límite.

La conversión de CH01 usa la ganancia efectiva 266.5574 y el offset de salida -0.0349582 V leídos desde la configuración. Los CSV de salida conservan siempre el voltaje ADC sin corregir junto con el valor convertido, dispersión, N, Fs, estimador y decisión de estabilidad.

La evidencia temporal disponible contiene una sola captura continua. Por ello, los límites son referencias empíricas iniciales de esa captura y deben confirmarse con varias sesiones y condiciones de carga antes de considerarse límites metrológicos definitivos.
