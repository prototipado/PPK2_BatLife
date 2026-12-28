# BattLab PPK2

Aplicación de escritorio en Python para **estimar la vida de batería** de un DUT midiendo su corriente con un **Nordic Power Profiler Kit II (PPK2)**.

Está basada en **BattLab-One de Bluebird Labs (MIT)**: conserva la lógica de perfiles SOC/OCV, capacidad efectiva y estimación de vida, pero reemplaza el hardware BattLab-One por el PPK2 y moderniza la interfaz.

> Atribución: *Basado en BattLab-One de Bluebird Labs (MIT).*  
> Se conserva el aviso de copyright original en `LICENSE`.

## Qué hace

- Controla un PPK2 en modo **Source Meter** (el PPK2 alimenta al DUT) o **Ampere Meter** (fuente externa).
- Captura corriente en dos fases: **activa** y **sleep**.
- Calcula **corriente promedio ponderada** y **vida estimada** (horas/días) usando la curva SOC/OCV de la química seleccionada.
- Permite ajustar un escenario *what-if* (columna **Optimizado**) sin volver a medir.
- Permite seleccionar un rango en el gráfico (arrastrando) para enviar promedio/duración al escenario optimizado.
- Guarda/abre perfiles (JSON), exporta CSV de capturas y compara dos perfiles.
- Incluye un **Barrido de descarga** que fija voltajes en el PPK2, mide I(V) y integra la vida total; con modos **Escalonado**, **Rápido** y **Rampa comprimida**.

## Lógica de batería (replicada del BattLab-One original)

Los perfiles SOC están en `SOC_profiles/*.csv` con el formato original:

1. línea de modelo (texto)
2. línea de capacidad (informativa)
3. encabezado `SOC(%), Open Voltage(V), ESR(ohm)`
4. datos

Cálculos (idénticos al original):

- `soc_state = cantidad de puntos donde OCV < V_corte` (comparación estricta `<`, recorriendo hasta el penúltimo punto, como el original)
- `capacidad_efectiva_mAh = (1 - soc_state/100) * capacidad_nominal_mAh`
- `I_prom = (I_act * t_act + I_sleep * t_sleep) / (t_act + t_sleep)`
- `vida_h = capacidad_efectiva_mAh / I_prom` ; `vida_d = vida_h / 24`

Ejemplo de validación (Li-Ion, 1 celda, 2600 mAh, corte 3.2 V):
- capacidad efectiva ≈ **2496 mAh** (SOC_state = 4)
- 77.11 mA × 4.944 s activo + 0.11 mA × 60 s sleep → I_prom ≈ **5.97 mA** → vida ≈ **417.86 h** (≈ **17.41 días**)

Esto está cubierto por tests en `tests/test_battery.py`.

## Barrido de descarga

El panel **5. Barrido de descarga** trabaja en un hilo aparte, con cancelación segura y restauración del voltaje/estado de salida al cancelar, fallar o desconectar. Antes de empezar muestra el aviso:

> El barrido fija voltajes durante varios minutos; verifica que tu DUT soporta ese rango.

En el modo **Rápido** se muestran además:

> Este modo acelera la dependencia con el voltaje. No reproduce efectos que dependen del tiempo real (temperatura, recuperación de la batería, desgaste de memoria, deriva del reloj).

### Cómo se construye

1. Se captura una corriente inicial `I_ref`.
2. Se seleccionan puntos desde 100 % hasta el SOC de corte (uniformes o concentrados en el último 30 %).
3. Para cada punto se calcula
   `V_i = n_serie · (OCV(SOC_i) − I_ref · ESR(SOC_i) / n_paralelo)`.
   Los voltajes fuera de 800–5000 mV se omiten y se avisa. ESR ausente/cero se trata como 0 con aviso.
4. Se fija el voltaje, se estabiliza y se descarta el transitorio antes de capturar activo + sleep.
5. `I_prom` usa la fórmula ponderada existente con el **período real de sleep** (se introduce analíticamente; no se espera ese tiempo).
6. Se integra por tramos: `ΔQ_i = C_nominal · n_paralelo · (SOC_i − SOC_{i+1}) / 100`, `t_i = ΔQ_i / I_prom_medio_i` (promedio de extremos) y `vida_total = Σ t_i`.
7. Se muestra también el método simple de un solo punto y la diferencia porcentual.

