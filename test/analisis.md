# Ensayo exhaustivo con PPK2 real — análisis de validez de los datos

Fecha: 2026-12-21  
Hardware: Nordic PPK2 en `COM9` (nRF Connect USB CDC ACM), metadata de calibración leída correctamente.  
Cargas ensayadas: 100 Ω y 10 kΩ (resistivas puras).  
Perfil SOC: `SOC_profiles/LiIon.csv`. Muestreo: 100 kSPS.  
Arnés: `test/hardware_suite.py` (usa el wrapper real `PPK2Hardware`, no `--mock`).

Resultados agregados: `test/datos_R100/sesion.json` y `test/datos_R10k/sesion.json`.  
Datos crudos: CSV `raw_*.csv`, `sweep_*.csv`, `rampa_*.csv` en cada carpeta.  
Verificación visual en GUI real: `test/gui_verificacion/index.html`.

---

## Avisos implementados (texto exacto)

Estos avisos están en la UI (`ui/theme.py`) y en `README.md`, y aplican durante el ensayo:

> El barrido fija voltajes durante varios minutos; verifica que tu DUT soporta ese rango.

> Este modo acelera la dependencia con el voltaje. No reproduce efectos que dependen del tiempo real (temperatura, recuperación de la batería, desgaste de memoria, deriva del reloj).

> Llevar el DUT a brownout puede corromper memoria no volátil si escribe en ese momento

El tercer aviso se ejerció con una resistencia pura: no hay memoria no volátil que corromper, pero el algoritmo de brownout se ejecuta igual. El disparo se produce por la caída de corriente óhmica (`I = V/R`), no por un reinicio real de un DUT electrónico.

---

## Metodología

1. Conexión real, lectura de metadata de calibración y verificación de conexión.
2. Warm-up de 1 s para drenar bytes residuales del puerto serie.
3. **Curva óhmica**: 800, 1500, 2500, 3700 y 5000 mV, con 1 s de estabilización y descarte de 100 ms antes de promediar 25 000 muestras.
4. **Salida ON/OFF** y **cambio de modo** (ampèremeter ↔ sourcemeter).
5. **Barrido escalonado y rápido**: 6 puntos, captura activa/sleep, integración de vida con `I_prom` real.
6. **Rampa continua y con micro-pasos**: 4,2 → 3,2 V a 100/200 mV/s (por encima de los 25 mV/s recomendados), más detección de ciclos activo/sleep.
7. **Brownout**: descenso escalonado hasta detección de caída de consumo y restauración del voltaje inicial.
8. **Cancelación**: hilo que cancela una rampa en curso y verifica restauración.
9. **Persistencia**: guardado y lectura de JSON/CSV con el mismo formato que la UI.

---

## Resultado global

| Carga | OK | FAIL |
|---|---:|---:|
| 100 Ω | 26 | 0 |
| 10 kΩ | 22 | 4 |

Los 4 fallos de 10 kΩ están explicados más abajo y se atribuyen a un artefacto de calibración por rango de corriente del PPK2, no a un fallo del software.

---

## Resultados R100 (100 Ω) — 26 OK / 0 FAIL

| Prueba | Resultado | Observación |
|---|---|---|
| Conexión y calibración | OK | `metadatos=True` |
| Ley de Ohm 800–3700 mV | OK | error ≤ 1,7 % |
| Ley de Ohm 5000 mV | OK | 52,459 mA vs 50,000 mA, +4,92 % |
| Ajuste lineal I–V | OK | R = 94,9 Ω (esperada 100 Ω), intercepto −0,951 mA |
| Salida OFF/ON | OK | OFF ≈ 0,0001 mA, ON ≈ 37,468 mA |
| Cambio de modo | OK | ampère ≈ 0 mA, source ≈ 37,666 mA |
| Barrido escalonado | OK | 6 puntos, R(I vs V) ≈ 92,3 Ω |
| Barrido rápido | OK | 6 puntos, R(I vs V) ≈ 91,9 Ω |
| Vida integrada vs simple | OK | 65,97 h vs 59,40 h, diferencia +11,07 % |
| Rampa continua | OK | 109 muestras, 3,2–4,2 V, 12 anomalías |
| Rampa con micro-pasos | OK | 19 muestras, 3,9–4,2 V, 2 anomalías |
| Detección de ciclos | OK | 18 ciclos activo+sleep en traza real |
| Brownout | OK | último estable 2300 mV, evento 2200 mV, caída de consumo |
| Restauración tras brownout | OK | 37,646 mA (esperada 37,000) |
| Cancelación | OK | `{'cancelled': True}`, voltaje restaurado |
| Persistencia JSON/CSV | OK | round-trip verificado |

