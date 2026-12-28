# Revisión visual de la verificación GUI con PPK2 real

Fecha: 2026-12-22  
Alcance: `test/gui_verificacion/` — 20 capturas de ventana y 56 figuras matplotlib `graf_*` generadas por `test/gui_hw_verify.py` con PPK2 real en `COM9` (sin `--mock`).

## Método

- Lectura directa de las 20 capturas PNG y de las 56 figuras `graf_*` (16 de activo, 16 de sleep, 16 de SOC/OCV y 8 de barrido).
- Contraste con `REVISION.md`, `demo_manifest.jsonl` (20/20 capturas con `ok: true`), `test/analisis.md`, los JSON de `test/datos_R100` y `test/datos_R10k`, y el código de `ui/app.py`, `ui/windows.py`, `ui/plots.py`, `core/capture.py`, `core/sweep.py` y `test/gui_hw_verify.py`.
- Comprobaciones auxiliares **sin hardware**:
  - reproducción de la autoescala de sleep con un `CaptureResult` sintético (100 ms de transitorio de 38 mA + 9,9 s a 0,374 mA, 100 kSPS, `ignore_first_ms=100`);
  - reproducción de la geometría de `SweepResultWindow` a 125 % de DPI con la app en modo mock;
  - inspección de los PNG de las capturas 10–12 y 15 (1920×1108) y de las figuras `graf_soc_10..16`.

Conteo real: 20 capturas y **56 PNG `graf_*` únicos**. El `index.html` tiene 68 enlaces porque algunas figuras se comparten entre capturas (por ejemplo, las figuras de `graf_activo_*` de una misma captura). `REVISION.md` dice 60 y `PROMPT_VISION.md` dice 68; son conteos de referencias, no de archivos únicos.

## Resumen ejecutivo

- **20/20 capturas presentes, 0 fallos** en `demo_manifest.jsonl`; todas las figuras `graf_*` existen y tienen contenido.
- Ejes, unidades y leyendas de los gráficos son correctos en general: activo en `Tiempo (s)` / `Corriente (mA)`, barridos en `V` / `Corriente (mA)` y `SOC (%)` / `Horas`, con leyendas legibles.
- La comparación de escalas 10 kΩ vs 100 Ω en los barridos **sí se cumple**: `graf_barrido_iv_10` está en ~0,1–0,5 mA y `graf_barrido_iv_15` en ~17–42 mA (~100×); la vida pasa de ~6518 h a ~66,6 h (~98×).
- El aviso de brownout se muestra **literal** en `13_aviso_brownout.png`: “Llevar el DUT a brownout puede corromper memoria no volátil si escribe en ese momento”.
- **Hay 3 defectos reales de visualización** que impiden dar la revisión por totalmente OK:
  1. autoescala del gráfico de sleep dominada por el transitorio inicial (señal de 0,374 mA invisible);
  2. ventana de resultado del barrido cortada por abajo a 125 % de DPI (botones inferiores fuera de pantalla);
  3. etiqueta del eje derecho del gráfico SOC/OCV cortada después de un barrido.
- Además, la captura 11 rotulada como “rápido” ejecutó en realidad el modo escalonado por un desajuste de acentos en el arnés, y las capturas de barrido 10–12/15 contienen datos de corriente erráticos por la configuración del arnés (`settle=0`, sin warm-up) y por el umbral de ciclos en rampa. Son problemas de **datos/verificación**, no de ploteo: los gráficos representan fielmente los datos que recibieron.

Los parches H1–H4 fueron **aplicados el 2026-12-22** y validados sin hardware (ver sección 5); las capturas existentes siguen siendo las previas a los parches.

## 1. Capturas revisadas (20)