La estabilización automática declara el voltaje asentado cuando la variación es < 2 % durante 1 s, con tope configurable (por defecto 2 s si no se mide).

### Modos

- **Escalonado:** recorre todos los puntos SOC/OCV/ESR.
- **Rápido:** muestras cortas (sleep de captura ~3 s) pero calcula con el período real; muestra tiempo estimado antes de empezar y restante durante el barrido.
- **Rampa comprimida:** barre `V_inicio → V_fin` a una velocidad mV/s (5 mV/s por defecto; una rampa de 1 V tarda unos 3 min 20 s), con micro-pasos opcionales con stop/restart. Agrupa muestras observadas por tramo de SOC; `I prom` es el promedio temporal de esas muestras, y `I activa`/`I sleep` separan lecturas por encima y por debajo del umbral. Marca posibles reinicios, cambios de forma del evento y cambios de nivel en sleep. Avisa si la velocidad supera `(paso máximo recomendado por evento activo, 25 mV por defecto) / (período del evento activo)`.

La ventana de resultados muestra el gráfico **I promedio vs V** con anomalías marcadas, **vida acumulada vs SOC**, tabla SOC/V/I_prom/tiempo, vida en horas y días, método simple, diferencia y un botón para enviar el resultado a la columna **Optimizado**. El barrido se puede guardar en JSON/CSV, cargar en la app y comparar en **Comparar perfiles**.

### Brownout opcional

**Buscar brownout** baja el voltaje en pasos configurables (50 mV y 3 s por defecto) con un umbral relativo de caída configurable, e informa del último voltaje estable. Antes de ejecutarlo pide confirmación con el aviso exacto:

> Llevar el DUT a brownout puede corromper memoria no volátil si escribe en ese momento

El resultado se puede enviar a **Corte DUT (V)**. La **Parada de emergencia** restaura el voltaje inicial de inmediato.

### Nota sobre `set_source_voltage()`

En `ppk2-api 0.9.2`, `PPK2_API.set_source_voltage(mV)` solo escribe `REGULATOR_SET (0x0d)` y actualiza `current_vdd`; **no detiene ni comprueba** `AVERAGE_START/AVERAGE_STOP`. Por eso los cambios de voltaje con medición en curso son posibles: la app mantiene una sesión continua y descarta el transitorio tras cada cambio. El modo de micro-pasos con stop/restart queda como opción de seguridad para dispositivos que lo requieran.

## Requisitos

- Python 3.10+ (probado con 3.14)
- Windows (probado) / Linux / macOS (debería funcionar con tkinter + drivers)
- Para hardware real: Nordic PPK2 conectado por USB y drivers del sistema.
- Para el modo demo: Pillow (ya se instala como dependencia de matplotlib); opcionalmente `mss` como respaldo de captura.

## Instalación

```bash
cd battlab_ppk2
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux/macOS
# source .venv/bin/activate

pip install -r requirements.txt
```

## Ejecución

### Modo simulación (sin hardware)

```bash
python main.py --mock
```

Genera un perfil sintético (pico de arranque, ráfagas tipo radio cada 5 s, sleep ~100 µA con ruido) para probar toda la UI y los cálculos.

### Con PPK2 real

1. Conecta el PPK2 por USB.
2. Conecta el DUT a la salida del PPK2 (modo Source Meter).
3. Ejecuta:

```bash
python main.py
```

4. En la barra superior elige el puerto COM y pulsa **Conectar**.
5. Selecciona química, capacidad, celdas y voltaje de corte/salida.
6. (Opcional) pulsa **Encender** para alimentar el DUT, o marca “Encender salida al capturar”.
7. Captura **Activa** (duración fija o por umbral de corriente) y luego **Sleep**.
8. Revisa resultados y ajusta el escenario **Optimizado** (what-if).

### Modo demo (recorrido automático + capturas)

```bash
python main.py --demo
```

Usa el `FakePPK2` integrado y recorre solo el flujo completo de la aplicación (sin hardware): inicio sin conexión, conexión simulada, configuración de batería, captura activa, captura sleep, resultados, selección de rango, what-if, comparación de perfiles, error de desconexión, acerca de, selector de química, barrido en curso, barrido completado, rampa con anomalías marcadas y diálogo de brownout. Mientras avanza guarda capturas PNG con `Pillow` (`ImageGrab`, con `mss` como alternativa si está instalado) y, al terminar, genera un `index.html` con miniaturas ordenadas por tema y tamaño.

