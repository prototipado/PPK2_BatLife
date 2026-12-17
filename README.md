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

Usa el `FakePPK2` integrado y recorre solo el flujo completo de la aplicación (sin hardware): inicio sin conexión, conexión simulada, configuración de batería, captura activa, captura sleep, resultados, selección de rango, what-if, comparación de perfiles, error de desconexión, acerca de y selector de química. Mientras avanza guarda capturas PNG con `Pillow` (`ImageGrab`, con `mss` como alternativa si está instalado) y, al terminar, genera un `index.html` con miniaturas ordenadas por tema y tamaño.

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

- `01_inicio_sin_conexion.png` … `14_selector_quimica.png`: 14 capturas de la ventana (incluye diálogos y selector desplegado).
- `graf_activo_XX.png`, `graf_sleep_XX.png`, `graf_soc_XX.png`: las tres figuras de matplotlib de cada paso, exportadas aparte a 150 dpi (sin el marco de la ventana).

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

## Compilar el ejecutable (Windows, sin Python en el equipo destino)

El proyecto incluye un script de build reproducible que genera un paquete portable (`--onedir`) con PyInstaller.

### Requisitos de build

- Windows 10/11 x64
- Python **3.12 o 3.13** recomendado (PyInstaller suele ir por detrás en versiones muy nuevas; el script avisa si detecta una versión > 3.13)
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
  LICENSE
  README.md
  requirements.txt
```

## Limitaciones / no verificado sin hardware real

- No se pudo probar contra un **PPK2 físico** en este entorno (no hay hardware conectado). La integración usa la API verificada de `ppk2-api 0.9.2` (`PPK2_API`, `get_data/get_samples`, `set_source_voltage`, `toggle_DUT_power`, `start_measuring/stop_measuring`, `use_source_meter/ampere_meter`).
- El **trigger por umbral** se implementó por software sobre las muestras; no se usó el pin digital del PPK2 como disparo hardware externo (la librería expone bits digitales, pero el cableado/semántica depende del setup).
- La **calibración/offset** de µA en sleep depende del PPK2 y su firmware; no se aplicó la corrección manual de offset que el BattLab-One original hacía por resistor (el PPK2 autorango y calibra internamente).
- Rendimiento a 100 kSPS en capturas muy largas: se usa buffering numpy + decimación min/max para graficar, pero conviene validar en PC objetivo.
- Probado el arranque de UI en modo `--mock` (smoke test) y los tests de batería; no se ejecutó un flujo completo con medición real.

## Licencia

MIT. Ver `LICENSE`. Código/idea original: Bluebird Labs LLC (BattLab-One).
