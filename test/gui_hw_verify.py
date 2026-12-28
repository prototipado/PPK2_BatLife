"""Verificación visual de la GUI con PPK2 real y carga resistiva.

La app se abre con ``PPK2Hardware`` (NO modo mock).  El guion es cooperativo,
como el de ``ui.demo``, pero incluye dos puntos de espera para que el usuario
cambie físicamente la resistencia:

    100 ohm  -> captura activa
    10 kohm  -> captura sleep
    100 ohm  -> barridos (opcional, se senala con otro archivo)

Uso (proceso worker, en segundo plano):

    python test/gui_hw_verify.py --out test/gui_verificacion --worker

El guion crea archivos ``senales/<nombre>.wait`` y espera a que aparezca el
archivo ``senales/<nombre>.go``.  Mientras tanto, el agente pregunta al usuario
y crea ese archivo ``.go`` cuando la resistencia ya esta cambiada.

Guarda en ``<out>/``:
   Capturas PNG de la ventana, PNG de cada figura matplotlib,
   ``gui_manifest.jsonl`` e ``index.html``.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Callable, Optional

import tkinter as tk

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ui.demo import DemoRunner, build_index, enable_dpi_awareness  # noqa: E402
from core.ppk2_driver import PPK2Hardware  # noqa: E402


class HardwareGuiRunner(DemoRunner):
    """DemoRunner con dispositivo real y esperas para swap de resistencia."""

    def __init__(self, out_dir: Path, port: str = "COM9", size=(1920, 1080),
                 exit_when_done: bool = True):
        super().__init__(out_dir=out_dir, theme="hardware", size=size,
                         seed=0, exit_when_done=exit_when_done)
        self.port = port
        self.group_dir = self.out_dir
        self.signals = self.out_dir / "senales"
        self.signals.mkdir(parents=True, exist_ok=True)
        self.waiting_for: Optional[str] = None
        self._signal_t0 = 0.0

    def _finish_script(self) -> None:
        super()._finish_script()
        # El index del demo asume la estructura out/<tema>/<tamano>/ y rotula
        # "modo simulacion"; aqui reescribimos el indice con datos reales.
        import subprocess
        builder = Path(__file__).resolve().parent / "gui_verificacion" / "build_index_hw.py"
        if builder.exists():
            try:
                subprocess.run([sys.executable, str(builder), str(self.out_dir)],
                               check=False, timeout=30)
            except Exception as e:
                self._log_failure("index.html", f"{type(e).__name__}: {e}")

    # ---- dispositivo real ----
    def start(self) -> None:
        from ui.app import BattLabApp

        self.group_dir.mkdir(parents=True, exist_ok=True)
        ppk2 = PPK2Hardware()
        app = BattLabApp(mock=False, theme="dark", window_size=self.req_size,
                         ppk2=ppk2)
        self.app = app
        try:
            app.title(f"BattLab PPK2 - Verificacion hardware ({self.port})")
        except Exception:
            pass

        sw, sh = app.winfo_screenwidth(), app.winfo_screenheight()
        aw = min(self.req_size[0], sw - 20)
        ah = min(self.req_size[1], sh - 80)
        ax = max(0, (sw - aw) // 2)
        ay = max(0, (sh - ah) // 2)
        app.geometry(f"{aw}x{ah}+{ax}+{ay}")
        app.update_idletasks()
        app.update()
        self.actual_size = (aw, ah)

        self._install_hooks()
        try:
            app.protocol("WM_DELETE_WINDOW", self._on_user_close)
        except Exception:
            pass

        self._gen = self._script(app)
        app.after(600, self._step)
        app.mainloop()

    # ---- driver con espera por archivo ----
    def _step(self) -> None:
        if self._done or self.app is None:
            return
        try:
            item = next(self._gen)
        except StopIteration:
            self._finish_script()
            return
        except Exception as e:
            self._log_failure("guion", f"{type(e).__name__}: {e}")
            self._finish_script()
            return

        kind = item[0]
        if kind == "delay":
            self.app.after(int(item[1]), self._step)
        elif kind == "until":
            pred = item[1]
            timeout = float(item[2]) if len(item) > 2 else 60.0
            self._wait_until(pred, timeout, time.time())
        elif kind == "wait_file":
            self.waiting_for = str(item[1])
            self._signal_t0 = time.time()
            marker = self.signals / f"{self.waiting_for}.wait"
            marker.write_text("esperando cambio de resistencia\n", encoding="utf-8")
            self._poll_signal(self.waiting_for, float(item[2]) if len(item) > 2 else 300.0)
        else:
            self._log_failure("guion", f"paso desconocido: {kind}")
            self._finish_script()

    def _poll_signal(self, name: str, timeout: float) -> None:
        go = self.signals / f"{name}.go"
        if go.exists():
            self.waiting_for = None
            self._step()
            return
        if time.time() - self._signal_t0 > timeout:
            self._log_failure("wait_file", f"timeout esperando {name}.go")
            self._finish_script()
            return
        self.app.after(200, lambda: self._poll_signal(name, timeout))

    def _wait_connected(self) -> bool:
        return bool(self.app and self.app.ppk2.is_connected())

    def _wait_idle(self, attr: str) -> Callable[[], bool]:
        return lambda: (not bool(getattr(self.app, "_busy", False))
                        and getattr(self.app, attr, None) is not None)

    def _wait_sweep_idle(self) -> Callable[[], bool]:
        return lambda: (not bool(getattr(self.app, "sweep_busy", False))
                        and getattr(self.app, "sweep_result", None) is not None)

    def _power(self, on: bool) -> None:
        try:
            self.app.ppk2.toggle_dut_power(on)
            self.app._dut_output_on = on
        except Exception as e:
            self._log_failure("power", f"{type(e).__name__}: {e}")

    def _configure_battery(self, vout: str) -> None:
        app = self.app
        values = app.chem_combo.cget("values")
        for v in values:
            if str(v).lower() == "liion.csv":
                app.chem_var.set(v)
                break
        app.capacity_var.set("2600")
        app.cells_var.set("1")
        app.cutoff_var.set("3.2")
        app.vout_var.set(vout)
        app.active_dur_var.set("4")
        app.sleep_dur_var.set("10")
        app._update_soc_chart()

    def _run_sweep_mode(self, name: str, mode: str, snap: str, **kwargs):
        app = self.app
        app.scroll_left_to(1.0)
        app.sweep_mode_var.set(mode)
        app.sweep_points_var.set(str(kwargs.get("points", 4)))
        app.sweep_dist_var.set("Uniforme")
        app.sweep_active_var.set(str(kwargs.get("active", 0.3)))
        app.sweep_sleep_var.set(str(kwargs.get("sleep", 0.3)))
        app.sweep_settle_var.set("0")
        app.sweep_settle_auto_var.set(False)
        app.sweep_real_sleep_var.set("10")
        app.sweep_drop_var.set(kwargs.get("drop", "Ninguna"))
        if mode == "Rampa comprimida":
            app.ramp_start_var.set("4.0")
            app.ramp_end_var.set("3.4")
            app.ramp_speed_var.set("60")
            app.ramp_max_step_var.set("25")
            app.ramp_active_period_var.set("1.0")
        app._on_sweep_mode_change()
        yield ("delay", 200)
        try:
            app._start_sweep()
        except Exception as e:
            self._log_failure(snap, f"{type(e).__name__}: {e}")
        yield ("until", lambda: bool(app.sweep_busy) and app.sweep_progress.get() >= 0.25, 40.0)
        yield from self._snap(app, f"{snap}_en_curso")
        yield ("until", self._wait_sweep_idle(), 120.0)
        yield ("delay", 300)
        try:
            app._show_sweep_result()
            yield ("delay", 600)
            yield from self._snap(app, snap)
            app._close_sweep_result_window()
        except Exception as e:
            self._log_failure(snap, f"{type(e).__name__}: {e}")
        yield ("delay", 250)

    # ---- guion ----
    def _script(self, app):
        # 01 - ventana inicial
        yield from self._snap(app, "01_inicio")

        # 02 - conexion real
        app._refresh_ports()
        app.port_var.set(self.port)
        app._toggle_connect()
        yield ("until", self._wait_connected, 30.0)
        yield ("delay", 400)
        yield from self._snap(app, "02_conectado_100ohm")

        # 03 - configuracion, 3.7 V para coincidir con el ensayo validado
        self._configure_battery("3.7")
        app._apply_source_voltage()
        self._power(True)
        yield ("delay", 500)
        yield from self._snap(app, "03_configurado_100ohm")

        # 04 - captura activa con 100 ohm (~37 mA)
        app._capture_active()
        yield ("until", lambda: bool(app._busy) and app.active_progress.get() >= 0.40, 40.0)
        yield from self._snap(app, "04_activo_en_curso_100ohm")
        yield ("until", self._wait_idle("active_result"), 90.0)
        yield ("delay", 350)
        yield from self._snap(app, "05_activo_completo_100ohm")

        # 05 - swap a 10 kohm para la corriente de sleep
        self._power(False)
        yield ("delay", 300)
        yield ("wait_file", "swap_a_10k", 600.0)
        self._power(True)
        yield ("delay", 600)
        yield from self._snap(app, "06_sleep_10kohm_config")

        # 06 - captura sleep con 10 kohm (~0.37 mA)
        app.scroll_left_to(1.0)
        app._capture_sleep()
        yield ("until", lambda: bool(app._busy) and app.sleep_progress.get() >= 0.40, 40.0)
        yield from self._snap(app, "07_sleep_en_curso_10kohm")
        yield ("until", self._wait_idle("sleep_result"), 90.0)
        yield ("delay", 350)
        yield from self._snap(app, "08_sleep_completo_10kohm")

        # 07 - grafico SOC / vida combinando activo y sleep
        app._update_soc_chart()
        yield ("delay", 400)
        yield from self._snap(app, "09_soc_vida_mixto")

        # 08 - barridos con la carga de 10 kohm conectada
        yield from self._run_sweep_mode(
            "stepped", "Escalonado", "10_barrido_escalonado_10kohm",
            points=4, active=0.3, sleep=0.3)
        yield from self._run_sweep_mode(
            "fast", "Rápido", "11_barrido_rapido_10kohm",
            points=4, active=0.2, sleep=0.2)
        yield from self._run_sweep_mode(
            "ramp", "Rampa comprimida", "12_barrido_rampa_10kohm",
            points=4, active=0.2, sleep=0.2)

        # 09 - aviso de brownout (no se ejecuta)
        try:
            app._start_brownout()
            yield ("delay", 600)
            yield from self._snap(app, "13_aviso_brownout")
            dialog = getattr(app, "_sweep_brownout_dialog", None)
            if dialog is not None:
                dialog.cancel()
        except Exception as e:
            self._log_failure("13_aviso_brownout", f"{type(e).__name__}: {e}")
        yield ("delay", 200)

        # 10 - volver a 100 ohm y repetir un barrido para comparar escalas
        self._power(False)
        yield ("delay", 300)
        yield ("wait_file", "swap_a_100k", 600.0)
        self._power(True)
        yield ("delay", 600)
        yield from self._snap(app, "14_barrido_pre_100ohm")
        yield from self._run_sweep_mode(
            "stepped_100", "Escalonado", "15_barrido_escalonado_100ohm",
            points=4, active=0.3, sleep=0.3)

        # 11 - estado final
        self._power(False)
        yield ("delay", 200)
        yield from self._snap(app, "16_estado_final")


def worker(args) -> None:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name in ("swap_a_10k", "swap_a_100k"):
        for suffix in (".wait", ".go"):
            p = out / "senales" / f"{name}{suffix}"
            if p.exists():
                p.unlink()
    runner = HardwareGuiRunner(out, port=args.port,
                               size=tuple(int(v) for v in args.size.split("x")),
                               exit_when_done=args.exit)
    runner.start()
    print(f"[gui-hw] capturas={len(runner.captures)} fallos={len(runner.failures)}",
          flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="test/gui_verificacion")
    ap.add_argument("--port", default="COM9")
    ap.add_argument("--size", default="1920x1080")
    ap.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--exit", action="store_true", default=True)
    args = ap.parse_args()
    enable_dpi_awareness()
    import os
    os.environ.setdefault("MPLBACKEND", "TkAgg")
    worker(args)


if __name__ == "__main__":
    main()