Opciones:

| Opción | Descripción | Por defecto |
|---|---|---|
| `--out CARPETA` | Carpeta donde guardar las capturas | `demo_screenshots/<fecha_hora>/` |
| `--theme dark\|light\|both` | Tema(s) a capturar | `both` |
| `--size 1366x768\|1920x1080\|both` | Tamaño(s) de ventana a capturar | `both` |
| `--seed N` | Semilla de los datos simulados (capturas reproducibles) | `1234` |
| `--exit` | Cerrar la ventana al terminar (si no, queda abierta) | abierta |

Ejemplos:

```bash
# Por defecto: ambos temas y ambos tamaños; deja la última ventana abierta
python main.py --demo

# Solo tema oscuro a 1366x768, en una carpeta concreta, y cerrar al terminar
python main.py --demo --theme dark --size 1366x768 --out demo_screenshots/revision --exit

# Tema claro en resolución Full HD (1920x1080)
python main.py --demo --theme light --size 1920x1080 --seed 42

# Desde el ejecutable empaquetado
BattLab-PPK2.exe --demo --theme dark --size 1366x768 --out capturas_demo --exit
```

Salida por cada combinación tema/tamaño (`<out>/<tema>/<tamano>/`):

- `01_inicio_sin_conexion.png` … `18_brownout.png`: 18 capturas de la ventana (incluye diálogos, selector desplegado y ventana de resultados del barrido).
- `graf_activo_XX.png`, `graf_sleep_XX.png`, `graf_soc_XX.png` y, en los pasos de barrido, `graf_barrido_iv_XX.png` / `graf_barrido_vida_XX.png`: figuras de matplotlib exportadas aparte a 150 dpi (sin el marco de la ventana).

En la raíz de la carpeta de salida:

- `index.html`: índice navegable con las capturas agrupadas por tema y tamaño (y enlaces a los gráficos).
- `demo_manifest.jsonl`: una línea JSON por captura (tema, tamaño real, archivo, gráficos, estado, semilla, fecha).
- `_profiles/perfil_antes.json` y `_profiles/perfil_despues.json`: perfiles usados en la captura de comparación.
- `errors.txt`: solo si alguna captura o paso falló (una captura fallida se registra y se continúa con las demás).

Notas:

- Cada combinación se ejecuta en un proceso hijo propio (`--demo-worker`), para que la ventana y los gráficos se dibujen desde cero; el proceso principal lanza las combinaciones en secuencia y regenera `index.html`.
- El recorrido es determinista para una misma semilla; no usa `time.sleep()` en el hilo de la UI.
- Requiere una sesión de escritorio con ventanas visibles (en Windows se activa DPI awareness para que las capturas salgan a la resolución real). Si la ventana queda tapada por otra aplicación, la captura puede salir mal; por eso el demo la trae al frente antes de cada captura.
- El tamaño pedido se limita al área útil de la pantalla (en una pantalla 1920x1080, `--size 1920x1080` produce una ventana de 1900x1000); el tamaño real queda anotado en el manifiesto y en el índice.
- La lista de químicas del paso 14 se dibuja con el mismo aspecto y valores que el desplegable real; el menú nativo de Tk no se puede capturar con `ImageGrab`.
- `--mock` y `--smoke-test` siguen funcionando igual que antes.

## Notas importantes de medición

- **Autorango:** el PPK2 hace autorango automáticamente, por eso **no hay selector de shunt** (a diferencia del BattLab-One).
- **Conexión del DUT a la PC:** si el DUT también está conectado a la PC (debugger/J-Link, UART/USB-serial, etc.), parte de la corriente puede retornar por ahí y **no pasar por el PPK2**, sesgando la medida. Aísla esas líneas (por ejemplo aislador UART) o desconecta la alimentación del debugger.
- **Trigger:** el PPK2 no tiene la entrada BNC del BattLab-One. El disparo se implementa por **umbral de corriente** (flanco ascendente inicia; cae por debajo del umbral y termina). 
- **Transitorios de rango:** los primeros ms de una captura pueden incluir transitorios de cambio de rango; el cálculo de estadísticas ignora un margen inicial configurable (por defecto 50 ms en activo / 100 ms en sleep).

## Perfiles SOC

Los CSV en `SOC_profiles/` se cargan dinámicamente al iniciar. Para agregar una química nueva, copia un `.csv` con el mismo formato a esa carpeta y reinicia la app.

