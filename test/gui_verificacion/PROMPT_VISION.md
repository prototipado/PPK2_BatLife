# Prompt para el modelo con visión

Copiar y pegar el siguiente texto tal cual:

---

Tienes visión. Tu tarea es **revisar visualmente** la verificación de la GUI del proyecto `PPK2_BatLife`, que ya se ejecutó con un PPK2 físico real. NO vuelvas a correr el ensayo de hardware: los datos y capturas ya existen.

## Contexto

- Proyecto: `D:\Documents\GitHub\PPK2_BatLife`
- La GUI se abrió con `PPK2Hardware` real en `COM9` (sin `--mock`), usando `test/gui_hw_verify.py`.
- El usuario cambió la resistencia manualmente en dos puntos:
  1. **100 Ω** → captura activa (~37 mA a 3,7 V).
  2. **10 kΩ** → captura de sleep (~0,37 mA) y barridos escalonado, rápido y rampa.
  3. **100 Ω** → barrido de comparación.
- Resultado del arnés: 20 capturas de ventana, 68 figuras matplotlib, 0 fallos de captura.
- Estado actual del hardware: 100 Ω conectada, salida apagada, puerto libre.

## Antes de mirar imágenes

Lee estos dos archivos de texto:

1. `test/gui_verificacion/REVISION.md` — guía con el orden de las 20 capturas y qué debe verse en cada una.
2. `test/analisis.md` — análisis de validez de los datos, incluidas las limitaciones del PPK2.

## Qué revisar

Abre `test/gui_verificacion/index.html` (galería) o lee directamente los PNG con tu herramienta de lectura de imágenes. Revisa las 20 capturas y, sobre todo, las figuras `graf_*.png` (150 DPI, más legibles que la pantalla).

Verifica específicamente:

- Que los gráficos activo, sleep y SOC/vida **no estén vacíos**, tengan ejes con unidades y leyendas legibles, sin texto cortado en 1920×1080.
- Que la escala de corriente del activo (100 Ω) y del sleep (10 kΩ) difiera en ~100× y que la forma de onda sea coherente en cada caso.
- Que los tres modos de barrido (escalonado `10_`, rápido `11_`, rampa `12_`) ploten **curva I–V** y **curva de vida** con datos reales, con ejes y leyendas correctos.
- Que el barrido de comparación con 100 Ω (`15_`) muestre la I–V ~100× por encima de la de 10 kΩ (`10_`).
- Que la captura `13_aviso_brownout.png` muestre literalmente:
  > Llevar el DUT a brownout puede corromper memoria no volátil si escribe en ese momento

## Limitaciones conocidas (NO las reportes como fallos)

- El PPK2 tiene un salto de calibración de ~+23 % en su rango sub-mA (0,39–0,4 mA). En los barridos con 10 kΩ, los puntos de 3952 y 4100 mV se ven altos (0,487 y 0,504 mA). Es característica del equipo, no error de ploteo.
- Al cerrar las ventanas de resultado, customtkinter emitió `TclError: bad window path name` en consola por callbacks diferidos. No afectó ninguna captura; está anotado en `REVISION.md`.

## Entrega esperada

1. Un informe breve en `test/gui_verificacion/revision_visual.md` con:
   - Lista de capturas revisadas.
   - Para cada problema encontrado: archivo exacto, descripción y severidad.
   - Si no hay problemas, dilo explícitamente.
2. Si encuentras un problema real de ploteo, localiza la causa en `ui/app.py` o `ui/windows.py` y propón un parche mínimo antes de aplicarlo. No rompas `--mock`, `--demo`, `--smoke-test`, los tests ni `build.bat`.
3. Si necesitas volver a manejar hardware, pregúntame antes: el usuario debe cambiar la resistencia manualmente.

## Entorno

- `python` no está en PATH: usa `py -3.12` o `.venv-build-312\Scripts\python.exe`.
- El intérprete con `ppk2_api` es `.venv-build-312\Scripts\python.exe`.
- Tests: `.venv-build-312\Scripts\python.exe -m pytest -q` → 20 passed.
- No hagas limpiezas destructivas ni `git checkout`; conserva los cambios del usuario.