| # | Archivo | Tamaño PNG | Resultado | Observaciones |
|---|---|---|---|---|
| 01 | `01_inicio.png` | 2375×1055 | OK con salvedad | Ventana inicial sin conectar, gráficos vacíos. Artefacto de captura/DPI: contenido útil en 1901×1002 y relleno negro; panel derecho cortado. |
| 02 | `02_conectado_100ohm.png` | 2375×1055 | OK con salvedad | Conectado a `COM9`, sin rótulo de simulación. Mismo artefacto de captura que 01. |
| 03 | `03_configurado_100ohm.png` | 2375×1055 | OK con salvedad | Li-Ion 2600 mAh, 1 celda, corte 3,2 V, salida 3,7 V. Mismo artefacto de captura. |
| 04 | `04_activo_en_curso_100ohm.png` | 2375×1055 | OK con salvedad | Captura activa en curso, barra de progreso y curva creciendo. Mismo artefacto de captura. |
| 05 | `05_activo_completo_100ohm.png` | 2375×1055 | OK con salvedad | Curva activa ~37 mA, `Prom: 36.858 mA`, `Dur: 4.00 s`. Panel derecho cortado por el artefacto; la figura `graf_activo_05.png` confirma el gráfico. |
| 06 | `06_sleep_10kohm_config.png` | 1920×1001 | OK | Layout completo; configuración previa a sleep; aviso de barrido literal visible. |
| 07 | `07_sleep_en_curso_10kohm.png` | 1920×1001 | OK con salvedad | Captura sleep en curso; ya se ve el pico inicial de ~38 mA en el preview (ver H1). |
| 08 | `08_sleep_completo_10kohm.png` | 1920×1001 | **Con defecto** | Datos correctos (`I sleep = 0.374 mA`, `t sleep = 10.00 s`) pero el gráfico usa escala 0–38 mA y la señal de sleep queda plana (H1). |
| 09 | `09_soc_vida_mixto.png` | 1920×1001 | **Con defecto** | Vida mixta 231,15 h / 9,63 días y curva SOC correctas; el panel sleep conserva el defecto H1. |
| 10 en curso | `10_barrido_escalonado_10kohm_en_curso.png` | 1920×1001 | OK | Barrido escalonado en progreso; estado `1/4 · SOC 100.0 % · 4100 mV`. |
| 10 resultado | `10_barrido_escalonado_10kohm.png` | 1920×1108 | **Con defectos** | Ventana de resultado con botones inferiores cortados (H2); `I activa` errática (H8). Figuras `graf_barrido_iv_10` y `vida_10` legibles y correctas como representación. |
| 11 en curso | `11_barrido_rapido_10kohm_en_curso.png` | 1920×1001 | OK con salvedad | Rotulado “rápido”, pero el modo ejecutado fue escalonado por el desajuste `"Rapido"`/`"Rápido"` (H4). |
| 11 resultado | `11_barrido_rapido_10kohm.png` | 1920×1108 | **Con defectos** | Botones inferiores cortados (H2); mismos 4 puntos y valores casi idénticos a 10, confirmando que corrió escalonado (H4); `I activa` errática (H8). Figuras `graf_barrido_iv_11` y `vida_11` legibles. |
| 12 en curso | `12_barrido_rampa_10kohm_en_curso.png` | 1920×1001 | OK | Rampa comprimida en progreso; avisos de rampa continua y velocidad excesiva visibles. |
| 12 resultado | `12_barrido_rampa_10kohm.png` | 1920×1108 | **Con defectos** | Botones inferiores cortados (H2); `I activa = 0.000` y `I sleep ≈ 0.045–0.100 mA` (H8). Figuras `graf_barrido_iv_12` y `vida_12` representan fielmente esos datos. |
| 13 | `13_aviso_brownout.png` | 1920×1001 | **Con defecto leve** | Diálogo con el aviso literal de brownout correcto. En el fondo, el gráfico SOC/OCV tiene la etiqueta derecha cortada (H3) y el panel sleep conserva H1. |
| 14 | `14_barrido_pre_100ohm.png` | 1920×1001 | **Con defecto leve** | Estado previo al barrido con 100 Ω; layout completo. Etiqueta derecha del SOC cortada (H3); panel sleep con H1. |
| 15 en curso | `15_barrido_escalonado_100ohm_en_curso.png` | 1920×1001 | OK | Barrido de comparación con 100 Ω en progreso. |
| 15 resultado | `15_barrido_escalonado_100ohm.png` | 1920×1108 | **Con defectos** | Botones inferiores cortados (H2); `I activa` errática (H8); figuras I-V y vida correctas y ~100× por encima de las de 10 kΩ. |
| 16 | `16_estado_final.png` | 1920×1001 | **Con defecto leve** | Salida apagada, pero la captura aún muestra “Conectado (COM9)” (H6). Etiqueta SOC cortada (H3); panel sleep con H1. |