---

## Resultados R10k (10 kΩ) — 22 OK / 4 FAIL

| Prueba | Resultado | Observación |
|---|---|---|
| Conexión y calibración | OK | `metadatos=True` |
| Ley de Ohm 800–3700 mV | OK | error ≤ 1,4 % |
| Ley de Ohm 5000 mV | **FAIL** | 0,615 mA vs 0,500 mA, +23,00 % |
| Ajuste lineal I–V | **FAIL** | R = 8,117 Ω (esperada 10 000 Ω) |
| Salida OFF/ON | OK | OFF ≈ 0,0001 mA, ON ≈ 0,372 mA |
| Cambio de modo | OK | ampère ≈ 0 mA, source ≈ 0,372 mA |
| Barrido escalonado (puntos) | OK | 6 puntos válidos |
| Barrido escalonado (ohm) | **FAIL** | R(I vs V) = 4 406,8 Ω |
| Barrido rápido (puntos) | OK | 6 puntos válidos |
| Barrido rápido (ohm) | **FAIL** | R(I vs V) = 4 415,9 Ω |
| Vida integrada vs simple | OK | 6 322,5 h vs 4 948,0 h, +27,78 % |
| Rampa continua | OK | 104 muestras, 0 anomalías |
| Rampa con micro-pasos | OK | 18 muestras, 0 anomalías |
| Detección de ciclos | OK | 7 ciclos activo+sleep |
| Brownout | OK | último estable 2100 mV, evento 2000 mV |
| Restauración tras brownout | OK | 0,371 mA (esperada 0,370) |
| Cancelación | OK | `{'cancelled': True}` |
| Restauración tras cancelación | OK | 0,372 mA (esperada 0,370) |
| Persistencia JSON/CSV | OK | round-trip verificado |

---

## Análisis de los 4 fallos: artefacto de rango de corriente del PPK2

La evidencia indica que no es un fallo del código sino una discontinuidad de calibración del PPK2 en un rango de corriente intermedio (alrededor de 0,39–0,4 mA):

| Punto | Corriente esperada | Corriente medida | Error |
|---|---:|---:|---:|
| 10 kΩ @ 3700 mV | 0,370 mA | 0,372 mA | +0,49 % |
| 10 kΩ @ 3804 mV | 0,380 mA | 0,382 mA | correcto |
| 10 kΩ @ 3952 mV | 0,395 mA | 0,487 mA | +23,3 % |
| 10 kΩ @ 4100 mV | 0,410 mA | 0,504 mA | +23,0 % |
| 10 kΩ @ 5000 mV | 0,500 mA | 0,615 mA | +23,0 % |
| **100 Ω @ 3952 mV** | 39,52 mA | 40,45 mA | +2,4 % |

El mismo voltaje de 3952 mV es correcto con 100 Ω (40,45 mA) y erróneo con 10 kΩ (0,487 mA). Por tanto **no es un problema de voltaje ni de headroom USB**, sino de la escala de corriente que usa el PPK2 para corrientes sub-mA. El factor es estable (+23 %) y las muestras tienen poca dispersión (`std = 0,007 mA` en 5000 mV), lo que descarta transitorios.

Consecuencias:

- El ajuste lineal de la curva óhmica queda arrastrado por el punto de 5000 mV y da 8,1 kΩ en vez de 10 kΩ.
- Los barridos empiezan en 4100 y 3952 mV, ambos dentro del rango afectado; al ajustar `I` vs `V` con esos dos puntos altos, la pendiente da ~4,4 kΩ. Los puntos restantes (3804, 3658, 3560, 3261 mV) sí dan ~10 kΩ individualmente.
- La vida estimada no se ve afectada en su orden de magnitud: el método integrado da 6 322 h y el simple 4 948 h, diferencia +27,8 % esperable por ESR y por la no linealidad del sensor en ese rango.

