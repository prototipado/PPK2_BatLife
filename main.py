from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# Ensure package dir is on sys.path when running as script
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="BattLab PPK2 - estimador de vida de batería (PPK2)"
    )
    parser.add_argument("--mock", action="store_true", help="Usar dispositivo PPK2 simulado (sin hardware)")
    parser.add_argument("--smoke-test", action="store_true", help="Arranca la UI y la cierra automáticamente (para verificación)")
    parser.add_argument("--version", action="store_true", help="Mostrar versión y salir")

    # Modo demo: guion automático + capturas PNG + index.html
    parser.add_argument("--demo", action="store_true",
                        help="Modo demo: recorre la UI con FakePPK2 y guarda capturas PNG + index.html")
    parser.add_argument("--manual", action="store_true",
                        help="Genera capturas y figuras para el manual de usuario")
    parser.add_argument("--out", metavar="CARPETA", default=None,
                        help="Carpeta de salida de --demo o --manual (por defecto: salida del demo o docs/img)")
    parser.add_argument("--theme", choices=["dark", "light", "both"], default="both",
                        help="Tema(s) para el modo demo (por defecto: both)")
    parser.add_argument("--size", choices=["1366x768", "1920x1080", "both"], default="both",
                        help="Tamaño(s) de ventana para el modo demo (por defecto: both)")
    parser.add_argument("--seed", type=int, default=1234,
                        help="Semilla del generador de datos simulados (por defecto: 1234)")
    parser.add_argument("--exit", action="store_true",
                        help="En modo demo, cerrar la ventana al terminar (en vez de dejarla abierta)")
    parser.add_argument("--demo-worker", action="store_true", help=argparse.SUPPRESS)
    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()

    # Use TkAgg for matplotlib embedding
    os.environ.setdefault("MPLBACKEND", "TkAgg")

    # DPI awareness must be set before Tk creates the window, otherwise the
    # winfo_rootx/width rectangle won't match physical screen pixels on
    # high-DPI displays and screenshots get cropped.
    if args.demo or args.demo_worker or args.manual:
        from ui.demo import enable_dpi_awareness
        enable_dpi_awareness()

    if args.version:
        from core.version import __version__
        print(__version__)
        return

    if args.demo_worker:
        from ui.demo import run_demo_worker
        run_demo_worker(
            out_dir=args.out or "demo_screenshots",
            theme=args.theme if args.theme != "both" else "dark",
            size=args.size if args.size != "both" else "1366x768",
            seed=args.seed,
            exit_when_done=args.exit,
        )
        return

    if args.manual:
        from ui.manual import run_manual
        run_manual(out_dir=args.out, seed=args.seed)
        return

    if args.demo:
        from ui.demo import run_demo
        run_demo(
            out_dir=args.out,
            theme="both" if args.theme == "both" else args.theme,
            size="both" if args.size == "both" else args.size,
            seed=args.seed,
            exit_when_done=args.exit,
        )
        return

    from ui.app import BattLabApp

    app = BattLabApp(mock=args.mock or args.smoke_test)

    if args.smoke_test:
        # Schedule auto-close after UI initializes
        def _close():
            try:
                app.destroy()
            except Exception:
                pass
        app.after(1500, _close)

    app.mainloop()


if __name__ == "__main__":
    main()
