"""Code-generated diagrams for the BattLab PPK2 user manual."""
from __future__ import annotations

import shutil
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Rectangle

from core.battery import load_soc_profile


BLUE = "#1776a8"
RED = "#b42318"
BLACK = "#202124"
GREEN = "#287a45"
GRAY = "#626b75"
YELLOW = "#f5d878"
BG = "#f5f7fa"


def _base(title: str, figsize=(10, 5)):
    fig, ax = plt.subplots(figsize=figsize)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 5)
    ax.axis("off")
    ax.text(0.3, 4.72, title, fontsize=16, fontweight="bold", color=BLACK, va="top")
    return fig, ax


def _box(ax, xy, wh, text, face="#ffffff", edge=BLUE, fontsize=11, color=BLACK,
         radius=0.08, weight="normal"):
    x, y = xy
    w, h = wh
    patch = FancyBboxPatch(xy, w, h, boxstyle=f"round,pad=0.05,rounding_size={radius}",
                          linewidth=1.6, edgecolor=edge, facecolor=face)
    ax.add_patch(patch)
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fontsize,
            color=color, fontweight=weight, wrap=True)
    return patch


def _arrow(ax, a, b, color=BLUE, text=None, style="-", width=1.8, rad=0):
    patch = FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=14,
                            linewidth=width, linestyle=style, color=color,
                            connectionstyle=f"arc3,rad={rad}")
    ax.add_patch(patch)
    if text:
        x = (a[0] + b[0]) / 2
        y = (a[1] + b[1]) / 2 + 0.16
        ax.text(x, y, text, ha="center", va="bottom", fontsize=9, color=color,
                bbox={"facecolor": BG, "edgecolor": "none", "pad": 1.5})