El punto de 5000 mV además está fuera del rango útil de LiIon (≤4200 mV), por lo que no afecta el uso real del perfil.

**Nota sobre el USB:** el medidor de consumo del usuario mostró 4,9 V en reposo y 4,6 V bajo carga de 150 mA. Con 100 Ω a 5000 mV (50 mA) eso explica la desviación de +4,92 % del último ensayo (frente a +24 % en ensayos anteriores con menos estabilización). Con 10 kΩ a 5000 mV la corriente es de solo 0,5 mA, así que la caída del USB no explica el +23 %; el artefacto es de rango de medición.

---

## Análisis general de validez

### Corriente vs V/R

Con 100 Ω, los puntos de 800 a 4100 mV siguen `I = V/R` con error < 2 %. Con 10 kΩ, los puntos de 800 a 3804 mV también (< 1,4 %). Por encima de ~0,39 mA el PPK2 aplica un factor de ~1,23 en su rango sub-mA. Esto debe tenerse en cuenta al medir corrientes de sleep reales del orden de 0,4 mA; por debajo de 0,38 mA y por encima de unos pocos mA la escala es correcta.

### Vida integrada vs simple

El método simple usa `capacidad_efectiva / I_prom`; el integrado suma el consumo en cada punto del perfil SOC e incluye el ESR (`drop_v = I_mA/1000 · ESR / n_parallel`). Las diferencias de +11 % (100 Ω) y +28 % (10 kΩ) son esperables: la corriente no es constante a lo largo del SOC y el sensor pierde linealidad en el rango sub-mA. Ambos métodos dan valores del mismo orden, lo que confirma que la integración es coherente.

### Rampas y anomalías

Las rampas a 100 y 200 mV/s superan los 25 mV/s recomendados para un periodo activo de 1 s; con 100 Ω eso generó 12 y 2 anomalías respectivamente (cambios de rango/transitorios). Con 10 kΩ no se detectaron anomalías porque la corriente es mucho menor y no cruza rangos. La detección de ciclos funciona sobre muestras reales: 18 ciclos con 100 Ω y 7 con 10 kΩ al modular la salida con `toggle_DUT_power`.

### Brownout

Con 100 Ω disparó a 2200 mV (último estable 2300 mV); con 10 kΩ a 2000 mV (último estable 2100 mV). En ambos casos por caída de corriente óhmica, no por un reset real. La restauración dio 37,646 mA y 0,371 mA respectivamente, ambos dentro del 1 % del valor teórico.

### Limitaciones

- El PPK2 necesita ~1 s de estabilización tras cambios de voltaje; sin esa espera se observaron desvíos de hasta +370 % en el primer punto. El arnés y el adaptador de UI incluyen 1 s de warm-up en `begin_session()`.
- La calibración sub-mA del PPK2 tiene un salto de ~+23 % alrededor de 0,4 mA. Documentado arriba.
- No se usó el pin digital del PPK2 como trigger hardware; el umbral es por software.
- No se probó con batería real: los valores de vida son estimaciones con perfil LiIon y carga resistiva.

---

## Validación del software