## Tests

```bash
python -m pytest -q
```

Incluye `tests/test_sweep.py` para selección de puntos y caída ESR, integración por tramos, segmentación de ciclos, detección de anomalías, velocidad máxima recomendada, estimación de tiempo y modelo resistivo del `FakePPK2`.

## Compilar el ejecutable (Windows, sin Python en el equipo destino)

El proyecto incluye un script de build reproducible que genera un paquete portable (`--onedir`) con PyInstaller.

### Requisitos de build

- Windows 10/11 x64
- Python **3.12 o 3.13** recomendado (PyInstaller suele ir por detrás en versiones muy nuevas; el script avisa si detecta una versión > 3.13). Si `python` no está en PATH, `build.bat` usa automáticamente `py -3.12`.
- Conexión a internet la primera vez (para instalar dependencias en el entorno de build)

### Pasos

Desde la raíz del proyecto (`battlab_ppk2`):

```bat
build.bat
```

El script hace automáticamente:

1. Crea `.venv-build` (si no existe) e instala `requirements.txt` + `pyinstaller`.
2. Compila en modo **`--onedir`** y **`--windowed`** usando el spec versionado `BattLab-PPK2.spec` (incluye `--collect-all customtkinter` y hidden imports para `matplotlib`/TkAgg, `ppk2_api`, `serial`/`serial.tools.list_ports`).
3. Deja `SOC_profiles/`, `LICENSE` y `README.md` **como archivos externos junto al .exe** (no incrustados), porque los perfiles SOC deben poder añadirse/revisarse fácilmente.
4. Ejecuta una verificación automática: copia el paquete a una carpeta temporal y arranca `BattLab-PPK2.exe --mock --smoke-test` (debe salir con código 0). También comprueba que existan `SOC_profiles\*.csv`.
5. Genera `dist\BattLab-PPK2-vX.Y.Z-win64.zip` (versión leída de `core/version.py`).

Salida:
- Carpeta portable: `dist\BattLab-PPK2\`
- Zip para distribuir: `dist\BattLab-PPK2-v<version>-win64.zip`

Si tu Python por defecto es muy nuevo y el build falla, fuerza uno soportado:

```bat
py -3.12 -m venv .venv-build
.venv-build\Scripts\python -m pip install -r requirements.txt pyinstaller
.venv-build\Scripts\python -m PyInstaller BattLab-PPK2.spec --noconfirm --clean
```

### Distribuir

1. Entrega el `.zip` (o la carpeta `dist\BattLab-PPK2\` completa).
2. El usuario descomprime en cualquier carpeta (ej. `C:\Tools\BattLab-PPK2\`) y ejecuta `BattLab-PPK2.exe`.
3. No requiere instalar Python. Los perfiles/exportaciones se guardan por defecto en `Documentos\BattLab-PPK2\` (nunca en la carpeta de instalación).

### Notas

- **`--onedir` (no `--onefile`)**: elegimos `--onedir` porque arranca más rápido, es más transparente para antivirus y facilita dejar `SOC_profiles/` externo junto al ejecutable. `--onefile` desempaqueta en temp en cada arranque y suele disparar más falsos positivos.
- **Antivirus / falsos positivos**: algunos antivirus marcan ejecutables empaquetados con PyInstaller (especialmente `--onefile`) como sospechosos. Es un falso positivo conocido; el build es reproducible desde el código fuente. Si ocurre, firma el ejecutable/instalador o agrega una exclusión en el equipo destino.
- **PPK2 / driver**: el PPK2 usa un puerto serie USB estándar (CDC). En Windows normalmente **no hace falta instalar driver extra**; aparece como un COM al conectarlo. Si no aparece, revisar el cable/puerto y el Administrador de dispositivos.
- **Datos de usuario**: perfiles (`.json`) y exportaciones (`.csv`) se guardan por defecto en `Documentos\BattLab-PPK2\`.
- **Instalador opcional (Inno Setup)**: existe `installer.iss` como paso separado. Requiere Inno Setup 6; abre el `.iss` y compila para generar un instalador con acceso directo en el menú inicio (no lo ejecuta `build.bat`).

## Estructura

```
battlab_ppk2/
  main.py
  core/
    battery.py       # lógica SOC/vida (sin UI)
    ppk2_driver.py   # wrapper PPK2 real + FakePPK2
    capture.py       # hilo de adquisición, buffers numpy, decimación min/max
    sweep.py         # barrido de descarga: puntos, integración, rampa y anomalías (sin UI)
    profiles.py      # guardar/abrir/exportar
    paths.py         # rutas de recursos y datos de usuario (normal / congelado)
    version.py       # nombre y versión de la app
  ui/
    app.py           # UI tkinter/customtkinter
    demo.py          # modo demo: recorrido automático, capturas, índice HTML
    plots.py         # matplotlib embebido
    theme.py         # colores y textos
  SOC_profiles/      # perfiles SOC (del proyecto original)
  tests/
    test_battery.py
    test_sweep.py
  LICENSE
  README.md
  requirements.txt
