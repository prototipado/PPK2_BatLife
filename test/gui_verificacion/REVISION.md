# Guía de revisión visual (para modelo con visión)

Esta carpeta contiene la verificación de la GUI **con PPK2 real en COM9**, no con `--mock`.
Generada por `test/gui_hw_verify.py`. Abierto `index.html` se ven todas las capturas en galería.

Resumen: 20 capturas de ventana, 60 PNG de figuras matplotlib, 0 fallos de captura.
Archivo `demo_manifest.jsonl` tiene una línea por captura con `file`, `graphs`, `ok` y `error`.

## Cómo se hizo el banco

El usuario cambió la resistencia manualmente en dos puntos, sincronizados con archivos en `senales/`:

1. **100 Ω** → captura activa (corriente esperada ~37 mA a 3,7 V).
2. Espero `swap_a_10k.go` → **10 kΩ** → captura de sleep (~0,37 mA) y barridos escalonado, rápido y rampa.
3. Espero `swap_a_100k.go` → **100 Ω** → barrido de comparación y cierre.

La salida del PPK2 se apagó antes de cada cambio de resistencia y se volvió a encender después.

## Capturas, en orden

| # | Archivo | Qué debe verse |
|---|---|---|
| 01 | `01_inicio.png` | Ventana inicial, sin conectar, gráficos vacíos. |
| 02 | `02_conectado_100ohm.png` | Estado conectado a COM9, sin modo simulación. |
| 03 | `03_configurado_100ohm.png` | Li-Ion 2600 mAh, 1 celda, corte 3,2 V, salida 3,7 V. |
| 04 | `04_activo_en_curso_100ohm.png` | Barra de progreso de captura activa y curva creciendo. |
| 05 | `05_activo_completo_100ohm.png` | Curva activa de ~37 mA con ruido/resolución real. |
| 06 | `06_sleep_10kohm_config.png` | Configuración previa a la captura de sleep con 10 kΩ. |
| 07 | `07_sleep_en_curso_10kohm.png` | Progreso de captura de sleep. |
| 08 | `08_sleep_completo_10kohm.png` | Curva de sleep ~0,37 mA (escala µA/mA coherente). |
| 09 | `09_soc_vida_mixto.png` | Gráfico SOC/vida combinando activo 100 Ω y sleep 10 kΩ. |
| 10 | `10_barrido_escalonado_10kohm.png` + `graf_barrido_iv_10.png`, `graf_barrido_vida_10.png` | Resultado del barrido escalonado: curva I–V y curva de vida. |
| 11 | `11_barrido_rapido_10kohm.png` + `graf_barrido_iv_11.png`, `graf_barrido_vida_11.png` | Modo rápido, mismos ejes y leyenda. |
| 12 | `12_barrido_rampa_10kohm.png` + `graf_barrido_iv_12.png`, `graf_barrido_vida_12.png` | Rampa comprimida con posibles anomalías marcadas. |
| 13 | `13_aviso_brownout.png` | Diálogo con el texto exacto del aviso de brownout (no se ejecutó). |
| 14 | `14_barrido_pre_100ohm.png` | Estado antes del barrido de comparación con 100 Ω. |
| 15 | `15_barrido_escalonado_100ohm.png` + `graf_barrido_iv_15.png`, `graf_barrido_vida_15.png` | Mismo barrido con 100 Ω: la curva I–V debe estar ~100× por encima de la de 10 kΩ. |
| 16 | `16_estado_final.png` | Salida apagada y dispositivo desconectado/estado final. |

Los PNG `graf_activo_NN.png`, `graf_sleep_NN.png` y `graf_soc_NN.png` son la figura matplotlib
de cada panel, guardada directamente a 150 dpi (más legible que la captura de pantalla).

## Qué validar visualmente

- Que los gráficos no estén vacíos, que los ejes tengan unidades y que las leyendas no se solapen.
- Que la escala de corriente del activo (100 Ω) y del sleep (10 kΩ) difiera en ~100×, con la forma de onda coherente en cada caso.
- Que los tres modos de barrido (escalonado, rápido, rampa) ploten **I–V** y **vida** con datos reales y no con la curva simulada del demo.
- Que el aviso de brownout muestre literalmente:
  > Llevar el DUT a brownout puede corromper memoria no volátil si escribe en ese momento
- Que no haya texto cortado en 1920×1080.

## Limitación conocida que puede verse en los gráficos

El PPK2 tiene un salto de calibración de ~+23 % en su rango sub-mA (alrededor de 0,39–0,4 mA).
Con 10 kΩ, los puntos de 3952 y 4100 mV del barrido se ven altos (0,487 y 0,504 mA en vez de
0,395 y 0,410 mA). Es una característica del equipo, no un fallo de ploteo: el mismo punto con
100 Ω da 40,45 mA (correcto). Detalle completo en `../analisis.md`.

## Notas técnicas

- Al cerrar las ventanas de resultado del barrido, customtkinter dejó mensajes
  `TclError: bad window path name .!sweepresultwindow...` en la consola. Son callbacks
  diferidos después de destruir la ventana; no afectaron ninguna captura
  (`0 fallos` en el manifiesto). Vale revisar si conviene cancelar esos `after()` al cerrar.
