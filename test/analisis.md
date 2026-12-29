# Análisis de ensayos con hardware real (PPK2)

Este documento resume los resultados obtenidos con un **Nordic Power Profiler Kit II (PPK2)** físico en dos bloques:
1. **Barridos escalonados con resistencias conocidas (`50 Ω` a `100 kΩ`)** — en `test/50R/`, `test/100R/`, `test/1k/`, `test/10k/`, `test/50k/` y `test/100k/`.
2. **Rampa de descarga simulada de LiPo (`4,2 → 2,5 V`) comparada con fuel gauge MAX** — en `test/test_lipo/`.

---

## 1. Barridos escalonados con resistencias (`50 Ω` – `100 kΩ`)

Todos los ensayos se ejecutaron desde la GUI en modo **Escalonado** (`20` puntos SOC desde `100 %` hasta `4 %`, perfil `LiIon.csv`, `0` avisos y `0` anomalías reportadas).

### Resumen comparativo vs Ley de Ohm (`I = V / R`)

| Carpeta | R nominal | Rango V (mV) | I teórica (mA) | I medida (mA) | R medida (Ω) | Error medio | Rango error | Vida integrada | Vida simple |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `50R` | 50 Ω | 3254–4094 | 65,08–81,88 | 127,72–158,08 | 25,5–25,9 Ω | **+94,07 %** | +92,9 % .. +96,3 % | 17,27 h | 15,79 h |
| `100R` | 100 Ω | 3260–4099 | 32,60–40,99 | 34,07–43,00 | 95,2–95,8 Ω | **+4,64 %** | +4,40 % .. +5,03 % | 63,99 h | 58,05 h |
| `1k` | 1 kΩ | 3261–4100 | 3,261–4,100 | 3,364–4,212 | 969,4–975,0 Ω | **+2,89 %** | +2,57 % .. +3,16 % | 650,18 h | 592,57 h |
| `10k` | 10 kΩ | 3261–4100 | 0,326–0,410 | 0,331–0,554 | 7,36–9,90 kΩ | **+8,14 %** | +1,01 % .. +35,79 % | 6 312 h | 4 509 h |
| `50k` | 50 kΩ | 3261–4100 | 0,065–0,082 | 0,078–0,095 | 41,8–42,9 kΩ | **+17,80 %** | +16,56 % .. +19,75 % | 28 392 h | 26 102 h |
| `100k` | 100 kΩ | 3261–4100 | 0,033–0,041 | 0,033–0,056 | 72,8–99,6 kΩ | **+18,58 %** | +0,39 % .. +37,42 % | 58 024 h | 44 946 h |

### Hallazgos por carga y cambios de rango del PPK2

1. **`100R` (100 Ω) y `1k` (1 kΩ) — comportamiento lineal:**
   - Ambas muestran una resistencia medida muy estable en todo el recorrido: `95,2–95,8 Ω` (`+4,6 %`) y `969–975 Ω` (`+2,9 %`).
   - La diferencia entre vida integrada y simple (`+9,7 %` a `+10,2 %`) es la esperable por la variación de corriente con la tensión del perfil LiIon.

2. **`10k` (10 kΩ) — salto exacto de +35 % en ~395 µA:**
   - De `3261` a `3942 mV` (`0,326–0,394 mA`, 16 puntos): error **`+1,01 %` a `+1,57 %`** (`R_meas = 9,85–9,90 kΩ`).
   - De `3991` a `4100 mV` (`0,399–0,410 mA`, 4 puntos): error **`+35,03 %` a `+35,79 %`** (`R_meas = 7,36–7,41 kΩ`).

3. **`100k` (100 kΩ) — salto exacto de +35 % en ~37 µA:**
   - De `3261` a `3705 mV` (`0,0326–0,0370 mA`, 10 puntos): error **`+0,39 %` a `+1,10 %`** (`R_meas = 98,9–99,6 kΩ`).
   - De `3747` a `4100 mV` (`0,0375–0,0410 mA`, 10 puntos): error **`+35,43 %` a `+37,42 %`** (`R_meas = 72,8–73,8 kΩ`).

4. **`50k` (50 kΩ) — sobrelectura constante (+17,8 %):**
   - Los 20 puntos (`65–82 µA`) caen dentro del mismo rango de autorango y devuelven `41,8–42,9 kΩ` (`+16,6 %` a `+19,8 %`), de forma muy uniforme.

5. **`50R` (50 Ω) — factor ~1,94× constante (`R_meas ≈ 25,8 Ω`):**
   - Todos los 20 puntos miden `127,7–158,1 mA` para `3254–4094 mV`, es decir **`R_meas = 25,5–25,9 Ω`** de forma perfectamente lineal.
   - Conviene verificar físicamente si la carga conectada en ese ensayo era efectivamente una sola resistencia de `50 Ω` o dos en paralelo (`25 Ω`). Si fuera efectivamente `50 Ω`, indicaría una fuerte descalibración del rango de corriente alta (`> 50 mA`) de esta unidad PPK2 (en `100R`, justo por debajo de `45 mA`, el error es solo `+4,6 %`).

### Conclusión sobre los rangos de autorango

Los saltos casi idénticos de **`+35 %`** observados en dos décadas distintas (`~37 µA` en `100k` y `~395 µA` en `10k`) confirman que el desajuste proviene del **autorango / calibración interna del PPK2** (no de la GUI ni de la regulación de tensión). El software reproduce los valores entregados por `ppk2-api` de forma estable, sin errores de protocolo ni anomalías falsas.