```

## Validación con hardware real

Se ejecutó un ensayo exhaustivo contra un **PPK2 físico en COM9** con cargas resistivas de 100 Ω (26 OK / 0 FAIL) y 10 kΩ (22 OK / 4 FAIL debidos a calibración del equipo, explicados abajo). El arnés `test/hardware_suite.py` usa el wrapper real (no `--mock`) y las mismas funciones puras que la UI. Resultados, datos crudos y análisis de validez en `test/analisis.md`. La verificación visual de la GUI con hardware real está en `test/gui_verificacion/index.html` (generada con `test/gui_hw_verify.py`).

Limitaciones observadas en hardware:

- El PPK2 necesita ~1 s de estabilización tras un cambio de voltaje: el autorango y los filtros internos tardan en converger. El arnés y el adaptador de UI incluyen 1 s de warm-up en `begin_session()`.
- El PPK2 tiene un salto de calibración de ~+23 % en su rango sub-mA, alrededor de 0,39–0,4 mA: con 10 kΩ, 3804 mV → 0,382 mA (correcto) pero 3952 mV → 0,487 mA y 5000 mV → 0,615 mA. El mismo 3952 mV con 100 Ω da 40,45 mA (correcto), así que no depende del voltaje. Afecta a la corriente de sleep cuando está en ese rango.
- A 5000 mV con 100 Ω (50 mA) el regulador depende del USB: con el puerto a ~4,6 V bajo carga se midió +4,92 % tras 1 s de estabilización; en el rango útil de LiIon (≤4200 mV) el error es <2 %.
- Brownout se disparó por caída de corriente óhmica (V/R), no por un reinicio real: con una resistencia pura no hay memoria que corromper, pero el algoritmo se ejerce igual.

## Limitaciones generales

- **El PPK2 no mide el voltaje de salida (`VOUT`)**: el hardware y `ppk2-api` únicamente devuelven muestras de corriente (µA) y los 8 pines digitales (`D0–D7`), sin telemetría de tensión. El voltaje mostrado en la aplicación es el *setpoint* enviado al regulador (`REGULATOR_SET`), no una lectura real. Bajo carga (por resistencia interna de los shunts de autorango, cables o caída del USB), la tensión real en el DUT puede ser menor que la configurada (p. ej. `3,55 V` configurando `3,7 V`). Si se requiere precisión en tensión bajo carga, mídela con un multímetro en el DUT o usa el modo **Ampere meter** con una fuente externa.
- La integración usa la API verificada de `ppk2-api 0.9.2` (`PPK2_API`, `get_data/get_samples`, `set_source_voltage`, `toggle_DUT_power`, `start_measuring/stop_measuring`, `use_source_meter/ampere_meter`). Durante el ensayo se detectó y corrigió un fallo de robustez: la metadata de calibración podía contener bytes binarios y `ppk2-api` lanzaba `UnicodeDecodeError`, abortando la conexión.
- El **trigger por umbral** se implementó por software sobre las muestras; no se usó el pin digital del PPK2 como disparo hardware externo.
- La **calibración/offset** de µA en sleep depende del PPK2 y su firmware; no se aplicó la corrección manual de offset que el BattLab-One original hacía por resistor.
- Rendimiento a 100 kSPS en capturas muy largas: se usa buffering numpy + decimación min/max para graficar, validado en el PC del ensayo.
- Verificado con hardware real: arranque, captura activa/sleep, barrido escalonado y rápido, rampa continua y con micro-pasos, detección de ciclos, brownout, cancelación, persistencia JSON/CSV y cambio de modo. Ver `test/analisis.md`.

## Licencia

MIT. Ver `LICENSE`. Código/idea original: Bluebird Labs LLC (BattLab-One).