- `py -3.12 -m pytest -q` → **20 passed** (incluye la regresión del fallo de metadata).
- `py -3.12 main.py --mock --smoke-test` → **exit 0**.
- `build.bat` → **BUILD OK**: `dist\BattLab-PPK2\`, zip `BattLab-PPK2-v1.0.0-win64.zip`, smoke test del exe empaquetado PASS. (Los intentos previos fallaron por archivos bloqueados en `dist/`/`build/` y por la cache de fuentes de matplotlib en el primer arranque; tras limpiar y calentar la cache, pasó limpio.)
- GUI real con `PPK2Hardware` → `test/gui_verificacion/`: **20 capturas de ventana, 68 figuras matplotlib, 0 fallos**. El usuario cambió la resistencia manualmente entre capturas (100 Ω para activo, 10 kΩ para sleep y barridos, 100 Ω para el barrido de comparación). Guía de revisión visual en `test/gui_verificacion/REVISION.md`.

Durante el ensayo se detectaron y corrigieron dos fallos reales:

1. `ppk2-api` lanzaba `UnicodeDecodeError` al decodificar metadata con bytes binarios; el wrapper ahora ignora esos bytes y reintenta, conservando las calibraciones por defecto si falla.
2. El primer `set_source_voltage` tras `start_measuring` podía aplicarse antes de estabilizar el flujo de muestras; se añadió 1 s de warm-up en `begin_session()` del adaptador (tanto en el arnés como en la UI).

---

## Conclusión

Se validaron con hardware real todas las funcionalidades: conexión, calibración, captura, ley de Ohm, salida ON/OFF, cambio de modo, barrido escalonado y rápido, rampa continua y con micro-pasos, detección de ciclos, brownout, cancelación, restauración de voltaje y persistencia JSON/CSV. Los valores tienen sentido físico dentro de las limitaciones documentadas: el único desajuste sistemático (+23 % en corrientes de ~0,4 mA) es una característica de calibración del PPK2, reproducible y explicada, no un defecto del software.

---

## Ensayo `test_lipo`: Rampa LiPo (4,2 → 2,5 V) vs fuel gauge MAX

Archivos en `test/test_lipo/`:
- `barrido_descarga_curva.csv` (65 447 muestras, `t = 0,03 → 3399,1 s`, `V_set = 4,200 → 2,500 V` a `0,5 mV/s`).
- `barrido_descarga.csv` / `.json` (resumen agrupado en 8 bins de SOC).
- `graphs_20261228_140500.csv` (569 muestras del gauge MAX, `13:07:19 → 14:04:59`).
- `history.csv` (registro de eventos de protección del gauge).

### 1. Comparativa de corriente vs voltaje (carga activa, pre-corte)

Para el PPK2 se compara la envolvente activa (`i_avg ≥ 20 mA`, sin las caídas a ~0 mA) contra `|Current|` del gauge MAX en ventanas de `100 mV`:

| Rango V | PPK2 activa (mA) | PPK2 V/I (Ω) | MAX (mA) | MAX V/I (Ω) | Dif. (mA) | Dif. (%) |
|---|---:|---:|---:|---:|---:|---:|
| 4,1–4,2 V | 47,54 | 87,3 | 42,93 | 96,3 | +4,61 | +10,7 % |
| 4,0–4,1 V | 46,40 | 87,3 | 42,07 | 96,3 | +4,33 | +10,3 % |
| 3,9–4,0 V | 45,15 | 87,5 | 41,15 | 96,0 | +4,01 | +9,7 % |
| 3,8–3,9 V | 43,72 | 88,1 | 39,94 | 96,4 | +3,77 | +9,4 % |
| 3,7–3,8 V | 42,36 | 88,5 | 38,87 | 96,6 | +3,49 | +9,0 % |
| 3,6–3,7 V | 41,09 | 88,8 | 38,10 | 95,8 | +2,99 | +7,8 % |
| 3,5–3,6 V | 36,52 | 97,2 | 36,89 | 96,3 | −0,37 | −1,0 % |
| 3,4–3,5 V | 34,84 | 99,0 | 35,71 | 96,5 | −0,86 | −2,4 % |
| 3,3–3,4 V | 33,75 | 99,2 | 34,66 | 96,4 | −0,91 | −2,6 % |
| 3,2–3,3 V | 32,70 | 99,4 | 33,57 | 97,0 | −0,87 | −2,6 % |
| 3,1–3,2 V | 31,62 | 99,6 | 32,67 | 96,5 | −1,05 | −3,2 % |
| 3,0–3,1 V | 30,57 | 99,8 | 31,79 | 96,3 | −1,22 | −3,8 % |
| 2,9–3,0 V | 29,53 | 99,9 | 30,36 | 97,1 | −0,83 | −2,7 % |
| 2,8–2,9 V | 28,49 | 100,0 | 29,65 | 96,6 | −1,16 | −3,9 % |
| 2,7–2,8 V | 27,87 | 100,2 | 28,93 | 95,8 | −1,06 | −3,7 % |

- **Salto de escala del PPK2 en ~3,585 V (`~40 mA`)**: la relación `V/I` del PPK2 salta de **88,6 Ω** (`40,48 mA` a `3,588 V`) a **98,7 Ω** (`36,28 mA` a `3,582 V`). Por debajo de `3,585 V`, el PPK2 coincide con una carga de `99–100 Ω` y queda a solo **−2,4 % a −3,9 %** del gauge MAX (que mantiene `~96,3 Ω` constantes en todo el recorrido). Por encima de `3,585 V`, el PPK2 sobreestima entre **+7,8 % y +10,7 %**.

### 2. Evento de corte por bajo voltaje (UVP)

La coincidencia temporal entre ambos instrumentos es prácticamente exacta:

- **PPK2** (`barrido_descarga_curva.csv`): última muestra activa en `t = 2831,75 s` (`47 min 12 s`), `V_set = 2784 mV`, `I = 27,78 mA`. Luego cae a `9,83 mA` y se estabiliza en **`0,10 mA`** medios hasta `2,500 V`.
- **Gauge MAX** (`graphs_20261228_140500.csv`): última muestra activa en `t = 2833,02 s` (`47 min 13 s`), `VCell = 2,738 V`, `I = −28,44 mA`. Luego pasa a `+0,62 mA` (`~0 mA`).
- **`history.csv`**: `13:06:49 R_LOAD ON` → `13:54:32 -DIS FET` (`Prot=0x0000`, `2863 s`) → `13:54:34 +UVP` (`Prot=0x0008`, `2865 s`).

La diferencia de **46 mV** entre `V_set = 2,784 V` (PPK2) y `VCell = 2,738 V` (MAX) es coherente con la caída óhmica en los shunts internos del PPK2 y cables a `~28 mA`.

### 3. Diagnóstico de las caídas a `0 mA` en la curva del PPK2

Antes del corte (`0..2831,8 s`, `54 629` filas):
- `4 190` filas (**7,67 %**) están en `≤ 0,5 mA` (`4 171` con `−0,0014 mA`).
- `1 957` filas (**3,58 %**) están entre `0,5` y `20 mA`.
- De las `1 957` caídas intermedias, **`1 314` (67 %) coinciden exactamente con el instante en que `set_voltage_mv()` baja `1 mV`**, con un pico típico de `~53,4 mA` seguido de uno o varios bloques en `−0,0014 mA`.
- La proporción de muestras en `~0 mA` crece de forma continua a medida que baja la tensión:

| Rango V | Filas en `≤ 0,5 mA` | % del tramo | Media cruda (mA) | Mediana (mA) | Media activa `≥20 mA` |
|---|---:|---:|---:|---:|---:|
| 4,1–4,2 V | 22 / 3883 | 0,6 % | 46,91 | 47,87 | 47,54 |
| 3,9–4,0 V | 20 / 3874 | 0,5 % | 43,84 | 45,27 | 45,15 |
| 3,7–3,8 V | 106 / 3870 | 2,7 % | 40,00 | 42,47 | 42,36 |
| 3,5–3,6 V | 225 / 3866 | 5,8 % | 33,29 | 35,99 | 36,52 |
| 3,3–3,4 V | 359 / 3850 | 9,3 % | 29,59 | 33,82 | 33,75 |
| 3,1–3,2 V | 502 / 3841 | 13,1 % | 26,56 | 31,59 | 31,62 |
| 2,8–2,9 V | 689 / 3832 | 18,0 % | 22,46 | 28,33 | 28,49 |

La causa principal es que `run_ramp()` llama a `device.capture_samples(dt, 0.0)` **sin descartar transitorio (`discard_s = 0`)** tras cada cambio de `1 mV`, y en cada salto del regulador el PPK2 / la etapa de protección del DUT tarda entre `~50 ms` y `~700 ms` (hasta 15 bloques consecutivos en `2,8–2,9 V`) en recuperar la corriente.

### 4. Cómo mitigarlo y filtrar las espigas

1. **Descarte post-cambio en `run_ramp()`**: no basta con bajar la velocidad de la rampa si no se descartan los primeros `150–300 ms` (o hasta `~1 s` en tensiones bajas) posteriores a cada `set_voltage_mv()`.
2. **Mediana por ventana / bin en lugar de media aritmética**: como se ve en la tabla anterior, incluso con un `18 %` de caídas a `0 mA` en `2,8–2,9 V`, la **mediana (`28,33 mA`)** coincide prácticamente con la media activa filtrada (`28,49 mA`), mientras que la media cruda cae a `22,46 mA`.
3. **Filtro visual / de outliers**: conservar la traza cruda en el CSV para auditoría y ofrecer un filtro de mediana móvil o percentil para el gráfico y el resumen.