## 2. Figuras revisadas (56)

| Grupo | Archivos | Cantidad | Resultado |
|---|---|---:|---|
| Activo | `graf_activo_01.png` … `graf_activo_16.png` | 16 | Vacías en 01–03; preview en 04; resultado ~37 mA en 05; se conservan en 06–16. Ejes `Tiempo (s)` / `Corriente (mA)` y escala 0–38 mA correctos. |
| Sleep | `graf_sleep_01.png` … `graf_sleep_16.png` | 16 | Vacías en 01–06; preview 07 y resultado 08–16 con el pico inicial de ~38 mA dominando la escala (H1). |
| SOC / OCV | `graf_soc_01.png` … `graf_soc_16.png` | 16 | 01–02 perfil inicial; 03–08 curva del perfil; 09 curva mixta; 10–16 agregan la serie de salida programada del barrido con la etiqueta derecha cortada (H3). |
| Barrido I-V | `graf_barrido_iv_10.png`, `_11`, `_12`, `_15` | 4 | Presentes, con ejes `V` / `Corriente (mA)` y leyenda `I promedio ponderada`, `I activa`, `I sleep`. Escalas 10 vs 15 ~100×. Valores erráticos de 10/11/15 y ceros de 12 son datos (H8), no ploteo. |
| Barrido vida | `graf_barrido_vida_10.png`, `_11`, `_12`, `_15` | 4 | Presentes, con ejes `SOC (%)` / `Horas`, leyenda y marcador `Último SOC medido`. Curvas monótonas correctas; 10/11 ~6520 h, 12 ~24788 h, 15 ~66,6 h. |

## 3. Verificaciones que sí pasan

- **Real, no mock:** las capturas muestran `Conectado (COM9)` y `source ampere`; no aparece el rótulo de simulación.
- **Ejes, unidades y leyendas:** todos los gráficos tienen títulos/ejes con unidades; las leyendas son legibles y no se solapan con los ejes. Los fondos, rejillas y colores son coherentes con el tema oscuro.
- **Activo vs sleep en números:** `I activa = 36.858 mA` e `I sleep = 0.374 mA` (relación ~98,6×, coherente con 100 Ω vs 10 kΩ a ~3,7 V). La estadística es correcta; el problema de H1 es solo la representación gráfica de sleep.
- **Barrido 10 kΩ vs 100 Ω:** `graf_barrido_iv_10` abarca ~0,1–0,5 mA y `graf_barrido_iv_15` ~17–42 mA; las curvas de vida van de ~6518 h a ~66,6 h. La comparación de escalas es visualmente evidente y coherente.
- **Vida mixta:** 231,15 h / 9,63 días con `I promedio = 10.798 mA` para el perfil activo 100 Ω + sleep 10 kΩ; la curva SOC/OCV y el marcador de corte son correctos.
- **Avisos:** el aviso de brownout se lee literalmente en la captura 13. El aviso de voltajes del barrido se lee completo en 06, 07 y 14 (y en el panel izquierdo de 10/12/15 aunque la ventana de resultados tape parte del panel). El aviso de modo rápido existe con el texto exacto en `ui/theme.py`, pero **no se verificó visualmente** porque la captura 11 no ejecutó ese modo (H4).
- **Estado final:** la salida quedó apagada; el proceso del arnés terminó y liberó el puerto. La captura 16 no muestra la desconexión (H6).

## 4. Hallazgos

### H1 — Autoescala del gráfico de sleep incluye el transitorio inicial