def _save(fig, out: Path, number: int, slug: str, *, svg=True):
    out.mkdir(parents=True, exist_ok=True)
    stem = f"fig_{number:02d}_{slug}"
    clean = out / f"{stem}_limpia.png"
    annotated = out / f"{stem}_anotada.png"
    fig.savefig(clean, dpi=200, bbox_inches="tight", facecolor=fig.get_facecolor())
    shutil.copyfile(clean, annotated)
    if svg:
        fig.savefig(out / f"{stem}.svg", bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    return {"clean": f"img/{clean.name}", "annotated": f"img/{annotated.name}",
            "svg": f"img/{stem}.svg" if svg else None}


def _connection(out):
    fig, ax = _base("Conexión del sistema de medición")
    _box(ax, (0.45, 2.05), (2.1, 1.45), "PC\nBattLab PPK2", face="#e8f3fa", edge=BLUE,
         fontsize=13, weight="bold")
    _box(ax, (4.0, 1.85), (2.2, 1.85), "PPK2\nSource meter\n\nVOUT  +   GND  −",
         face="#ffffff", edge=GRAY, fontsize=11, weight="bold")
    _box(ax, (7.55, 2.05), (1.95, 1.45), "DUT\n(dispositivo bajo prueba)",
         face="#f3f8f3", edge=GREEN, fontsize=12, weight="bold")
    _arrow(ax, (2.55, 3.1), (4.0, 3.1), BLUE, "USB / datos")
    _arrow(ax, (6.2, 3.25), (7.55, 3.25), RED, "VOUT (+)")
    _arrow(ax, (7.55, 2.25), (6.2, 2.25), BLACK, "GND (−)")
    ax.text(5.1, 0.95, "La corriente del DUT debe regresar por GND del PPK2", ha="center",
            fontsize=11, color=BLACK, fontweight="bold")
    return _save(fig, out, 2, "conexion_pc_ppk2_dut")


def _placeholder(out):
    fig, ax = _base("Vista del PPK2 y sus conectores", figsize=(8, 4.5))
    frame = Rectangle((1.25, 0.75), 7.5, 3.2, linewidth=2.0, linestyle="--",
                      edgecolor=GRAY, facecolor="#ffffff")
    ax.add_patch(frame)
    ax.text(5, 2.55, "Insertar foto propia del PPK2", ha="center", va="center",
            fontsize=17, fontweight="bold", color=GRAY)
    ax.text(5, 1.55, "Rotular solo después de identificar cada conector en el equipo real.",
            ha="center", va="center", fontsize=11, color=BLACK)
    out.mkdir(parents=True, exist_ok=True)
    (out / "ppk2_foto_PENDIENTE.txt").write_text(
        "Insertar una fotografía propia, frontal y nítida del Nordic PPK2.\n"
        "Rotular sobre la foto, tras verificar físicamente el equipo: USB, VOUT, GND y puerto digital.\n"
        "No reutilizar imágenes del manual de Nordic ni inferir la ubicación de los contactos.\n",
        encoding="utf-8")
    return _save(fig, out, 3, "ppk2_conectores_placeholder", svg=False)


def _tree(out):
    fig, ax = _base("Archivos de BattLab PPK2", figsize=(8, 4.5))
    lines = [
        ("BattLab-PPK2/", True),
        ("├── BattLab-PPK2.exe", False),
        ("├── LICENSE", False),
        ("├── README.md", False),
        ("└── SOC_profiles/", True),
        ("    ├── LiIon.csv", False),
        ("    ├── LiFePO4.csv", False),
        ("    └── ... otros perfiles", False),
    ]
    y = 4.0
    for text, is_folder in lines:
        ax.text(1.3, y, text, fontsize=12, family="DejaVu Sans Mono",
                color=BLUE if is_folder else BLACK, va="center",
                fontweight="bold" if is_folder else "normal")
        y -= 0.43
    ax.text(6.25, 2.0, "Mantén SOC_profiles\njunto al ejecutable.", ha="center", va="center",
            fontsize=11, color=GREEN, fontweight="bold",
            bbox={"boxstyle": "round,pad=0.45", "facecolor": "#edf7ef", "edgecolor": GREEN})
    return _save(fig, out, 4, "carpeta_instalacion", svg=False)


def _isolation(out):
    fig, ax = _base("Aísla las conexiones que desvían corriente", figsize=(10, 5.5))
    ax.text(2.45, 4.0, "Montaje incorrecto", ha="center", fontsize=13, fontweight="bold", color=RED)
    ax.text(7.6, 4.0, "Montaje correcto", ha="center", fontsize=13, fontweight="bold", color=GREEN)
    _box(ax, (0.45, 1.7), (1.5, 1.2), "PPK2", face="#fff", edge=GRAY, weight="bold")
    _box(ax, (3.0, 1.7), (1.45, 1.2), "DUT", face="#fff", edge=GRAY, weight="bold")
    _box(ax, (0.6, 0.5), (1.9, 0.72), "PC / debugger", face="#e8f3fa", edge=BLUE)
    _arrow(ax, (1.95, 2.6), (3.0, 2.6), RED, "VOUT / GND")
    _arrow(ax, (3.4, 1.7), (1.6, 1.22), BLUE, "UART / SWD sin aislar", style="--", rad=0.08)
    ax.text(2.5, 0.15, "Parte de la corriente retorna por la PC", color=RED, ha="center", fontsize=9)
    _box(ax, (5.4, 1.7), (1.45, 1.2), "PPK2", face="#fff", edge=GRAY, weight="bold")
    _box(ax, (8.05, 1.7), (1.45, 1.2), "DUT", face="#fff", edge=GRAY, weight="bold")
    _box(ax, (5.55, 0.5), (1.6, 0.72), "PC", face="#e8f3fa", edge=BLUE)
    _box(ax, (7.2, 0.5), (1.35, 0.72), "Aislador", face="#eef6fb", edge=BLUE, fontsize=9)
    _arrow(ax, (6.85, 2.6), (8.05, 2.6), RED, "VOUT / GND")
    _arrow(ax, (7.15, 0.86), (7.2, 0.86), BLUE)
    _arrow(ax, (7.85, 1.22), (8.45, 1.7), BLUE, "datos aislados", style="--", rad=-0.1)
    ax.text(7.5, 0.15, "Aísla datos o desconecta alimentación del debugger", color=GREEN,
            ha="center", fontsize=9)
    return _save(fig, out, 6, "aislacion_debugger_uart")


def _timeline(out):
    fig, ax = _base("Una captura activa y una captura sleep forman el ciclo", figsize=(10, 5))
    ax.plot([0.8, 0.8], [1.25, 3.25], color=GRAY, linewidth=1)
    ax.plot([0.8, 9.25], [1.25, 1.25], color=GRAY, linewidth=1)
    ax.add_patch(Rectangle((1.2, 1.25), 2.1, 1.65, facecolor="#f7c948", edgecolor=BLACK, alpha=0.9))
    ax.add_patch(Rectangle((3.3, 1.25), 5.75, 0.28, facecolor="#98c7df", edgecolor=BLUE, alpha=0.95))
    ax.text(2.25, 2.05, "ACTIVA\nmedir el evento", ha="center", va="center", fontsize=12, fontweight="bold")
    ax.text(6.15, 1.72, "SLEEP\nmedir el consumo bajo", ha="center", va="center", fontsize=11, color=BLACK)
    ax.text(2.25, 3.22, "t_activa", ha="center", fontsize=10, color=BLACK)
    ax.text(6.15, 3.22, "t_sleep", ha="center", fontsize=10, color=BLACK)
    ax.annotate("Corriente (mA)", xy=(0.35, 2.4), rotation=90, ha="center", va="center", fontsize=9)
    ax.annotate("Tiempo", xy=(9.5, 1.25), ha="left", va="center", fontsize=9)
    ax.text(5.0, 0.58, r"$I_{prom} = (I_{act}\,t_{act} + I_{sleep}\,t_{sleep})/(t_{act}+t_{sleep})$",
            ha="center", fontsize=14, color=BLUE)
    return _save(fig, out, 12, "ciclo_activo_sleep")


def _soc(out, profile_path: Path):
    profile = load_soc_profile(profile_path)
    soc = profile.soc
    ocv = profile.ocv
    cutoff = 3.2
    fig, ax = plt.subplots(figsize=(10, 5))
    fig.patch.set_facecolor(BG)
    ax.set_facecolor("#ffffff")
    ax.plot(soc, ocv, color=BLUE, linewidth=2.6, label="OCV del perfil LiIon")
    ax.axhline(cutoff, color=RED, linewidth=1.8, linestyle="--", label="Corte DUT: 3,2 V")
    ax.fill_between(soc, 0, cutoff, color=RED, alpha=0.12, label="Por debajo del corte")
    ax.set_xlim(0, 100)
    ax.set_ylim(min(ocv) - 0.1, max(ocv) + 0.1)
    ax.set_xlabel("SOC (%)")
    ax.set_ylabel("Voltaje en circuito abierto (V)")
    ax.set_title("Perfil SOC/OCV y voltaje de corte", loc="left", fontsize=16, fontweight="bold")
    ax.grid(True, color="#c6ccd3", alpha=0.65)
    ax.legend(loc="lower right", frameon=True)
    ax.annotate("Capacidad disponible", xy=(70, 3.75), color=GREEN, fontsize=10)
    ax.annotate("Capacidad no utilizable\nsegún el corte configurado", xy=(8, 2.7), color=RED,
                fontsize=10)
    fig.tight_layout()
    return _save(fig, out, 18, "curva_ocv_soc_corte")


def _sweep(out, profile_path: Path):
    profile = load_soc_profile(profile_path)
    fig, ax = plt.subplots(figsize=(10, 5))
    fig.patch.set_facecolor(BG)
    ax.set_facecolor("#ffffff")
    ax.plot(profile.soc, profile.ocv, color=BLUE, linewidth=2.5, label="OCV")
    chosen = [100, 80, 60, 40, 20, 5]
    values = [min(profile.soc, key=lambda s: abs(s - x)) for x in chosen]
    voltages = [profile.ocv[profile.soc.index(s)] for s in values]
    ax.scatter(values, voltages, color=RED, s=52, zorder=5, label="Puntos de medida")
    for idx, (s, v) in enumerate(zip(values[:-1], voltages[:-1])):
        sn, vn = values[idx + 1], voltages[idx + 1]
        ax.annotate("", xy=(sn, vn), xytext=(s, v),
                    arrowprops={"arrowstyle": "->", "color": GREEN, "lw": 1.5})
        ax.text((s + sn) / 2, (v + vn) / 2 + 0.05, f"ΔQ{idx+1}", color=GREEN, fontsize=9)
    ax.set_xlim(0, 100)
    ax.set_xlabel("SOC (%)")
    ax.set_ylabel("Voltaje estimado (V)")
    ax.set_title("El barrido mide varios puntos y suma la vida de cada tramo", loc="left",
                 fontsize=15, fontweight="bold")
    ax.grid(True, color="#c6ccd3", alpha=0.65)
    ax.legend(loc="lower right")
    ax.text(49, min(voltages) + 0.08, r"$t_i = \Delta Q_i / I_{promedio,i}$", fontsize=11,
            color=BLACK, bbox={"facecolor": BG, "edgecolor": "none", "alpha": 0.85})
    fig.tight_layout()
    return _save(fig, out, 19, "integracion_barrido_soc")


def _resistor(out):
    fig, ax = _base("Comprobación con una carga resistiva", figsize=(9, 4.5))
    _box(ax, (1.0, 1.55), (2.2, 1.7), "PPK2\nSource meter", face="#ffffff", edge=GRAY,
         fontsize=13, weight="bold")
    ax.plot([3.2, 4.2], [2.75, 2.75], color=RED, linewidth=3)
    ax.text(3.72, 2.98, "VOUT", color=RED, fontsize=10, ha="center")
    zig_x = [4.2, 4.38, 4.56, 4.74, 4.92, 5.1, 5.28, 5.46, 5.64, 5.82, 6.0]
    zig_y = [2.75, 2.95, 2.55, 2.95, 2.55, 2.95, 2.55, 2.95, 2.55, 2.95, 2.75]
    ax.plot(zig_x, zig_y, color=BLACK, linewidth=2.0)
    ax.text(5.1, 3.25, "R de precisión", fontsize=11, ha="center")
    ax.plot([6.0, 7.0], [2.75, 2.75], color=RED, linewidth=3)
    ax.plot([7.0, 7.0], [2.75, 1.65], color=BLACK, linewidth=2.5)
    ax.plot([7.0, 3.2], [1.65, 1.65], color=BLACK, linewidth=2.5)
    ax.add_patch(FancyArrowPatch((4.0, 1.65), (4.8, 1.65), arrowstyle="-|>",
                                 mutation_scale=14, color=GREEN, linewidth=2))
    ax.text(4.4, 1.35, "I", color=GREEN, fontsize=11, ha="center")
    ax.text(5.1, 0.65, "I = V/R · conecta la resistencia entre VOUT y GND", ha="center",
            fontsize=11, color=BLACK)
    return _save(fig, out, 29, "validacion_resistencia")


def _sweep_steps(out):
    fig, ax = plt.subplots(figsize=(10, 4.5))
    fig.patch.set_facecolor(BG); ax.set_facecolor("#ffffff")
    times = [0, 1.4, 1.4, 2.8, 2.8, 4.2, 4.2, 5.6]
    volts = [4.2, 4.2, 4.0, 4.0, 3.8, 3.8, 3.6, 3.6]
    ax.step(times, volts, where="post", color=BLUE, linewidth=2.6)
    for idx, (x, v) in enumerate(((.7, 4.2), (2.1, 4.0), (3.5, 3.8), (4.9, 3.6)), 1):
        ax.scatter([x], [v], color=RED, s=55, zorder=3)
        ax.text(x, v + .07, f"Punto {idx}", ha="center", fontsize=9)
    ax.set_ylim(3.45, 4.45); ax.set_xlim(0, 5.7)
    ax.set_xlabel("Tiempo de prueba (ilustrativo)"); ax.set_ylabel("VOUT (V)")
    ax.set_title("Barrido escalonado: medir y estabilizar en cada punto", loc="left", fontsize=15, fontweight="bold")
    ax.grid(True, color="#c6ccd3", alpha=.65)
    ax.text(.03, .06, "Esquema explicativo; duración y número de puntos dependen de la configuración.",
            transform=ax.transAxes, fontsize=9, color=GRAY)
    fig.tight_layout()
    return _save(fig, out, 20, "barrido_escalonado_puntos")


def _sweep_result(out):
    fig, ax = plt.subplots(figsize=(10, 4.5))
    fig.patch.set_facecolor(BG); ax.set_facecolor("#ffffff")
    volts, current = [4.2, 4.0, 3.8, 3.6], [18, 20, 24, 32]
    ax.plot(volts, current, marker="o", color=BLUE, linewidth=2.4, markersize=7)
    for v, i in zip(volts, current):
        ax.annotate(f"{i} mA", (v, i), xytext=(0, 9), textcoords="offset points", ha="center", fontsize=9)
    ax.invert_xaxis(); ax.set_xlabel("Voltaje de alimentación (V)"); ax.set_ylabel("Corriente media (mA)")
    ax.set_title("Resultado ilustrativo: corriente en función del voltaje", loc="left", fontsize=15, fontweight="bold")
    ax.grid(True, color="#c6ccd3", alpha=.65)
    ax.text(.03, .06, "Datos ficticios para explicar la lectura; no son una especificación del DUT.",
            transform=ax.transAxes, fontsize=9, color=GRAY)
    fig.tight_layout()
    return _save(fig, out, 21, "barrido_resultado_corriente")


def _ramp(out):
    fig, ax = plt.subplots(figsize=(10, 4.5))
    fig.patch.set_facecolor(BG); ax.set_facecolor("#ffffff")
    t, volts, current = [0, 1, 2, 3, 4, 5, 6], [4.2, 4.1, 4.0, 3.9, 3.8, 3.7, 3.6], [20, 21, 22, 35, 23, 24, 25]
    ax.plot(t, volts, color=BLUE, linewidth=2.3, marker="o")
    ax2 = ax.twinx(); ax2.plot(t, current, color=RED, linewidth=2.0, marker="s")
    ax.axvline(3, color=GRAY, linestyle="--", alpha=.7)
    ax.annotate("cambio o reinicio posible", (3, 3.9), xytext=(3.6, 4.12),
                arrowprops={"arrowstyle": "->", "color": RED}, fontsize=9)
    ax.set_xlabel("Avance de rampa (ilustrativo)"); ax.set_ylabel("VOUT (V)", color=BLUE)
    ax2.set_ylabel("Corriente (mA)", color=RED)
    ax.set_title("Rampa comprimida: observar eventos al variar la tensión", loc="left", fontsize=14, fontweight="bold")
    ax.grid(True, color="#c6ccd3", alpha=.65); fig.tight_layout()
    return _save(fig, out, 22, "barrido_rampa_eventos")


def _brownout(out):
    fig, ax = _base("Aviso previo a una prueba de brownout", figsize=(9, 4.5))
    _box(ax, (1.0, 2.5), (3.2, 1.0), "Antes de continuar\nEl DUT puede reiniciarse o quedar inestable",
         face="#fff4d6", edge="#b7791f", fontsize=11, weight="bold")
    _box(ax, (1.0, .85), (1.35, .7), "Cancelar", face="#ffffff", edge=GRAY)
    _box(ax, (2.85, .85), (1.35, .7), "Continuar", face="#fde8e7", edge=RED)
    ax.text(6.8, 3.0, "Revisa el voltaje y el estado permitido\npor el dispositivo antes de ejecutar.",
            ha="center", va="center", fontsize=12, color=BLACK)
    ax.text(6.8, 1.3, "Dibujo explicativo del aviso; consulta el mensaje de tu versión.",
            ha="center", va="center", fontsize=9, color=GRAY, wrap=True)
    return _save(fig, out, 23, "aviso_brownout", svg=False)


def generate_manual_diagrams(out_dir: str | Path, profile_path: str | Path) -> dict:
    out = Path(out_dir)
    profile_path = Path(profile_path)
    entries = {
        2: _connection(out),
        3: _placeholder(out),
        4: _tree(out),
        6: _isolation(out),
        12: _timeline(out),
        18: _soc(out, profile_path),
        19: _sweep(out, profile_path),
        20: _sweep_steps(out),
        21: _sweep_result(out),
        22: _ramp(out),
        23: _brownout(out),
        29: _resistor(out),
    }
    return entries
