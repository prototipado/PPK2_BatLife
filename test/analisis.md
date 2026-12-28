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

## 2. Ensayo `test_lipo`: Barrido escalonado LiPo (`50` puntos, `4,10 → 2,50 V`) vs fuel gauge MAX

Archivos en `test/test_lipo/`:
- `barrido_descarga.csv` / `.json` (modo **Escalonado**, `50` puntos `SOC 100 → 0 %`, `V_set = 4,098 → 2,497 V`, `cutoff_v = 2,0 V`, `0` anomalías).
- `graphs_20261228_154433.csv` / `.png` (`71` muestras del gauge MAX, `15:38:34 → 15:44:32`, `63` activas y `8` post-corte).
- `comparativa_ppk2_vs_max.png` (gráfico comparativo `I(V)` y resistencia aparente `V/I`).

![Comparativa PPK2 Escalonado vs MAX Gauge](test_lipo/comparativa_ppk2_vs_max.png)

### Comparativa de corriente vs voltaje (carga activa, pre-corte)

| Rango V | PPK2 (mA) | PPK2 V/I (Ω) | MAX (mA) | MAX V/I (Ω) | Dif. (mA) | Dif. (%) |
|---|---:|---:|---:|---:|---:|---:|
| 4,0–4,1 V | 46,95 | 86,3 | 41,96 | 96,2 | +4,98 | +11,9 % |
| 3,9–4,0 V | 45,62 | 86,6 | 40,92 | 96,6 | +4,70 | +11,5 % |
| 3,8–3,9 V | 44,24 | 87,2 | 40,07 | 96,2 | +4,17 | +10,4 % |
| 3,7–3,8 V | 43,11 | 87,2 | 39,06 | 96,2 | +4,04 | +10,4 % |
| 3,6–3,7 V | 41,58 | 87,7 | 37,98 | 96,0 | +3,59 | +9,5 % |
| 3,5–3,6 V | 38,29 | 92,9 | 37,17 | 96,1 | +1,12 | +3,0 % |
| 3,4–3,5 V | 35,15 | 98,7 | 35,86 | 96,0 | −0,71 | −2,0 % |
| 3,3–3,4 V | 34,27 | 98,7 | 34,45 | 97,6 | −0,19 | −0,5 % |
| 3,2–3,3 V | 32,97 | 99,0 | 32,81 | 98,1 | +0,16 | +0,5 % |
| 3,0–3,1 V | 30,92 | 99,2 | 30,94 | 100,1 | −0,02 | −0,1 % |

- **Sin espigas ni anomalías**: al usar el barrido escalonado con estabilización por punto, la curva es completamente limpia (`0` anomalías) y no presenta caídas a `0 mA`.
- **Por debajo de `3,55 V` (`< 36 mA`)**: coincidencia sobresaliente entre PPK2 y MAX gauge (**−2,0 % a +0,5 %**, con solo `−0,02 mA` / `−0,1 %` en `3,0–3,1 V`).
- **Salto de escala del PPK2 en `~3,58 V` (`~40 mA`)**: reproducible exactamente igual que en la rampa anterior; `V/I` pasa de **86,3–87,7 Ω** (`+9,5 %` .. `+11,9 %` sobre el MAX) a **98,7–99,2 Ω**.

### Corte por bajo voltaje (UVP)

- **PPK2**: en `SOC = 2,0 %` (`V = 3067 mV`) mide `30,92 mA` (`99,2 Ω`); en `SOC = 0,0 %` (`V = 2497 mV`) ya cortó la protección y cae a **`0,148 mA`**.
- **Gauge MAX**: última muestra activa en `t = 319,0 s` (`VCell = 3,097 V`, `|I| = 30,94 mA`); en `t = 324,1 s` (`VCell = 3,028 V`) cae a **`0,16 mA`**.
- **Autonomía estimada (PPK2, `LiIon.csv`, 2600 mAh)**: vida integrada **65,00 h**, método simple **54,79 h** (diferencia **+18,64 %**).
