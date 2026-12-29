"""Build the editable BattLab PPK2 DOCX and its PDF release copy.

Run with a Python interpreter that has python-docx installed:
  python docs/build_manual.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
FIGURES = {f["number"]: f for f in json.loads((DOCS / "figures.yaml").read_text(encoding="utf-8"))}
DOCX_OUT = DOCS / "Manual_BattLab-PPK2_v1.0.2.docx"
PDF_OUT = DOCS / "Manual_BattLab-PPK2_v1.0.2.pdf"
BLUE = "1776A8"
GRAY = "59636E"


def shade(cell, color):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), color)
    tc_pr.append(shd)


def set_cell_text(cell, text, bold=False, color=None):
    cell.text = ""
    p = cell.paragraphs[0]
    run = p.add_run(text)
    run.bold = bold
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def hyperlink(paragraph, text, url):
    rel = paragraph.part.relate_to(url,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), rel)
    run = OxmlElement("w:r")
    props = OxmlElement("w:rPr")
    color = OxmlElement("w:color"); color.set(qn("w:val"), BLUE); props.append(color)
    underline = OxmlElement("w:u"); underline.set(qn("w:val"), "single"); props.append(underline)
    run.append(props)
    txt = OxmlElement("w:t"); txt.text = text; run.append(txt)
    link.append(run); paragraph._p.append(link)


def field(paragraph, code):
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar"); begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText"); instr.set(qn("xml:space"), "preserve"); instr.text = code
    separate = OxmlElement("w:fldChar"); separate.set(qn("w:fldCharType"), "separate")
    result = OxmlElement("w:t"); result.text = "1"
    end = OxmlElement("w:fldChar"); end.set(qn("w:fldCharType"), "end")
    for item in (begin, instr, separate, result, end): run._r.append(item)


def add_toc(doc):
    # Keep a populated TOC in the exported PDF as well as the editable DOCX.
    # Page references are generated alongside this fixed layout and refreshed
    # whenever this script is revised.
    entries = [
        ("1. Antes de empezar", "3", 0), ("2. Conectar el PPK2 y el DUT", "4", 0),
        ("3. Preparar batería y salida", "7", 0), ("4. Capturar consumo activo", "9", 0),
        ("5. Capturar consumo sleep", "11", 0), ("6. Resultados, optimización y perfiles", "13", 0),
        ("7. Exportar datos", "16", 0), ("8. Barrido de descarga", "17", 0),
        ("9. Comprobar la medición", "20", 0), ("10. Interfaz, apariencia y ayuda", "24", 0),
        ("11. Solución de problemas", "25", 0), ("12. Seguridad y buenas prácticas", "27", 0),
        ("A. Cálculo de autonomía", "28", 0), ("B. Perfiles SOC/OCV", "29", 0),
        ("C. Términos", "30", 0), ("D. Acerca de y referencias", "31", 0),
    ]
    for title, page, indent in entries:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(1)
        p.paragraph_format.left_indent = Cm(indent)
        p.paragraph_format.tab_stops.add_tab_stop(Cm(16), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        p.paragraph_format.keep_together = True
        p.add_run(f"{title}\t{page}").font.size = Pt(9.5)


def figure(doc, num, width=15.7, annotated=False):
    item = FIGURES[num]
    key = "annotated" if annotated else "clean"
    path = DOCS / item[key]
    if not path.exists() and item.get("svg"):
        path = DOCS / item["svg"]
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_together = True
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(str(path), width=Cm(width))
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = cap.add_run(f"Figura {num}. {item['caption']}.")
    r.italic = True; r.font.size = Pt(9); r.font.color.rgb = RGBColor.from_string(GRAY)


def paragraph(doc, text, style=None):
    p = doc.add_paragraph(style=style)
    p.paragraph_format.space_after = Pt(5)
    p.add_run(text)
    return p


def bullet(doc, text):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(2)
    p.add_run(text)


def heading(doc, num, title, level=1):
    return doc.add_heading(f"{num} {title}", level=level)


def start_section(doc, num, title, outcome, page=True):
    h = heading(doc, num, title, 1)
    if page:
        h.paragraph_format.page_break_before = True
    p = doc.add_paragraph()
    r = p.add_run("Al terminar: "); r.bold = True; r.font.color.rgb = RGBColor.from_string(BLUE)
    p.add_run(outcome)


def build():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.top_margin, sec.bottom_margin = Cm(2.0), Cm(1.8)
    sec.left_margin, sec.right_margin = Cm(2.2), Cm(2.0)
    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Calibri"; normal.font.size = Pt(10.5)
    normal.paragraph_format.line_spacing = 1.12
    for name, size in (("Heading 1", 19), ("Heading 2", 14), ("Heading 3", 11.5)):
        st = styles[name]; st.font.name = "Calibri"; st.font.size = Pt(size)
        st.font.bold = True; st.font.color.rgb = RGBColor.from_string(BLUE)
        st.paragraph_format.keep_with_next = True
    header = sec.header.paragraphs[0]
    header.text = "BATTLAB PPK2  |  MANUAL DE USUARIO"
    header.style = styles["Caption"]
    header.runs[0].font.color.rgb = RGBColor.from_string(GRAY)
    footer = sec.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.add_run("BattLab PPK2 v1.0.2  ·  Página ")
    field(footer, "PAGE")

    # Cover
    p = doc.add_paragraph(); p.paragraph_format.space_before = Pt(90)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("BattLab PPK2"); r.bold = True; r.font.size = Pt(32)
    r.font.color.rgb = RGBColor.from_string(BLUE)
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("Manual de usuario"); r.bold = True; r.font.size = Pt(22)
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run("Medición de consumo y estimación de vida con Nordic Power Profiler Kit II").italic = True
    doc.add_paragraph(" ")
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(DOCS / FIGURES[1]["clean"]), width=Cm(15.5))
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run("Versión del manual 1.3  ·  Aplicación 1.0.2").bold = True
    paragraph(doc, "Documento en español. Las capturas usan FakePPK2 y son ilustrativas; no representan una medición física ni una calibración.")

    doc.add_page_break(); heading(doc, "", "Aviso legal y alcance", 1)
    paragraph(doc, "BattLab PPK2 es una aplicación independiente. PPK2 y Power Profiler Kit II son nombres de producto de Nordic Semiconductor. Este proyecto no está afiliado, patrocinado ni certificado por Nordic Semiconductor.")
    paragraph(doc, "La aplicación deriva de BattLab-One de Bluebird Labs LLC, distribuido bajo MIT. Se conserva la atribución indicada por el proyecto original y la licencia completa se encuentra en el archivo LICENSE junto al código.")
    paragraph(doc, "Este manual explica el uso de la versión 1.0.2. La GUI y los resultados pueden cambiar en versiones posteriores. Las estimaciones sirven para comparar escenarios de consumo; no sustituyen pruebas de autonomía en el producto final.")
    heading(doc, "", "Índice", 1); add_toc(doc)

    # 1
    start_section(doc, "1.", "Antes de empezar", "tendrás instalados la aplicación y los perfiles de batería necesarios.")
    heading(doc, "1.1", "Requisitos", 2)
    bullet(doc, "Windows 10/11 de 64 bits, PPK2 conectado por USB y cable de datos.")
    bullet(doc, "BattLab-PPK2.exe o Python 3.12 con las dependencias del proyecto.")
    bullet(doc, "El directorio SOC_profiles con archivos CSV. En la versión empaquetada debe permanecer junto al ejecutable.")
    heading(doc, "1.2", "Carpeta de instalación", 2); paragraph(doc, "Descomprime la distribución completa en una carpeta escribible. No ejecutes el programa desde dentro de un ZIP. Conserva LICENSE, README.md y SOC_profiles.")
    figure(doc, 4, width=13.8)
    heading(doc, "1.3", "Primera ejecución", 2)
    paragraph(doc, "Inicia BattLab-PPK2.exe. En Windows, permite el acceso al puerto serie si el firewall o el controlador USB lo pregunta. La aplicación no requiere conexión a Internet para medir.")
    paragraph(doc, "La interfaz puede usarse con el dispositivo real o con el modo de simulación de desarrollo. Las capturas de este manual se generaron con datos simulados.")

    # 2
    start_section(doc, "2.", "Conectar el PPK2 y el DUT", "el PPK2 estará conectado y el dispositivo bajo prueba (DUT) recibirá alimentación desde VOUT.")
    heading(doc, "2.1", "Conexión eléctrica", 2)
    paragraph(doc, "Conecta VOUT del PPK2 al positivo de alimentación del DUT y el GND del PPK2 al retorno del DUT. Usa cables cortos y firmes. El DUT debe alimentarse desde el PPK2 durante la medición para que la corriente pase por el medidor.")
    figure(doc, 2, width=15.5); figure(doc, 3, width=14)
    paragraph(doc, "La figura del equipo es un marcador pendiente: identifica los conectores en el dispositivo real y reemplaza esa imagen antes de distribuir una edición con fotografía. No uses una posición de pin inferida de este esquema.")
    heading(doc, "2.2", "Aislar el depurador", 2)
    paragraph(doc, "Un UART, SWD, USB o programador conectado puede proporcionar un camino de retorno a tierra y desviar parte de la corriente fuera del PPK2. Desconecta esas conexiones o usa aislamiento galvánico cuando la configuración lo permita.")
    figure(doc, 6, width=15.5)
    heading(doc, "2.3", "Conexión desde la aplicación", 2)
    paragraph(doc, "En la barra superior pulsa Refrescar, selecciona el puerto serial del PPK2 y pulsa Conectar. Si dejas la selección automática, la aplicación intenta detectar el dispositivo compatible. Confirma que el indicador cambie a conectado.")
    figure(doc, 5, width=15.5)

    # 3
    start_section(doc, "3.", "Preparar batería y salida", "habrás definido el modelo de batería y la tensión segura para el DUT.")
    paragraph(doc, "Completa el Paso 1 antes de encender la salida. Los campos tienen unidades explícitas; revisa el número de celdas y el voltaje de corte para que coincidan con el pack real.")
    bullet(doc, "Química (perfil SOC): elige el CSV cuya curva de voltaje representa la batería. Al cambiarlo, la app ajusta automáticamente la capacidad (cabecera Capacity del CSV), el corte, el voltaje de salida y el rango de barrido según la curva OCV y la tecnología del perfil; después puedes editar esos valores a mano.")
    bullet(doc, "Capacidad (mAh): introduce capacidad nominal o efectiva según el escenario que quieras modelar.")
    bullet(doc, "Celdas: número en serie; Celdas en paralelo: número de ramas en paralelo.")
    bullet(doc, "Corte DUT (V): tensión mínima del modelo para dejar de contabilizar capacidad utilizable.")
    bullet(doc, "Voltaje salida (V): tensión que el PPK2 aplica al DUT en modo Source.")
    figure(doc, 7, width=15.5)
    heading(doc, "3.1", "Encender y apagar la salida", 2)
    paragraph(doc, "Pulsa Encender solo después de revisar la tensión. La casilla Encender salida al capturar permite que la captura active la salida según el flujo de la app. Pulsa Apagar antes de cambiar cables o el DUT.")
    paragraph(doc, "La tensión de salida es fija durante la captura normal; BattLab integra el perfil SOC/OCV para estimar cuándo se alcanza el corte. No simula una descarga química dinámica del pack real.")
    figure(doc, 18, width=15)

    # 4
    start_section(doc, "4.", "Capturar consumo activo", "tendrás una captura de la corriente durante el comportamiento activo del producto.")
    paragraph(doc, "Activa el DUT en la condición que quieras estudiar: por ejemplo, arranque, transmisión de radio o actualización de pantalla. Introduce Duración (s) y pulsa Capturar activa. La gráfica crece mientras la lectura está en curso; Detener cancela la adquisición.")
    figure(doc, 8, width=15.5); figure(doc, 9, width=15.5)
    heading(doc, "4.1", "Disparo por umbral", 2)
    paragraph(doc, "Usar disparo (umbral) comienza o alinea la captura al detectar que la corriente cruza el umbral (mA). Es una condición detectada en el software a partir de las muestras; no es una entrada de disparo digital ni una señal externa de hardware.")
    heading(doc, "4.2", "Interpretar el gráfico activo", 2)
    paragraph(doc, "El eje horizontal indica tiempo y el vertical corriente. Revisa picos de arranque, pulsos repetitivos, nivel de fondo y estabilidad. Una captura corta puede no incluir eventos lentos o periódicos.")

    # 5
    start_section(doc, "5.", "Capturar consumo sleep", "tendrás una medición del consumo de bajo consumo usada para completar el ciclo.")
    paragraph(doc, "Pon el firmware del DUT en el estado sleep que quieras evaluar; no basta con dejar la placa sin actividad si el firmware aún mantiene periféricos encendidos. Configura Duración (s) y pulsa Capturar sleep.")
    figure(doc, 10, width=15.5); figure(doc, 11, width=15.5)
    figure(doc, 12, width=15.5)
    paragraph(doc, "La vida estimada combina las corrientes y duraciones de las fases. Una medición sleep debe durar lo suficiente para estabilizar el promedio y capturar despertares ocasionales.")

    # 6
    start_section(doc, "6.", "Resultados, optimización y perfiles", "podrás comparar la medición Capturado con un escenario Optimizado reproducible.")
    paragraph(doc, "La tabla de resultados muestra estadísticas de corriente y estimaciones calculadas con la configuración de batería. Lee las unidades de cada campo; los promedios pueden variar si la carga cambia entre capturas.")
    figure(doc, 13, width=15.5); figure(doc, 26, width=15.5)
    heading(doc, "6.1", "Seleccionar una región de interés", 2)
    paragraph(doc, "En la gráfica activa o sleep, arrastra sobre el intervalo que representa el comportamiento que deseas evaluar. La selección muestra acciones para usar ese intervalo en Optimizado; confirma la fase y pulsa Aplicar a optimizado.")
    figure(doc, 14, width=15.5)
    heading(doc, "6.2", "Interpretar el escenario optimizado", 2)
    paragraph(doc, "Optimizado permite cambiar valores hipotéticos y recalcular la vida. En esta versión, los promedios de ambas fases alimentan el cálculo. No interpreta ese valor como una mejora medida: es una simulación que debes validar en el DUT.")
    figure(doc, 15, width=15.5)
    heading(doc, "6.3", "Guardar, abrir y comparar perfiles", 2)
    paragraph(doc, "Usa Guardar perfil para conservar la configuración y resultados disponibles. Abrir perfil restaura un archivo guardado. Comparar perfiles permite cargar dos perfiles y revisar sus diferencias.")
    figure(doc, 16, width=15.5); figure(doc, 28, width=15.5)

    # 7
    start_section(doc, "7.", "Exportar datos", "tendrás archivos CSV que podrás revisar en una hoja de cálculo o procesar con código.")
    paragraph(doc, "Exportar CSV activo y Exportar CSV sleep guardan las muestras de cada fase por separado. Conserva el nombre de archivo y las unidades; no confundas las muestras exportadas con la tabla de resumen del perfil.")
    figure(doc, 27, width=15.5)
    heading(doc, "7.1", "Perfiles SOC/OCV", 2)
    paragraph(doc, "Los perfiles de química contienen puntos de SOC, voltaje de circuito abierto y, si está disponible, resistencia equivalente (ESR). El formato base usa columnas SOC(%), Open Voltage(V), ESR(ohm). Revisa el encabezado y la monotonía de SOC al importar un perfil propio.")
    figure(doc, 17, width=15.5)

    # 8
    start_section(doc, "8.", "Barrido de descarga", "podrás observar corriente y comportamiento del DUT en varios voltajes de alimentación.")
    paragraph(doc, "El barrido aplica voltajes decrecientes al DUT y registra una corriente media en cada nivel. Prepara el estado deseado del equipo antes de iniciar. La aplicación no identifica ni cambia ese estado. Guarda una corrida por estado si quieres compararlas.")
    heading(doc, "8.1", "Configurar el recorrido", 2)
    bullet(doc, "V inicio y V fin (V) fijan los extremos de la salida del PPK2. Inicio debe ser mayor que fin y ambos deben estar dentro del rango del PPK2.")
    bullet(doc, "Velocidad (mV/s) fija la cadencia objetivo entre niveles. Paso máx. (mV) define la separación máxima entre mediciones. Un paso menor produce más puntos.")
    bullet(doc, "Captura (s) define cuánto tiempo se promedian las muestras en cada nivel. Estabilización (s) fija la espera mínima antes de medir. La estabilización automática puede esperar hasta el máximo configurado.")
    bullet(doc, "El criterio ESR usa la captura inicial para estimar la caída interna de la batería. Selecciona Ninguna para desactivar la corrección. Reiniciar medición por paso reinicia la adquisición y puede prolongar el recorrido.")
    figure(doc, 20, width=15.5); figure(doc, 21, width=15.5)
    heading(doc, "8.2", "Tiempo e interpretación", 2)
    paragraph(doc, "Con un paso de 25 mV y velocidad de 5 mV/s, el intervalo objetivo es 5 s. Si la espera y la captura necesitan más tiempo, el barrido tarda más. La salida cambia por niveles discretos. El último paso puede ser menor para alcanzar V fin.")
    figure(doc, 22, width=15.5)
    paragraph(doc, "La curva muestra la corriente media observada en cada voltaje. Una captura corta puede perder eventos poco frecuentes. Guarda JSON o CSV desde la ventana de resultados. La vida integrada corresponde al tramo de SOC cubierto y al rango utilizable del perfil.")
    figure(doc, 19, width=15.5)
    heading(doc, "8.3", "Brownout y parada", 2).paragraph_format.page_break_before = True
    paragraph(doc, "Brownout puede llevar el DUT a un estado de reinicio o inestabilidad. Lee el cuadro de confirmación y continúa solo si el equipo puede tolerarlo. La parada de emergencia interrumpe el barrido; comprueba el estado de salida antes de desconectar.")
    figure(doc, 23, width=15.5)

    # 9
    start_section(doc, "9.", "Comprobar la medición", "habrás verificado de forma funcional un punto de corriente con una resistencia conocida.")
    paragraph(doc, "Para una comprobación sencilla, conecta una resistencia de precisión entre VOUT y GND, configura un voltaje seguro y compara la corriente esperada I = V/R con la lectura. Usa una potencia nominal suficiente y evita que la resistencia se caliente en exceso.")
    figure(doc, 29, width=15.5)
    table = doc.add_table(rows=1, cols=4); table.style = "Light Shading Accent 1"; table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for c, txt in zip(table.rows[0].cells, ("R", "VOUT", "I esperada", "Uso orientativo")): set_cell_text(c, txt, True, "FFFFFF"); shade(c, BLUE)
    for row in (("1 kΩ", "3,0 V", "3,0 mA", "rango medio"), ("10 kΩ", "3,0 V", "300 µA", "bajo consumo"), ("100 kΩ", "3,0 V", "30 µA", "corrientes pequeñas"), ("1 MΩ", "3,0 V", "3 µA", "corriente muy baja")):
        cells = table.add_row().cells
        for c, txt in zip(cells, row): set_cell_text(c, txt)
    paragraph(doc, "Como referencia del fabricante, PPK2 especifica exactitudes medias de ±10 % en varios rangos hasta 50 mA y ±15 % entre 50 y 1000 mA, más offsets por rango. Consulta la tabla vigente del fabricante para el rango concreto. Esta prueba es funcional, no una calibración ni un certificado metrológico.")
    p = doc.add_paragraph(); hyperlink(p, "Nordic Semiconductor: Measurement accuracy", "https://docs.nordicsemi.com/r/bundle/ug_ppk2/page/ug/ppk/ppk_measure_accuracy.html")
    heading(doc, "9.1", "Ganancias de la sesión", 2)
    paragraph(doc, "Abrí Calibración junto a Ayuda. Los cinco controles corresponden a los rangos de corriente y admiten factores entre 0,9 y 1,1. Editá los valores y pulsá Aplicar sesión. Los factores se aplican en la conversión de capturas nuevas, sin enviarse al PPK2.")
    figure(doc, 31, width=10.5)
    paragraph(doc, "Restablecer prepara factores unitarios. Aplicar sesión confirma los cambios. Los factores se conservan al reconectar durante la misma sesión y vuelven a 1 al reiniciar la aplicación.")
    figure(doc, 32, width=10.5)
    heading(doc, "9.2", "Proponer una ganancia con una resistencia", 2)
    paragraph(doc, "Con una carga resistiva estable, activá la salida e ingresá la resistencia real en ohmios y la tensión medida en sus bornes. Medir y proponer factor toma muestras e identifica el rango dominante. Si mezcla rangos, cambiá la carga o tensión y repetí. La propuesta se calcula como ganancia actual × (V/R) / corriente leída, con unidades compatibles.")
    figure(doc, 33, width=10.5)
    paragraph(doc, "Revisá el factor antes de aplicarlo. Usá una referencia independiente adecuada y repetí para cada rango. La figura muestra una simulación de 100 kΩ a 3,7 V. El intervalo de ajuste no certifica la exactitud del instrumento. Este ajuste no constituye una calibración metrológica certificada.")

    # 10
    start_section(doc, "10.", "Interfaz, apariencia y ayuda", "reconocerás la barra superior, el panel Acerca de y la diferencia entre los temas disponibles.")
    paragraph(doc, "La barra superior contiene el estado de conexión, puerto, controles Conectar/Desconectar, selector Source/ampere, idioma, tema, Calibración, Ayuda y Acerca de. Los textos de modo reflejan el nombre del modo del PPK2.")
    figure(doc, 30, width=15.5)
    paragraph(doc, "Usá el selector de tema de la barra superior para alternar entre Oscuro y Claro. La aplicación conserva la preferencia para el próximo inicio. Ayuda abre la guía de secciones y opciones.")

    # 11
    start_section(doc, "11.", "Solución de problemas", "identificarás los fallos habituales de conexión, captura y resultados.")
    tbl = doc.add_table(rows=1, cols=2); tbl.style = "Light Shading Accent 1"; tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    for c, txt in zip(tbl.rows[0].cells, ("Síntoma", "Qué revisar")): set_cell_text(c, txt, True, "FFFFFF"); shade(c, BLUE)
    problems = [
        ("No aparece el PPK2", "Prueba otro cable USB de datos y otro puerto. Cierra nRF Connect u otras apps que tengan abierto el puerto. Pulsa Refrescar y selecciona el COM correcto."),
        ("Conecta y se desconecta", "Revisa el cable, el conector y la alimentación USB. Evita abrir el mismo dispositivo desde dos programas."),
        ("La corriente parece demasiado baja", "Confirma que el DUT se alimenta desde VOUT/GND y que no existe retorno por UART, debugger u otra fuente."),
        ("La captura no muestra el evento", "Aumenta duración, ajusta el umbral y comprueba el estado de firmware y salida. Verifica que el evento ocurrió durante la ventana de muestreo."),
        ("La estimación de vida no coincide", "Comprueba capacidad, serie/paralelo, corte, perfil SOC/OCV, tiempos y corrientes de ambas fases. Valida el producto real en condiciones representativas."),
        ("El barrido causa reinicios", "Detén el barrido, restaura un voltaje estable y revisa umbrales de brownout y el rango permitido por el DUT."),
        ("No abre un perfil", "Comprueba permisos, extensión, formato CSV/JSON esperado y que el archivo no esté abierto con bloqueo exclusivo."),
    ]
    for a, b in problems:
        cells = tbl.add_row().cells; set_cell_text(cells[0], a, True); set_cell_text(cells[1], b)
    heading(doc, "11.1", "Desconexión durante captura", 2)
    paragraph(doc, "La aplicación muestra el error y detiene la lectura. Reconecta el PPK2 y repite la captura; no uses datos incompletos para comparar escenarios sin revisar la marca de error.")
    figure(doc, 1, width=15.5, annotated=True)
    paragraph(doc, "Guía de la vista general: A estado y puerto; B modo; C batería; D salida; E captura activa; F captura sleep; G gráficos de corriente; H perfil SOC/OCV; I resultados; J valores optimizados; K estadísticas; L acciones de perfil y exportación. La posición puede variar con el tamaño de ventana.")

    # 12
    start_section(doc, "12.", "Seguridad y buenas prácticas", "reducirás el riesgo de alimentar el DUT a una tensión incorrecta o interrumpir una prueba sin control.")
    bullet(doc, "Verifica polaridad y tensión antes de pulsar Encender.")
    bullet(doc, "No excedas los límites de tensión, corriente y potencia del PPK2, cables, DUT ni resistencias.")
    bullet(doc, "Detén la salida antes de cambiar el cableado. Asegura una referencia GND común y evita caminos de corriente paralelos no medidos.")
    bullet(doc, "Supervisa el barrido y las pruebas de brownout; no dejes el DUT sin vigilancia si puede calentarse o dañarse.")
    bullet(doc, "La estimación depende de condiciones ambientales, envejecimiento, temperatura, química, consumo dinámico y firmware; confirma el resultado con pruebas del producto final.")

    # Appendices
    start_section(doc, "A.", "Apéndice: cálculo de autonomía", "podrás interpretar qué datos determinan la estimación mostrada.")
    paragraph(doc, "Para dos estados, la corriente media ponderada se expresa como I_prom = (I_activa × t_activa + I_sleep × t_sleep) / (t_activa + t_sleep). El consumo y las duraciones se evalúan con unidades consistentes.")
    paragraph(doc, "La capacidad disponible se estima a partir del perfil SOC/OCV hasta el voltaje de corte. En el barrido, la estimación suma el tiempo calculado para cada intervalo de capacidad y corriente medida. El resultado es sensible al perfil, al corte y al patrón real de uso.")
    paragraph(doc, "Para una referencia visual del ciclo activo/sleep, la curva de corte y la suma por tramos, consulta las figuras 12, 18 y 19.")
    start_section(doc, "B.", "Apéndice: estructura de perfiles SOC/OCV", "podrás revisar y preparar un archivo de perfil compatible.")
    paragraph(doc, "El directorio SOC_profiles contiene perfiles CSV. El encabezado típico es SOC(%), Open Voltage(V), ESR(ohm). Cada fila aporta un punto; usa coma como separador, punto decimal y valores numéricos. Conserva una copia antes de editar los perfiles incluidos.")
    paragraph(doc, "La figura 17 muestra el selector de perfil SOC/OCV en la interfaz.")
    start_section(doc, "C.", "Apéndice: términos", "distinguirás las abreviaturas principales usadas por la interfaz.")
    terms = [("DUT", "Dispositivo bajo prueba."), ("PPK2", "Power Profiler Kit II de Nordic Semiconductor."),
             ("SOC", "State of Charge; estado de carga expresado en porcentaje."),
             ("OCV", "Open Circuit Voltage; voltaje en circuito abierto del perfil."),
             ("ESR", "Equivalent Series Resistance; resistencia serie equivalente del perfil."),
             ("Brownout", "Caída de tensión suficiente para provocar reinicio o comportamiento inestable del DUT."),
             ("Source", "Modo en el que PPK2 suministra tensión al DUT y mide la corriente."),
             ("FakePPK2", "Dispositivo simulado usado en demos y capturas, sin acceso al puerto físico.")]
    table = doc.add_table(rows=1, cols=2); table.style = "Light Shading Accent 1"
    for c, txt in zip(table.rows[0].cells, ("Término", "Significado")): set_cell_text(c, txt, True, "FFFFFF"); shade(c, BLUE)
    for a, b in terms:
        cells = table.add_row().cells; set_cell_text(cells[0], a, True); set_cell_text(cells[1], b)

    start_section(doc, "D.", "Acerca de", "conocerás la procedencia del software y las referencias técnicas consultadas.")
    paragraph(doc, "BattLab PPK2 es software independiente derivado de BattLab-One de Bluebird Labs LLC bajo licencia MIT. Consulta LICENSE para el texto íntegro y los avisos de copyright aplicables.")
    paragraph(doc, "Las referencias de PPK2 y exactitud se basan en documentación oficial de Nordic Semiconductor:")
    p = doc.add_paragraph(); hyperlink(p, "Power Profiler Kit II documentation", "https://docs.nordicsemi.com/bundle/ug_ppk2/page/ug/ppk/ppk_user_guide.html")
    p = doc.add_paragraph(); hyperlink(p, "Measurement accuracy", "https://docs.nordicsemi.com/r/bundle/ug_ppk2/page/ug/ppk/ppk_measure_accuracy.html")

    # Ask office applications to refresh fields such as TOC and page numbers.
    settings = doc.settings._element
    update = OxmlElement("w:updateFields"); update.set(qn("w:val"), "true"); settings.append(update)
    doc.save(DOCX_OUT)
    soffice = Path(r"C:\Program Files\LibreOffice\program\soffice.exe")
    if not soffice.exists():
        raise RuntimeError("LibreOffice no está instalado; se generó el DOCX pero no el PDF.")
    output_pdf = PDF_OUT
    if output_pdf.exists():
        try:
            output_pdf.unlink()
        except PermissionError:
            output_pdf = DOCS / "Manual_BattLab-PPK2_v1.0.0_actualizado.pdf"
            if output_pdf.exists(): output_pdf.unlink()
    with tempfile.TemporaryDirectory(prefix="battlab-lo-") as scratch:
        scratch = Path(scratch)
        profile_url = (scratch / "profile").as_uri()
        out_dir = scratch / "out"
        out_dir.mkdir()
        result = subprocess.run([str(soffice), "--headless", f"-env:UserInstallation={profile_url}",
                                 "--convert-to", "pdf:writer_pdf_Export", "--outdir", str(out_dir), str(DOCX_OUT)],
                                capture_output=True, text=True, timeout=120)
        created_pdf = out_dir / f"{DOCX_OUT.stem}.pdf"
        if result.returncode or not created_pdf.exists():
            raise RuntimeError(f"Error al exportar PDF: {result.stdout}\n{result.stderr}")
        shutil.copy2(created_pdf, output_pdf)
    if not output_pdf.exists():
        raise RuntimeError(f"Error al exportar PDF: {result.stdout}\n{result.stderr}")
    print(DOCX_OUT)
    print(output_pdf)


if __name__ == "__main__":
    build()