- **Severidad:** Alta (ploteo; no afecta los datos guardados ni las estadísticas).
- **Archivos:** `ui/app.py::_plot_result` (líneas 2251–2260), `core/capture.py::CaptureResult.band_for_plot` (líneas 168–171), `ui/plots.py::plot_current_band` / `_apply_axes_units_and_limits` (líneas 331–349 y 308–329).
- **Evidencia:** `08_sleep_completo_10kohm.png`, `09_soc_vida_mixto.png`, `13_aviso_brownout.png`, `14_barrido_pre_100ohm.png`, `16_estado_final.png` y las figuras `graf_sleep_08.png` a `graf_sleep_16.png` (también el preview `graf_sleep_07.png`).
- **Descripción:** `CaptureResult` calcula las estadísticas ignorando `ignore_first_ms` (100 ms en sleep, 50 ms en activo), pero `_plot_result` llama a `result.band_for_plot()`, que usa **todas** las muestras (`self.samples_ma`). El transitorio inicial de ~38 mA entra en la banda y fija los límites Y en 0–38 mA y la unidad en mA; la señal estable de 0,374 mA queda pegada a cero e invisible. Las estadísticas (`I sleep = 0.374 mA`) y la tabla son correctas.
- **Comprobación sintética:** con 100 ms a 38 mA + 9,9 s a 0,374 mA, el código actual da `band min/max = 0.374/38.000`, unidad `mA`; aplicando el recorte propuesto da `band min/max = 0.374/0.374`, unidad `µA`, con eje temporal 0,1–10,0 s.
- **Parche mínimo propuesto (no aplicado):**

```diff
--- a/ui/app.py
+++ b/ui/app.py
@@
-from core.capture import CaptureConfig, CaptureThread, compute_stats, decimate_minmax
+from core.capture import CaptureConfig, CaptureThread, band_stats, compute_stats, decimate_minmax
@@
     def _plot_result(self, kind: str, result):
         if kind == "active":
             plot, color = self.active_plot, self.colors["accent"]
         else:
             plot, color = self.sleep_plot, self.colors["accent2"]
-        x, ymin, ymax, yavg = result.band_for_plot(max_bins=480, smooth_bins=5)
+        ignore_n = int((float(getattr(result.config, "ignore_first_ms", 0.0)) / 1000.0)
+                       * int(result.sample_rate_hz))
+        if 0 < ignore_n < result.samples_ma.size:
+            t, ymin, ymax, yavg = band_stats(
+                result.samples_ma[ignore_n:], result.sample_rate_hz,
+                max_bins=480, smooth_bins=5)
+            x = t + ignore_n / float(result.sample_rate_hz)
+        else:
+            x, ymin, ymax, yavg = result.band_for_plot(max_bins=480, smooth_bins=5)
         plot.clear()
```

  Mantiene intactas las estadísticas, desplaza el eje X al tiempo real y hace que la autoescala use solo la señal posterior al transitorio. El preview en vivo (`_draw_preview`) seguiría mostrando el pico si no se aplica el mismo criterio allí; se puede dejar como mejora posterior.

### H2 — Ventana de resultado del barrido cortada a 125 % de DPI

- **Severidad:** Media (geometría de UI; impide ver/clickear los botones inferiores).
- **Archivo:** `ui/windows.py::_center_over` (líneas 16–28); llamada desde `SweepResultWindow` en la línea 499 con `1180, 760`.
- **Evidencia:** capturas 10, 11, 12 y 15 (`1920×1108`): la ventana de resultado se ve cortada en el borde inferior; los botones `Guardar JSON`, `Guardar CSV`, `Optimizar` y `Cancelar` quedan parcialmente fuera de pantalla, igual que la línea inferior del resumen.
- **Descripción:** customtkinter aplica el factor de escala (1,25) al `geometry()` de la ventana, pero `_center_over` calcula el centrado y el recorte contra `winfo_screenwidth/height` con las dimensiones sin escalar. En la reproducción mock a 125 %: `1180×760` termina siendo `1475×950`, se posiciona con `rooty ≈ 298` y el borde inferior queda en `1248 > 1080`.
- **Parche mínimo propuesto (no aplicado):**

