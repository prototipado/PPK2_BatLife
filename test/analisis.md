# Análisis de ensayos con hardware real (PPK2)

Datos presentes en las carpetas de ensayo.
Gráficas y cifras reproducibles con `python test/generar_analisis.py`.

## 1. Cargas resistivas

Se compara la corriente media exportada con I = V/R nominal. V es la consigna del PPK2, sin medición de tensión en la carga. R aparente = V/I. El error medio es la media aritmética de los errores porcentuales por punto.

| Carga | Puntos | I medida (mA) | R aparente (Ω) | Error medio | Rango de error | Vida integrada (h) |
|---|---:|---:|---:|---:|---:|---:|
| 100R | 41 | 31.8599–42.7918 | 98.0–100.4 | +0.92% | -0.44% a +2.02% | 66.20 |
| 1k | 41 | 3.2870–4.3688 | 961.4–975.6 | +3.20% | +2.50% a +4.02% | 645.72 |
| 10k | 41 | 0.3163–0.4199 | 10003.1–10139.4 | -0.78% | -1.37% a -0.03% | 6715.35 |
| 50k | 41 | 0.0655–0.0852 | 48841.3–49288.3 | +1.81% | +1.44% a +2.37% | 32745.82 |
| 70k | 41 | 0.0478–0.0622 | 66789.5–67528.4 | +4.08% | +3.66% a +4.81% | 44862.37 |
| 100k | 41 | 0.0318–0.0417 | 100388.4–100926.5 | -0.62% | -0.92% a -0.39% | 67074.06 |

![Error y resistencia aparente](graficas_analisis/resistencias.png)

Los ensayos se realizaron tras actualizar la aplicación Nordic. No se registró la versión del firmware.

La consigna y la resistencia nominal aportan incertidumbre. Para atribuir las diferencias al PPK2 se necesitan medidas independientes de tensión y resistencia.

## 2. Ensayo LiPo y gauge

El barrido exporta 115 puntos, de 4.200 a 2.500 V de consigna. El gauge registra 79 muestras durante 392.1 s. Sus tensiones VCell y las consignas PPK2 son distintas. No hay una marca temporal común en el CSV del barrido para sincronizarlos exactamente.

El historial registra UVP y DIS FET desactivado a las 13:19:46.
Antes de UVP, a las 13:19:43, VCell = 2.6184 V y corriente = -27.1875 mA. En la primera muestra posterior, a las 13:19:48, VCell = 2.6544 V y corriente = -0.3125 mA.
En el barrido PPK2, el primer punto con corriente inferior a 1 mA que se mantiene por debajo de ese umbral está en 2.625 V de consigna (0.123 mA). No se conoce el instante exacto de corte entre niveles.
La tensión VCell puede recuperarse después de desconectar la descarga. Los puntos posteriores a UVP se incluyen en las gráficas y no representan consumo con la carga conectada. La curva PPK2 presenta una discontinuidad alrededor de 3,54–3,56 V. Sin una referencia simultánea de tensión y corriente no puede determinarse su causa.
La integral trapezoidal del registro del gauge da 3.36 mAh de descarga, incluyendo el período posterior a UVP. No representa la capacidad química medida de la celda.

![Registro del gauge y UVP](graficas_analisis/gauge_uvp.png)

![Corrientes frente a tensión y SOC](graficas_analisis/lipo_corriente.png)

El modelo del JSON estima 60.22 h integradas y 51.19 h por el método simple, con 2600 mAh nominales. El corte configurado es 3.20 V. La estimación requiere revisar la cobertura de SOC y el corte efectivo por UVP antes de usarla como autonomía real.

Advertencias del barrido: Se eliminaron puntos SOC duplicados.

La comparación de la gráfica se hace por tensión, con frecuencias de muestreo y puntos de medida distintos. El barrido disponible carece de traza temporal detallada, por lo que no se puede fechar el corte del PPK2 con precisión.
