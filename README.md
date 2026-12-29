# Battlab PPK2

Aplicación de escritorio en Python para medir consumo eléctrico y estimar autonomía de batería usando un **Nordic Power Profiler Kit II (PPK2)**.

Está basada en [BattLab-One](https://github.com/petersdw1/Battlab-One) de Bluebird Labs (licencia MIT), conservando su modelo de perfiles SOC/OCV y capacidad efectiva, adaptado al PPK2 y con soporte para barridos de descarga.

## Aviso sobre el estado del proyecto

**Este proyecto está en desarrollo.** Las funciones y los resultados de medición todavía requieren pruebas y validación con distintos equipos, cargas y condiciones de uso. Pueden existir errores, limitaciones y cambios en la interfaz o en los cálculos.

Antes de usar los resultados para tomar decisiones de diseño o estimar la autonomía de un dispositivo, verifica las mediciones con instrumentos de referencia y revisa los parámetros utilizados. Queda trabajo pendiente de desarrollo, pruebas y documentación.

## Qué hace

- **Control del PPK2**: modos **Source Meter** (el PPK2 alimenta al DUT entre `0,8 V` y `5,0 V`) y **Ampere Meter** (fuente externa).
- **Captura Activa y Sleep**: medición a 100 kSPS con disparo opcional por **umbral de corriente (mA)** o por cualquiera de los **8 pines digitales (`D0–D7`)** del PPK2.
- **Estimación de vida y Optimización**: calcula capacidad efectiva, corriente promedio ponderada y autonomía (horas/días), con columna *Optimizado* para probar escenarios sin volver a medir.
- **Barrido de descarga**: configura voltaje de inicio y fin, velocidad objetivo en mV/s, paso máximo, captura y estabilización. Mide una corriente media por nivel e integra la autonomía por tramos de SOC. Prepara el estado del equipo antes de cada corrida y guarda los resultados para compararlos. También incluye búsqueda de *brownout*.
- **Perfiles y exportación**: guardado/carga en JSON, comparación entre perfiles y exportación a CSV.
- **Calibración de ganancias**: ajuste de cinco ganancias de sesión en Battlab, con propuesta basada en una referencia resistiva.
- **Interfaz**: idioma **ESP / EN**, tema **Oscuro / Claro** y modo simulación (`--mock`) para usar sin hardware.

## Organización del repositorio

```
PPK2_BatLife/
├── main.py                  # Punto de entrada de la aplicación (--mock, --demo, --smoke-test)
├── core/                    # Lógica de negocio y comunicación con hardware (sin UI)
│   ├── battery.py           # Cálculo de SOC, capacidad efectiva y vida de batería
│   ├── capture.py           # Hilo de captura, buffers numpy y disparo (umbral / D0–D7)
│   ├── ppk2_driver.py       # Wrapper de ppk2-api + simulador FakePPK2
│   ├── sweep.py             # Barrido de descarga, rampa, brownout y exportación CSV/JSON
│   ├── profiles.py          # Persistencia de perfiles y exportación CSV
│   ├── paths.py             # Rutas de recursos y datos de usuario
│   └── version.py           # Nombre y versión del proyecto
├── ui/                      # Interfaz gráfica (CustomTkinter + Matplotlib)
│   ├── app.py               # Ventana principal y flujo de medición
│   ├── windows.py           # Ayuda, Acerca de, Comparación y Resultados de barrido
│   ├── plots.py             # Gráficos embebidos y barra de herramientas
│   ├── theme.py             # Paletas de color y traducciones ESP/EN
│   └── demo.py              # Recorrido automático para capturas
├── SOC_profiles/            # Perfiles CSV de baterías (LiIon, LiFePO4, CR2032, NiMH, etc.)
├── tests/                   # Tests unitarios (pytest)
├── test/                    # Scripts y datos de validación con hardware real
├── docs/                    # Generador y archivos del manual de usuario (DOCX/PDF)
├── .github/workflows/       # Workflow de CI/CD para compilar y publicar el .exe en GitHub
├── BattLab-PPK2.spec        # Configuración de PyInstaller (--onedir)
├── build.bat                # Script de compilación portable para Windows
├── installer.iss            # Script opcional de instalador (Inno Setup 6)
└── requirements.txt         # Dependencias de Python
```

## Ejecución desde código fuente

Requisitos: Python 3.10+ (recomendado 3.12) y un PPK2 conectado por USB (o `--mock` sin hardware).

```bash
python -m venv .venv
.venv\Scripts\activate      # En Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

# Con hardware real
python main.py

# Sin hardware (simulación)
python main.py --mock
```

### Tests

```bash
python -m pytest -q
```

## Notas importantes de medición

- **Sin selector de shunt**: el PPK2 cambia de rango automáticamente.
- **Aislar el depurador / UART**: si el DUT comparte otra conexión a tierra con la PC (J-Link, UART, USB), parte de la corriente puede desviarse sin pasar por el PPK2.
- **El PPK2 no mide `VOUT`**: el voltaje mostrado en la app es el *setpoint* enviado al regulador, no una lectura real. Bajo carga, la resistencia de los shunts internos y cables puede hacer que la tensión en el DUT sea menor que la configurada. Si necesitas precisión en tensión bajo carga, mídela en el DUT con un multímetro o usa el modo **Ampere Meter** con fuente externa.
- **Perfiles SOC**: cualquier `.csv` colocado en `SOC_profiles/` (junto al `.exe` o en la raíz del repo) se carga automáticamente al iniciar. Al cambiar el perfil en la GUI, la capacidad (tomada de la cabecera `Capacity=`), el voltaje de corte, el voltaje de salida y el rango de barrido se recalculan a partir de la curva OCV y la tecnología del archivo; los perfiles con sufijo `_2`/`_3` ya incluyen la curva escalada en serie y dejan Celdas en 1.

### Ensayos de banco

El [análisis de ensayos](test/analisis.md) reúne los barridos con cargas resistivas de [test/test_rload](test/test_rload/) y el registro del gauge de [test/test_lipo](test/test_lipo/) durante una prueba de protección por bajo voltaje. Incluye gráficas de error, resistencia aparente, tensión y corriente, además del evento UVP.

Para regenerar el informe y las gráficas, ejecutá `python test/generar_analisis.py`.

## Calibración de ganancias por sesión

El botón **Calibración**, junto a **Ayuda**, permite ajustar cinco multiplicadores de corriente entre 0,9 y 1,1. **Aplicar sesión** los activa en la conversión de las capturas nuevas. Battlab no envía ganancias al PPK2. Los valores se conservan al reconectar durante la misma sesión y vuelven a 1 al reiniciar la aplicación.

Para proponer un factor, conectá una resistencia estable, habilitá la salida e ingresá su resistencia real y la tensión medida en sus bornes. **Medir y proponer factor** identifica el rango dominante y calcula `ganancia_nueva = ganancia_actual × (V/R) / I_leída`. Revisá la propuesta y pulsá **Aplicar sesión**. Si aparecen varios rangos, elegí otra carga o tensión. Repetí con cargas adecuadas y verificá con referencias independientes.

**Restablecer** prepara factores unitarios. Pulsá **Aplicar sesión** para activarlos. Los resultados ya capturados conservan sus valores originales. El intervalo de ajuste es una decisión de la interfaz y no certifica la exactitud del instrumento.

## Manual de usuario

Disponible en [PDF](docs/Manual_BattLab-PPK2_v1.0.2.pdf) y [Word editable](docs/Manual_BattLab-PPK2_v1.0.2.docx). Incluye la ventana de calibración, los ajustes de sesión y un ejemplo con resistencia simulada.

Para actualizar las capturas de calibración desde un escritorio Windows interactivo, ejecutá `python docs/capture_calibration.py`. Para regenerar el manual a partir de las figuras existentes, ejecutá `python docs/build_manual.py`. Se requieren `python-docx`, Pillow y LibreOffice para la generación del PDF.

## Compilar el ejecutable (Windows)

```bat
build.bat
```

Genera el paquete portable en `dist\BattLab-PPK2\` (con `BattLab-PPK2.exe` y `SOC_profiles/` externo) y el comprimido `dist\BattLab-PPK2-v<version>-win64.zip`, ejecutando además un *smoke test* automático (`--mock --smoke-test`).

## Deployment en GitHub (`.exe`)

El repositorio incluye el workflow [`.github/workflows/release.yml`](.github/workflows/release.yml), que en Windows:
1. Ejecuta `pytest` para validar el código.
2. Compila `BattLab-PPK2.exe` con PyInstaller y corre el *smoke test*.
3. Publica automáticamente `BattLab-PPK2-v<version>-win64.zip` como **GitHub Release** al crear un tag de versión (o manualmente desde la pestaña *Actions*):

```bash
git tag v1.0.1
git push origin v1.0.1
```

## Licencia

MIT. Ver [LICENSE](LICENSE). Basado en **BattLab-One** de Bluebird Labs LLC.