```diff
--- a/ui/windows.py
+++ b/ui/windows.py
@@
 def _center_over(win, master, width: int, height: int, min_top: int = 0):
     try:
         master.update_idletasks()
+        try:
+            scale = float(ctk.ScalingTracker.get_widget_scaling(win))
+        except Exception:
+            scale = 1.0
+        w = int(round(width * scale))
+        h = int(round(height * scale))
         mx, my = master.winfo_rootx(), master.winfo_rooty()
         mw, mh = master.winfo_width(), master.winfo_height()
         sw, sh = master.winfo_screenwidth(), master.winfo_screenheight()
-        x = mx + max(0, (mw - width) // 2)
-        y = my + max(0, (mh - height) // 2)
-        x = max(0, min(x, max(0, sw - width)))
-        y = max(min_top, min(y, max(min_top, sh - height - 60)))
+        x = mx + max(0, (mw - w) // 2)
+        y = my + max(0, (mh - h) // 2)
+        x = max(0, min(x, max(0, sw - w)))
+        y = max(min_top, min(y, max(min_top, sh - h - 60)))
     except Exception:
         x, y = 80, 80
     win.geometry(f"{int(width)}x{int(height)}+{int(x)}+{int(y)}")
```

  Con el parche, a 125 % y 1920×1080: `w=1475`, `h=950`, `y <= 70`, borde inferior `<= 1020` (deja margen para la barra de tareas). Para escalas mayores donde `h` no entre en pantalla habría que limitar también `height`; no es necesario para el caso observado.

### H3 — Etiqueta del eje derecho del gráfico SOC/OCV cortada

- **Severidad:** Media (texto cortado en gráfico visible; no afecta datos).
- **Archivos:** `ui/app.py::_update_soc_chart` (línea 2005, etiqueta `"V salida PPK2 programada (V)"` pasada a `plot_secondary_line`) y `ui/plots.py::plot_secondary_line` (línea 288, `fontsize=8`).
- **Evidencia:** capturas 10–16 y figuras `graf_soc_10.png` a `graf_soc_16.png`. En las figuras guardadas se lee solo el tramo central, por ejemplo `V salida PPK2 program`, cortado por arriba y por abajo.
- **Descripción:** el gráfico SOC/OCV embebido es bajo (`figsize=(5, 2.2)` y ~125 px de alto de ejes); la etiqueta rotada de 27 caracteres no cabe a lo alto del lienzo. El eje secundario aparece al completar un barrido y se mantiene en las capturas posteriores.
- **Parche mínimo propuesto (no aplicado):** acortar la etiqueta en `ui/app.py`; la leyenda ya aclara que es la salida programada del barrido:

```diff
--- a/ui/app.py
+++ b/ui/app.py
@@
                 voltage_ax = self.soc_plot.plot_secondary_line(
-                    sweep_soc, sweep_voltage, "V salida PPK2 programada (V)",
+                    sweep_soc, sweep_voltage, "V salida PPK2 (V)",
                     color=self.colors["accent2"],
                     label="V salida programada (barrido)",
                 )
```

  Alternativa equivalente si se prefiere conservar el texto largo: reducir `fontsize` a 7 en `plot_secondary_line` y/o aumentar la altura del gráfico; el cambio de etiqueta es el mínimo.

### H4 — La captura 11 “rápido” ejecutó en realidad el modo escalonado

- **Severidad:** Media (hueco de cobertura de la verificación; no es un fallo de la app para el usuario normal).
- **Archivos:** `test/gui_hw_verify.py` línea 271 (`"Rapido"`, sin tilde) frente a `ui/theme.py` línea 128 (`"Rápido"`) y `ui/app.py::_sweep_mode_key` (líneas 1096–1102).
- **Descripción:** `_sweep_mode_key()` compara el valor del combo con `STR["sweep_mode_fast"].lower()`; al recibir `"Rapido"` no coincide y cae en `"stepped"`. Por eso la captura 11 no muestra el aviso de modo rápido y sus valores de tabla son casi idénticos a los de la captura 10 (mismos 4 puntos: 4100, 3857, 3627 y 3261 mV; mismos `I prom`/`I sleep` redondeados). En uso normal el combo entrega el valor exacto `"Rápido"`, así que el usuario no se ve afectado.
- **Corrección propuesta (arnés, no aplicada):** usar `STR["sweep_mode_fast"]` o `"Rápido"` en `test/gui_hw_verify.py` línea 271. Opcionalmente, normalizar acentos en `_sweep_mode_key` como defensa. Si se quiere evidencia visual del modo rápido y de su aviso, hay que repetir esa captura con hardware real.