---

## 2. Ensayo `test_lipo` con descarga simulada y gauge

### Archivos y condiciones

El PPK2 programó una rampa de 4,2 a 2,5 V a 0,5 mV/s. La duración nominal es 3.400 s. El JSON registra el voltaje programado, la corriente y el tiempo relativo. `barrido_descarga_curva.csv` contiene la traza y `barrido_descarga.csv` resume los tramos SOC. El perfil seleccionado usa una capacidad nominal de 2.600 mAh y un corte configurado de 2,0 V.

El gauge registró 553 muestras en `graphs_20261228_164924.csv`, desde 15:52:40,894 hasta 16:49:22,343. Su intervalo abarca 3.401,449 s. `history.csv` registra R_LOAD ON a las 15:52:11 y el cambio de protección a las 16:40:23. Las corrientes negativas del gauge indican descarga. Para comparar magnitudes se usa su valor absoluto.

![Corriente frente a voltaje del PPK2](test_lipo/barrido_iv.png)

![Registro del gauge](test_lipo/graphs_20261228_164928.png)

### Activación de UVP

| Registro | Tiempo | VCell o voltaje programado | Corriente |
|---|---:|---:|---:|
| Gauge, última muestra con carga antes de UVP | 16:40:20,936 | 2,7392 V | −28,125 mA |
| Historial, UVP y DIS FET desactivado | 16:40:23 | Sin lectura de tensión | Sin lectura de corriente |
| Gauge, primera muestra de corriente baja | 16:40:26,407 | 2,7409 V | −0,3125 mA |
| PPK2, transición sostenida a corriente baja | 2.858,5 s relativos | 2,771 V | 0,131 mA |

El historial indica `+UVP -DIS FET | UVP, CHG FET` con `Prot=0x0008`. La corriente del gauge cae aproximadamente un 98,9 % entre las dos muestras indicadas. La resolución temporal del gauge sitúa la transición entre esas muestras. El promedio `AvgCurrent` de la primera muestra de baja corriente todavía marca −14,0625 mA por el filtrado.

El PPK2 muestra una caída sostenida cerca de 2,771 V programados. La diferencia respecto a VCell inmediatamente antes del evento es de unos 32 mV. El tiempo de la traza es relativo y no tiene una marca absoluta de inicio. Si se alinean los inicios del registro del gauge y de la rampa, las transiciones quedan a pocos segundos entre sí. La sincronización exacta requiere una marca común. VCell y la consigna del PPK2 son magnitudes distintas.

### Corriente durante la descarga

Se compararon medianas de corriente en intervalos de 100 mV usando la consigna del PPK2 y VCell del gauge. Se excluyeron lecturas de magnitud inferior a 10 mA para comparar la fase con carga. Esta comparación por tensión agrupa muestras de ambos equipos y conserva diferencias de muestreo y de tensión real.

| Intervalo (V) | PPK2 (mA) | Gauge (mA) | Diferencia PPK2/gauge |
|---|---:|---:|---:|
| 4,1–4,2 | 48,39 | 42,81 | +13,03 % |
| 4,0–4,1 | 46,94 | 42,19 | +11,27 % |
| 3,8–3,9 | 44,18 | 40,08 | +10,24 % |
| 3,6–3,7 | 41,39 | 37,97 | +9,00 % |
| 3,5–3,6 | 35,99 | 36,88 | −2,40 % |
| 3,4–3,5 | 34,88 | 35,78 | −2,52 % |
| 3,2–3,3 | 32,74 | 33,75 | −3,00 % |
| 3,0–3,1 | 30,68 | 31,88 | −3,76 % |
| 2,8–2,9 | 28,52 | 29,53 | −3,42 % |

La diferencia cambia de signo entre 3,5 y 3,6 V. Es compatible con un cambio de rango o una diferencia de calibración del PPK2. Para atribuirla a una causa concreta hace falta comparar con una referencia independiente y revisar las tensiones en los mismos terminales. La resistencia aparente también varía con el voltaje en los datos del gauge.

La traza PPK2 contiene 55.627 registros y 1.894 tienen magnitud inferior a 0,1 mA. Hay valores bajos aislados antes del corte sostenido. La adquisición anterior cambiaba el voltaje mientras medía y descartaba muestras según `ramp_settle_s = 0,3 s`. Esos valores aislados pueden corresponder a transitorios o lecturas durante cambios de rango. La traza por sí sola no identifica su causa. El nuevo modo mantiene cada nivel durante la estabilización y mide después. Conviene repetir el ensayo para cuantificar el efecto.

### Capacidad y estimación de vida

La integral trapezoidal de `Current` del gauge durante todo el registro da aproximadamente 28,52 mAh de descarga. El registro incluye el período posterior a UVP. La rampa simula voltaje de batería y esta integral mide la carga consumida durante el ensayo de unos 57 minutos. `FullCapNom = 2600 mAh` es un valor nominal del gauge. El historial y esta integral no permiten medir la capacidad química de una celda.

El JSON informa 63,96 h de vida integrada y 53,95 h por el método simple. Son estimaciones del modelo con 2.600 mAh nominales. El corte configurado de 2,0 V queda por debajo del OCV mínimo del perfil y genera un aviso. La protección UVP interrumpe el consumo antes de alcanzar ese corte. Para estimar autonomía utilizable se debe considerar el umbral efectivo de protección y la cobertura de SOC anterior al corte. El resultado integrado guardado incluye datos próximos al corte y requiere revisar ese límite antes de usarlo como autonomía del sistema.
