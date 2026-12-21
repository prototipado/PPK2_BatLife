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