### H5 — Capturas 01–05: artefacto de captura/DPI, no del layout

- **Severidad:** Baja.
- **Archivo:** `test/gui_hw_verify.py` (geometría inicial `1900×1000` y captura con `ImageGrab`).
- **Descripción:** las capturas 01–05 miden `2375×1055`: el contenido útil ocupa 1901×1002 arriba-izquierda, hay relleno negro y el panel derecho queda cortado. Es consecuencia de que la ventana inicial, escalada a 125 %, supera la pantalla de 1920×1080. A partir de 06 las capturas son `1920×1001` y muestran la app completa, lo que confirma que no es un problema del layout. Las figuras `graf_*` de 01–05 sí son válidas.
- **Mejora sugerida:** ajustar el tamaño de ventana del arnés teniendo en cuenta el factor de DPI (o maximizar la ventana) antes de capturar; no requiere cambios en la app.

### H6 — Captura 16: salida apagada pero sigue mostrando “Conectado (COM9)”

- **Severidad:** Baja (diferencia con la guía `REVISION.md`, que pedía dispositivo desconectado/estado final).
- **Archivo:** `test/gui_hw_verify.py` líneas 300–303: solo llama a `self._power(False)` y no a `_toggle_connect()`.
- **Descripción:** la captura 16 muestra la app aún conectada a COM9; la salida está apagada y el proceso del arnés finalizó después, liberando el puerto. El estado real de hardware al terminar fue salida apagada y puerto libre.
- **Mejora sugerida:** si se desea evidencia visual de desconexión, desconectar antes de la captura 16. No es un fallo de ploteo.

### H7 — `TclError` al cerrar ventanas de resultado (limitación conocida)

- **Severidad:** Baja.
- **Archivo:** `ui/windows.py::SweepResultWindow.close` (líneas 580–587) y callbacks diferidos de customtkinter.
- **Descripción:** al cerrar las ventanas de resultado se registraron mensajes `TclError: bad window path name .!sweepresultwindow...` en consola. Son callbacks `after()` que se ejecutan después de `destroy()`. No afectaron ninguna captura: el manifiesto sigue con 20/20 `ok`. Si se quiere eliminar el ruido, guardar los IDs de los `after()` y cancelarlos en `close()`.

### H8 — Observación de datos: barridos de las capturas 10–12/15 no son mediciones válidas

- **Severidad:** Observación de verificación (impacto Medio en la validez de esas capturas; **no es un bug de ploteo**).
- **Archivos:** `test/gui_hw_verify.py::_run_sweep_mode` (líneas 180–199: `points=4`, `active/sleep=0.2–0.3`, `settle=0`, sin estabilización automática), `ui/app.py::_SweepDeviceAdapter` (sin warm-up de 1 s), `core/sweep.py` (`cycle_threshold_ma=1.0` en línea 307 y uso en `analyze_ramp`, líneas 1006/1060–1062).
- **Evidencia en capturas:**
  - 10 kΩ escalonado (captura 10): `I activa = 0.503 / 0.388 / 0.282 / 0.116 mA` frente a `I sleep = 0.505 / 0.388 / 0.364 / 0.327 mA`.
  - 100 Ω escalonado (captura 15): `I activa = 33.745 / 23.067 / 36.119 / 17.921 mA` frente a `I sleep = 41.957 / 39.393 / 36.861 / 32.875 mA`.
  - Rampa 10 kΩ (captura 12): `I activa = 0.000` en los 4 puntos; `I sleep = 0.095 / 0.100 / 0.045 / 0.060 mA`; vida 24787,91 h.
