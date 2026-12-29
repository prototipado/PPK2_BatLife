"""Build deterministic, simulation-only image assets for the user manual."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from core.paths import soc_profiles_dir
from ui.demo import run_demo
from docs.manual_assets import generate_manual_diagrams


CAPTIONS = {
    1: "Pantalla principal con las áreas de trabajo", 5: "Barra superior: conexión, modo y ayuda",
    7: "Paso 1: batería y salida", 8: "Captura activa en curso", 9: "Captura activa completa",
    10: "Captura sleep en curso", 11: "Captura sleep completa", 13: "Resultados y estimación de vida",
    14: "Selección de un intervalo de corriente", 15: "Escenario Optimizado y comparación de vida",
    16: "Comparación de perfiles guardados", 17: "Selector de perfil SOC/OCV",
    24: "Ventana Acerca de y atribución", 25: "Ajustes de captura y parámetros de batería",
    26: "Tabla Capturado y Optimizado", 27: "Gráficos de corriente y perfil SOC/OCV",
    28: "Acciones de perfiles y exportación CSV", 30: "Comparación de los temas oscuro y claro",
}

SOURCE = {
    1: "01_inicio_sin_conexion", 5: "02_conectado_mock", 7: "03_bateria_configurada",
    8: "04_capturando_activo", 9: "05_activo_completo", 10: "06_capturando_sleep",
    11: "07_sleep_completo", 13: "08_resultados", 14: "09_seleccion_de_rango",
    15: "10_what_if", 16: "11_comparar_perfiles", 17: "14_selector_quimica",
    24: "13_acerca_de", 25: "03_bateria_configurada",
    26: "08_resultados", 27: "08_resultados", 28: "08_resultados",
}

CALIBRATION_CAPTIONS = {
    31: "Ventana de calibración de ganancias del PPK2",
    32: "Configuración de ganancias leída del dispositivo simulado",
    33: "Propuesta de ganancia con una referencia resistiva simulada",
}


def _annotate(path: Path, out: Path) -> None:
    image = Image.open(path).convert("RGBA")
    draw = ImageDraw.Draw(image, "RGBA")
    # Overview callouts correspond to the legend in the manual. Their positions
    # are proportional to the captured window so they survive DPI variations.
    marks = [("A", .04, .04), ("B", .39, .04), ("C", .08, .22), ("D", .08, .43),
             ("E", .08, .56), ("F", .08, .70), ("G", .47, .25), ("H", .77, .72),
             ("I", .77, .35), ("J", .93, .49), ("K", .93, .57), ("L", .82, .90)]
    try:
        font = ImageFont.truetype("arial.ttf", max(13, image.width // 80))
    except OSError:
        font = ImageFont.load_default()
    radius = max(12, image.width // 55)
    for label, fx, fy in marks:
        x, y = int(image.width * fx), int(image.height * fy)
        draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=(23, 118, 168, 235),
                     outline=(255, 255, 255, 255), width=2)
        draw.text((x, y), label, anchor="mm", fill="white", font=font)
    image.convert("RGB").save(out, quality=94)


def run_manual(out_dir: str | Path | None = None, seed: int = 1234) -> Path:
    root = Path(__file__).resolve().parents[1]
    out = Path(out_dir).resolve() if out_dir else root / "docs" / "img"
    out.mkdir(parents=True, exist_ok=True)
    work = out.parent / ".manual_demo"
    # The existing scripted demo exercises the real UI using FakePPK2 and never
    # opens the serial port or energizes a physical device.
    can_grab = False
    try:
        from PIL import ImageGrab
        probe = ImageGrab.grab(bbox=(0, 0, 2, 2))
        can_grab = probe.size == (2, 2)
    except Exception:
        pass
    if can_grab:
        run_demo(out_dir=str(work), theme="both", size="1366x768", seed=seed,
                 exit_when_done=True)
    else:
        print("[manual] captura de escritorio no disponible; reutilizo las últimas capturas del demo.",
              flush=True)
    rows = []
    manifest = work / "demo_manifest.jsonl"
    by_key = {}
    if manifest.exists():
        for line in manifest.read_text(encoding="utf-8").splitlines():
            item = json.loads(line)
            candidate = work / item["file"]
            if candidate.exists() and candidate.stat().st_size > 1024:
                by_key[(item.get("theme"), item.get("name"))] = candidate
    required = set(SOURCE.values()) | {"08_resultados"}
    if not all((theme, name) in by_key for theme in ("dark", "light") for name in required):
        old_runs = sorted((root / "demo_screenshots").glob("*"), key=lambda p: p.stat().st_mtime,
                          reverse=True)
        old_run = next((p for p in old_runs if p.is_dir() and all(
            (p / theme / "1366x768" / f"{name}.png").exists()
            for theme in ("dark", "light") for name in required)), None)
        if old_run:
            for theme in ("dark", "light"):
                for name in required:
                    by_key[(theme, name)] = old_run / theme / "1366x768" / f"{name}.png"
        else:
            raise RuntimeError("No hay capturas completas de demo. Ejecuta --demo en un escritorio interactivo y vuelve a usar --manual.")
    diagram_entries = generate_manual_diagrams(out, soc_profiles_dir() / "LiIon.csv")
    if can_grab:
        subprocess.run([sys.executable, str(root / "docs" / "capture_calibration.py"),
                        "--out", str(out)], check=True)
    else:
        for n in CALIBRATION_CAPTIONS:
            for suffix in ("", "_anotada"):
                source = root / "docs" / "img" / f"fig_{n}{suffix}.png"
                dest = out / source.name
                if source.resolve() != dest.resolve():
                    shutil.copyfile(source, dest)
    for number, source_name in SOURCE.items():
        source = by_key.get(("dark", source_name))
        if source is None or not source.exists():
            raise RuntimeError(f"Falta captura de demostración: {source_name}")
        clean = out / f"fig_{number:02d}.png"
        shutil.copyfile(source, clean)
        annotated = out / f"fig_{number:02d}_anotada.png"
        if number == 1:
            _annotate(clean, annotated)
        else:
            shutil.copyfile(clean, annotated)
    # Figure 30: place actual dark and light captures side by side.
    dark = by_key.get(("dark", "08_resultados"))
    light = by_key.get(("light", "08_resultados"))
    if not dark or not light:
        raise RuntimeError("No se generaron capturas de ambos temas")
    images = [Image.open(p).convert("RGB") for p in (dark, light)]
    height = min(900, max(im.height for im in images))
    resized = []
    for im in images:
        width = int(im.width * height / im.height)
        resized.append(im.resize((width, height), Image.Resampling.LANCZOS))
    comp = Image.new("RGB", (sum(i.width for i in resized), height + 48), "#e8edf2")
    d = ImageDraw.Draw(comp)
    d.text((resized[0].width // 2, 24), "Oscuro", anchor="mm", fill="#202124")
    d.text((resized[0].width + resized[1].width // 2, 24), "Claro", anchor="mm", fill="#202124")
    comp.paste(resized[0], (0, 48)); comp.paste(resized[1], (resized[0].width, 48))
    comp.save(out / "fig_30.png")
    shutil.copyfile(out / "fig_30.png", out / "fig_30_anotada.png")

    for n, caption in CAPTIONS.items():
        rows.append({"number": n, "caption": caption, "section": "Interfaz y operaciones",
                     "clean": f"img/fig_{n:02d}.png", "annotated": f"img/fig_{n:02d}_anotada.png"})
    for n, caption in CALIBRATION_CAPTIONS.items():
        rows.append({"number": n, "caption": caption, "section": "Interfaz y operaciones",
                     "clean": f"img/fig_{n}.png", "annotated": f"img/fig_{n}_anotada.png"})
    for n, entry in diagram_entries.items():
        rows.append({"number": n, "caption": {
            2: "Conexión entre PC, PPK2 y dispositivo bajo prueba", 3: "PPK2: completar con fotografía del equipo real",
            4: "Archivos de la carpeta de instalación", 6: "Aislamiento de conexiones de depuración",
            12: "Ciclo de medición activa y sleep", 18: "Perfil SOC/OCV y voltaje de corte",
            19: "Integración de la vida estimada durante el barrido",
            20: "Barrido escalonado: puntos de voltaje y medición",
            21: "Ejemplo ilustrativo de corriente por voltaje",
            22: "Rampa de voltaje y respuesta de corriente ilustrativas",
            23: "Aviso conceptual antes de una prueba de brownout",
            29: "Comprobación funcional con una resistencia",
        }[n], "section": "Diagramas", **entry})
    rows.sort(key=lambda item: item["number"])
    (out.parent / "figures.yaml").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[manual] figuras generadas: {len(rows)} en {out}", flush=True)
    return out