- **Causa:** el arnés fuerza `Estabilización (s) = 0` y el adaptador GUI no hace warm-up; la captura activa toma muestras antes de que el PPK2/regulador se estabilice. En la rampa, además, la corriente de 10 kΩ (~0,39 mA) queda por debajo de `cycle_threshold_ma = 1.0`, por lo que `analyze_ramp` no clasifica ningún ciclo como activo (`I activa = 0`). Las trazas crudas de rampa tienen muestras prácticamente en cero (≈ −0,0014 mA): 47/104 en R10k y 36/109 en R100, lo que arrastra `I prom` a ~0,095 mA en 10 kΩ y ~10,9 mA en 100 Ω.
- **Por qué no es ploteo:** `graf_barrido_iv_10/11/12/15` dibujan exactamente los valores de la tabla y del JSON de la captura; no hay ejes ni leyendas mal asignados. Los ensayos de referencia con estabilización de 1 s y 6 puntos están en `test/datos_R10k/sesion.json` y `test/datos_R100/sesion.json`; allí el barrido escalonado 10 kΩ da valores coherentes (~0,38–0,50 mA) y la rampa se documenta con su propia limitación.
- **Recomendación:** no usar las capturas GUI 10/11/12/15 como fuente de medición; usar los JSON de `hardware_suite`. Si se quiere una verificación GUI con datos válidos, repetir con `Estabilización` por defecto (2 s), warm-up en el adaptador y revisar por separado el umbral de ciclos de la rampa para corrientes sub-mA.

## 5. Parches aplicados — estado

Aplicados el 2026-12-22, sin tocar el hardware:

1. `ui/app.py::_plot_result` — recorta `ignore_first_ms` al calcular la banda de ploteo (H1). Verificado con `CaptureResult` sintético: el eje Y queda en 355,3–392,7 µA y la línea en 374 µA, con X de 0,11 a 9,99 s.
2. `ui/windows.py::_center_over` — escala `width/height` con `ctk.ScalingTracker.get_widget_scaling(win)` antes de centrar/limitar y agrega un ajuste diferido (`after(0)`) para compensar la barra de título y el escalado diferido de customtkinter (H2). Verificado con `SweepResultWindow` a 125 % DPI: `1475×950`, borde inferior en 1020 px (área útil de trabajo: 1030 px), botones `Guardar JSON`/`Cancelar` visibles.
3. `ui/app.py::_update_soc_chart` — etiqueta del eje secundario cambiada a `"V salida PPK2 (V)"` (H3). Verificado en la ventana mock.
4. `test/gui_hw_verify.py` — captura 11 cambiada a `"Rápido"` para que el arnés seleccione realmente el modo rápido (H4).

Validación ejecutada:

- `.venv-build-312\Scripts\python.exe -m pytest -q` → **23 passed**.
- `.venv-build-312\Scripts\python.exe main.py --mock --smoke-test` → **exit 0**.
- Comprobaciones mock/sintéticas de H1, H2 y H3 descritas arriba.

No se repitió la captura con PPK2 real: las capturas de `test/gui_verificacion/` siguen siendo las previas a los parches. Para obtener evidencia visual nueva de H1/H2/H3 y del modo rápido (H4) habría que coordinar una recaptura con hardware real.

## 6. Conclusión

La verificación visual confirma que la GUI real funciona, que los datos principales de activo/sleep y la comparación de barridos 10 kΩ vs 100 Ω son coherentes, que las figuras de barrido y vida se generan con ejes y leyendas correctos, y que el aviso de brownout es literal. Los defectos detectados en las capturas previas (H1 autoescala sleep, H2 ventana de resultado a 125 % DPI y H3 etiqueta SOC cortada) ya tienen parche aplicado y validado sin hardware; H4 quedó corregido en el arnés, pero falta una recaptura real para dejar evidencia visual del modo rápido. Las limitaciones de datos de H8 deben mantenerse separadas de los bugs de ploteo y remitirse a `test/analisis.md` y a los JSON de `hardware_suite`.
