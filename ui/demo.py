"""Modo demo: recorre la UI automaticamente, genera capturas PNG y un index.html.

Se ejecuta con:

    python main.py --demo [--out CARPETA] [--theme dark|light|both]
                   [--size 1366x768|1920x1080|both] [--seed N] [--exit]

Arquitectura:
  * `run_demo(...)` es el orquestador: lanza un subproceso "worker" por cada
    combinacion (tema, tamano) para que cada ventana viva en su propio proceso
    Tk limpio y se pueda cerrar sin dejar estado global.
  * `run_demo_worker(...)` crea la ventana real `BattLabApp`, ejecuta el guion
    como generador cooperativo (sin time.sleep en el hilo de la UI; los pasos
    se encadenan con `after()`) y guarda las capturas.
  * Los dialogos modales (`messagebox`) y los `filedialog` se sustituyen por
    versiones no bloqueantes para poder fotografiarlos y para que el guion
    pueda abrir perfiles de comparacion sin intervencion del usuario.

No se modifica la logica de negocio: el guion usa los mismos metodos publicos
de la app que usaria un usuario (conectar, capturar, optimizar, etc.).
"""
from __future__ import annotations

import datetime as _dt
import html
import json
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path
from typing import Callable, Iterable, Optional

import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk
import numpy as np

from core.paths import soc_profiles_dir
from core.ppk2_driver import FakePPK2, PPK2Error
from core.profiles import save_profile
from core.version import __version__


class DemoPPK2(FakePPK2):
    """FakePPK2 used by the demo, with an optional simulated USB disconnect.

    The demo arms `arm_disconnect(seconds)` right before the fault-capture step;
    the next `get_data()` after that delay raises PPK2Error inside the capture
    thread, exactly like a real unplug during acquisition.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fail_after_s: Optional[float] = None
        self._fail_t0: Optional[float] = None

    def arm_disconnect(self, after_s: float) -> None:
        self.fail_after_s = float(after_s)
        self._fail_t0 = None

    def disarm_disconnect(self) -> None:
        self.fail_after_s = None
        self._fail_t0 = None

    def start_measuring(self) -> None:
        super().start_measuring()
        if self.fail_after_s is not None:
            self._fail_t0 = time.monotonic()

    def get_data(self) -> bytes:
        if (self.fail_after_s is not None and self._fail_t0 is not None and self._measuring
                and (time.monotonic() - self._fail_t0) >= self.fail_after_s):
            self.disarm_disconnect()
            raise PPK2Error(
                "PPK2 desconectado durante la captura (simulado).\n"
                "Revisa el cable USB y vuelve a conectar el dispositivo."
            )
        return super().get_data()


class DemoDropdown:
    """Demo-only rendering of the open chemistry selector.

    CTkComboBox opens a native tk.Menu popup on Windows. That popup blocks the
    Tk event loop while open and is not captured by ImageGrab, so the demo
    draws an equivalent, non-blocking list right below the combobox using the
    same values and theme colors. The real application is untouched.
    """

    def __init__(self, app, anchor_widget, values, current: str):
        colors = app.colors
        self.win = ctk.CTkToplevel(app)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.configure(fg_color=colors["border"])
        try:
            self.win.attributes("-topmost", True)
        except Exception:
            pass
        outer = ctk.CTkFrame(self.win, fg_color=colors["panel_alt"], corner_radius=4)
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        for v in values:
            is_cur = (v == current)
            ctk.CTkButton(
                outer, text=v, anchor="w", height=24, corner_radius=2,
                fg_color=(colors["accent"] if is_cur else "transparent"),
                hover_color=colors["border"],
                text_color=("#ffffff" if is_cur else colors["text"]),
                font=ctk.CTkFont(size=12), border_width=0,
                command=self.close,
            ).pack(fill="x", padx=3, pady=1)
        self.win.update_idletasks()
        w = max(int(anchor_widget.winfo_width()), 220)
        h = int(self.win.winfo_reqheight())
        x = anchor_widget.winfo_rootx()
        y = anchor_widget.winfo_rooty() + anchor_widget.winfo_height() + 2
        try:
            app.update_idletasks()
            ax2 = app.winfo_rootx() + app.winfo_width() - 4
            ay2 = app.winfo_rooty() + app.winfo_height() - 4
            if x + w > ax2:
                x = max(app.winfo_rootx() + 4, ax2 - w)
            if y + h > ay2:
                y = max(app.winfo_rooty() + 4, ay2 - h)
        except Exception:
            pass
        self.win.geometry(f"{w}x{h}+{int(x)}+{int(y)}")
        self.win.deiconify()
        self.win.lift()
        self.win.update_idletasks()
        self.win.update()

    def close(self):
        try:
            self.win.destroy()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# DPI / captura de pantalla
# ---------------------------------------------------------------------------
def enable_dpi_awareness() -> None:
    """Make Tk window coordinates match physical pixels on high-DPI Windows."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # per-monitor v2
        except Exception:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            import ctypes
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _grab_to_file(path: Path, bbox: tuple[int, int, int, int]) -> Optional[str]:
    """Save a screen region to PNG. Returns None on success or an error string."""
    left, top, right, bottom = bbox
    if right <= left or bottom <= top:
        return f"bbox invalido: {bbox}"
    errors = []
    try:
        from PIL import ImageGrab
        img = ImageGrab.grab(bbox=bbox)
        img.save(path)
        return None
    except Exception as e:  # pragma: no cover - depends on environment
        errors.append(f"ImageGrab: {e}")
    try:
        import mss
        import mss.tools
        with mss.mss() as sct:
            shot = sct.grab({"left": left, "top": top,
                             "width": right - left, "height": bottom - top})
            mss.tools.to_png(shot.rgb, shot.size, output=str(path))
        return None
    except Exception as e:  # pragma: no cover
        errors.append(f"mss: {e}")
    return "; ".join(errors)


def _child_toplevels(widget) -> list:
    """All visible Toplevel/CTkToplevel descendants (dialogs, dropdowns...)."""
    out = []
    try:
        children = widget.winfo_children()
    except Exception:
        return out
    for ch in children:
        try:
            if isinstance(ch, tk.Toplevel) and ch.winfo_exists() and ch.winfo_viewable():
                out.append(ch)
        except Exception:
            pass
        out.extend(_child_toplevels(ch))
    return out


# ---------------------------------------------------------------------------
# Dialogo no bloqueante (sustituye a messagebox en modo demo)
# ---------------------------------------------------------------------------
class DemoDialog:
    """CTkToplevel que imita un messagebox pero sin bloquear el mainloop."""

    def __init__(self, app, kind: str, title: str, message: str):
        self.app = app
        self.closed = False
        colors = app.colors
        accent = {
            "error": colors["danger"],
            "warning": colors["warn"],
        }.get(kind, colors["accent"])
        glyph = {"error": "✖", "warning": "⚠"}.get(kind, "ℹ")

        self.win = ctk.CTkToplevel(app)
        self.win.withdraw()
        self.win.title(title)
        self.win.configure(fg_color=colors["panel"])
        self.win.resizable(False, False)
        try:
            self.win.transient(app)
        except Exception:
            pass

        width = 640
        header = ctk.CTkFrame(self.win, fg_color=colors["panel_alt"], corner_radius=0)
        header.pack(fill="x")
        ctk.CTkLabel(header, text=glyph, text_color=accent,
                     font=ctk.CTkFont(size=20, weight="bold")).pack(side="left", padx=(14, 8), pady=10)
        ctk.CTkLabel(header, text=title, text_color=colors["text"],
                     font=ctk.CTkFont(size=14, weight="bold")).pack(side="left", padx=(0, 12), pady=10)

        body = ctk.CTkFrame(self.win, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=(12, 6))
        ctk.CTkLabel(body, text=message, justify="left", anchor="w",
                     wraplength=width - 48, text_color=colors["text"],
                     font=ctk.CTkFont(size=12)).pack(fill="x", anchor="w")

        ctk.CTkButton(self.win, text="Aceptar", width=110, command=self.close).pack(
            anchor="e", padx=16, pady=(4, 14))

        self.win.update_idletasks()
        h = max(150, int(self.win.winfo_reqheight()))
        try:
            app.update_idletasks()
            ax, ay = app.winfo_rootx(), app.winfo_rooty()
            aw, ah = app.winfo_width(), app.winfo_height()
            x = ax + max(0, (aw - width) // 2)
            y = ay + max(0, (ah - h) // 2)
        except Exception:
            x = y = 100
        self.win.geometry(f"{width}x{h}+{int(x)}+{int(y)}")
        self.win.deiconify()
        self.win.lift()
        self.win.update_idletasks()
        self.win.update()

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            self.win.destroy()
        except Exception:
            pass


class _MessageProxy:
    """Drop-in replacement for tkinter.messagebox functions (non-blocking)."""

    def __init__(self, get_app: Callable[[], object]):
        self._get_app = get_app
        self.current: Optional[DemoDialog] = None

    def _open(self, kind: str, title, message="", **_kwargs):
        self.close()
        self.current = DemoDialog(self._get_app(), kind, str(title), str(message))
        return "ok"

    def showinfo(self, title, message="", **kw):
        return self._open("info", title, message, **kw)

    def showerror(self, title, message="", **kw):
        return self._open("error", title, message, **kw)

    def showwarning(self, title, message="", **kw):
        return self._open("warning", title, message, **kw)

    def close(self) -> None:
        if self.current is not None:
            try:
                self.current.close()
            except Exception:
                pass
            self.current = None


# ---------------------------------------------------------------------------
# Guion de capturas (generador cooperativo)
# ---------------------------------------------------------------------------
class DemoRunner:
    """Runs the demo script for a single (theme, size) combination."""

    def __init__(self, out_dir: Path, theme: str, size: tuple[int, int],
                 seed: int = 1234, exit_when_done: bool = False):
        self.out_dir = Path(out_dir)
        self.theme = theme
        self.req_size = (int(size[0]), int(size[1]))
        self.size_label = f"{self.req_size[0]}x{self.req_size[1]}"
        self.seed = int(seed)
        self.exit_when_done = bool(exit_when_done)

        self.app = None
        self.group_dir = self.out_dir / self.theme / self.size_label
        self.profiles_dir = self.out_dir / "_profiles"
        self.dialog = _MessageProxy(lambda: self.app)
        self._ask_open_queue: list[str] = []
        self.failures: list[str] = []
        self.captures: list[dict] = []
        self.actual_size = self.req_size
        self._done = False
        self._orig = {}
        self._dropdown: Optional[DemoDropdown] = None

    # ---- patching of modal dialogs ----
    def _install_hooks(self) -> None:
        self._orig = {
            "showinfo": messagebox.showinfo,
            "showerror": messagebox.showerror,
            "showwarning": messagebox.showwarning,
            "askopenfilename": filedialog.askopenfilename,
        }
        messagebox.showinfo = self.dialog.showinfo
        messagebox.showerror = self.dialog.showerror
        messagebox.showwarning = self.dialog.showwarning
        filedialog.askopenfilename = self._ask_openfilename

    def _restore_hooks(self) -> None:
        try:
            messagebox.showinfo = self._orig.get("showinfo", messagebox.showinfo)
            messagebox.showerror = self._orig.get("showerror", messagebox.showerror)
            messagebox.showwarning = self._orig.get("showwarning", messagebox.showwarning)
            filedialog.askopenfilename = self._orig.get("askopenfilename", filedialog.askopenfilename)
        except Exception:
            pass

    def _ask_openfilename(self, *args, **kwargs):
        if self._ask_open_queue:
            return self._ask_open_queue.pop(0)
        return ""

    # ---- logging ----
    def _log_failure(self, name: str, message: str) -> None:
        line = f"[{self.theme} {self.size_label}] {name}: {message}"
        self.failures.append(line)
        try:
            with (self.out_dir / "errors.txt").open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass
        try:
            print("[demo][ERROR] " + line, flush=True)
        except Exception:
            pass

    def _manifest(self, entry: dict) -> None:
        try:
            with (self.out_dir / "demo_manifest.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass

    # ---- driver ----
    def start(self) -> None:
        from .app import BattLabApp

        self.group_dir.mkdir(parents=True, exist_ok=True)
        self.profiles_dir.mkdir(parents=True, exist_ok=True)

        # Demo profile: active base ~6 mA with periodic 30-50 mA radio bursts,
        # a higher boot spike (~60 mA) right after power-on, and ~100 uA in
        # sleep mode with a little noise. Never goes below 0.1 mA.
        fake = DemoPPK2(
            seed=self.seed,
            burst_period_s=0.5,
            burst_width_s=0.18,
            burst_peak_ua=45000.0,
            burst_base_ua=6000.0,
            sleep_ua=100.0,
            boot_spike=True,
        )
        app = BattLabApp(mock=True, theme=self.theme,
                         window_size=self.req_size, ppk2=fake)
        self.app = app
        try:
            app.title(f"BattLab PPK2 - Demo ({self.theme}, {self.size_label})")
        except Exception:
            pass

        # Keep the window inside the physical screen (1920x1080 won't fit with
        # title bar + taskbar on a 1080p display).
        try:
            sw, sh = app.winfo_screenwidth(), app.winfo_screenheight()
            aw = min(self.req_size[0], sw - 20)
            ah = min(self.req_size[1], sh - 80)
            ax = max(0, (sw - aw) // 2)
            ay = max(0, (sh - ah) // 2)
            app.geometry(f"{aw}x{ah}+{ax}+{ay}")
            app.update_idletasks()
            app.update()
            self.actual_size = (aw, ah)
        except Exception:
            pass

        self._install_hooks()
        try:
            app.protocol("WM_DELETE_WINDOW", self._on_user_close)
        except Exception:
            pass

        self._gen = self._script(app)
        app.after(500, self._step)
        app.mainloop()

    def _on_user_close(self) -> None:
        self._restore_hooks()
        try:
            self.app.destroy()
        except Exception:
            pass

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
            try:
                self.app.after(int(item[1]), self._step)
            except Exception:
                pass
        elif kind == "until":
            pred = item[1]
            timeout = float(item[2]) if len(item) > 2 else 30.0
            self._wait_until(pred, timeout, time.time())

    def _wait_until(self, pred: Callable[[], bool], timeout: float, t0: float) -> None:
        try:
            ok = bool(pred())
        except Exception as e:
            self._log_failure("espera", f"{type(e).__name__}: {e}")
            self._finish_script()
            return
        if ok:
            self._step()
            return
        if time.time() - t0 > timeout:
            self._log_failure("espera", f"timeout de {timeout:.1f}s")
            self._finish_script()
            return
        try:
            self.app.after(50, lambda: self._wait_until(pred, timeout, t0))
        except Exception:
            pass

    def _finish_script(self) -> None:
        if self._done:
            return
        self._done = True
        try:
            self.dialog.close()
        except Exception:
            pass
        try:
            if self._dropdown is not None:
                self._dropdown.close()
                self._dropdown = None
        except Exception:
            pass
        try:
            build_index(self.out_dir)
        except Exception as e:
            self._log_failure("index.html", f"{type(e).__name__}: {e}")
        self._restore_hooks()
        try:
            print(f"[demo] {self.theme} {self.size_label}: {len(self.captures)} capturas, "
                  f"{len(self.failures)} fallos", flush=True)
        except Exception:
            pass
        if self.exit_when_done:
            try:
                self.app.destroy()
            except Exception:
                pass
        # else: leave the window open (mainloop keeps running)

    # ---- screenshots ----
    def _snap(self, app, name: str):
        """Generator helper: bring window (and dialogs) to front, wait, capture."""
        try:
            tops = [app] + _child_toplevels(app)
            for w in tops:
                try:
                    w.attributes("-topmost", True)
                except Exception:
                    pass
            app.lift()
            for w in tops[1:]:
                try:
                    w.lift()
                except Exception:
                    pass
            app.update_idletasks()
            app.update()
        except Exception:
            pass
        yield ("delay", 300)
        try:
            self._do_capture(app, name)
        except Exception as e:
            self._log_failure(name, f"{type(e).__name__}: {e}")
        try:
            for w in [app] + _child_toplevels(app):
                try:
                    w.attributes("-topmost", False)
                except Exception:
                    pass
        except Exception:
            pass
        yield ("delay", 60)

    def _do_capture(self, app, name: str) -> None:
        app.update_idletasks()
        app.update()
        x, y = app.winfo_rootx(), app.winfo_rooty()
        w, h = app.winfo_width(), app.winfo_height()
        bbox = [x, y, x + w, y + h]
        # Expand for separate toplevels (combobox dropdown)
        for t in _child_toplevels(app):
            try:
                tx, ty = t.winfo_rootx(), t.winfo_rooty()
                tw, th = t.winfo_width(), t.winfo_height()
                if tw > 1 and th > 1:
                    bbox[0] = min(bbox[0], tx)
                    bbox[1] = min(bbox[1], ty)
                    bbox[2] = max(bbox[2], tx + tw)
                    bbox[3] = max(bbox[3], ty + th)
            except Exception:
                pass

        png = self.group_dir / f"{name}.png"
        err = _grab_to_file(png, tuple(int(v) for v in bbox))  # type: ignore[arg-type]
        graphs = self._save_graphs(app, name)
        entry = {
            "theme": self.theme,
            "size": self.size_label,
            "actual_size": f"{self.actual_size[0]}x{self.actual_size[1]}",
            "name": name,
            "file": str(png.relative_to(self.out_dir)).replace("\\", "/"),
            "graphs": graphs,
            "ok": err is None,
            "error": err,
            "seed": self.seed,
            "time": _dt.datetime.now().isoformat(timespec="seconds"),
        }
        self._manifest(entry)
        if err:
            self._log_failure(name, err)
        else:
            self.captures.append(entry)

    def _save_graphs(self, app, name: str) -> list[str]:
        num = name.split("_", 1)[0]
        saved: list[str] = []
        plots = [("activo", getattr(app, "active_plot", None)),
                 ("sleep", getattr(app, "sleep_plot", None)),
                 ("soc", getattr(app, "soc_plot", None))]
        for top in _child_toplevels(app):
            plots.extend((("barrido_iv", getattr(top, "iv_plot", None)),
                          ("barrido_vida", getattr(top, "life_plot", None))))
        for gname, plot in plots:
            if plot is None:
                continue
            try:
                fn = self.group_dir / f"graf_{gname}_{num}.png"
                plot.fig.savefig(fn, dpi=150, facecolor=plot.fig.get_facecolor())
                saved.append(fn.name)
            except Exception as e:
                self._log_failure(f"graf_{gname}_{num}", f"{type(e).__name__}: {e}")
        return saved

    # ---- the script itself ----
    def _script(self, app):
        # 01 - app recien abierta, sin dispositivo
        yield from self._snap(app, "01_inicio_sin_conexion")

        # 02 - conectado al dispositivo simulado
        app._toggle_connect()
        yield ("delay", 500)
        yield from self._snap(app, "02_conectado_mock")

        # 03 - bateria configurada: Li-Ion 2600 mAh, 1 celda, corte 3.2 V, salida 4.2 V
        values = app.chem_combo.cget("values")
        for v in values:
            if str(v).lower() == "liion.csv":
                app.chem_var.set(v)
                break
        app.capacity_var.set("2600")
        app.cells_var.set("1")
        app.cutoff_var.set("3.2")
        app.vout_var.set("4.2")
        app.active_dur_var.set("4")
        app.sleep_dur_var.set("10")
        app._update_soc_chart()
        # Turn the DUT output ON at 4.2 V (boot spike will show on capture)
        try:
            app._apply_source_voltage()
            app.ppk2.toggle_dut_power(True)
        except Exception:
            pass
        yield ("delay", 400)
        yield from self._snap(app, "03_bateria_configurada")

        # 04 - captura activa en curso (~45% de progreso, grafico creciendo)
        app._capture_active()
        yield ("until", lambda: bool(app._busy) and app.active_progress.get() >= 0.45, 20.0)
        yield from self._snap(app, "04_capturando_activo")
        yield ("until", lambda: (not app._busy) and app.active_result is not None, 40.0)
        yield ("delay", 350)
        yield from self._snap(app, "05_activo_completo")

        # 06 - captura sleep en curso: el DUT entra en sleep (sin rafagas de radio).
        # A 1366x768 la seccion "Captura sleep" queda por debajo del pliegue del
        # sidebar, asi que lo desplazamos para que la captura muestre el progreso.
        try:
            app.ppk2.set_sleep_mode(True)
        except Exception:
            pass
        app.scroll_left_to(1.0)
        yield ("delay", 150)
        app._capture_sleep()
        yield ("until", lambda: bool(app._busy) and app.sleep_progress.get() >= 0.45, 20.0)
        yield from self._snap(app, "06_capturando_sleep")
        yield ("until", lambda: (not app._busy) and app.sleep_result is not None, 40.0)
        yield ("delay", 350)
        yield from self._snap(app, "07_sleep_completo")

        # 08 - panel de resultados con vida estimada
        app.scroll_left_to(0.0)
        app.scroll_right_to(0.0)
        yield ("delay", 200)
        yield from self._snap(app, "08_resultados")

        # 09 - seleccion de rango dibujada sobre el grafico activo
        try:
            self._draw_range_selection(app)
        except Exception as e:
            self._log_failure("09_seleccion_de_rango", f"{type(e).__name__}: {e}")
        yield ("delay", 300)
        yield from self._snap(app, "09_seleccion_de_rango")

        # 10 - what-if: valores optimizados y vida comparada
        try:
            self._apply_what_if(app)
        except Exception as e:
            self._log_failure("10_what_if", f"{type(e).__name__}: {e}")
        yield ("delay", 350)
        yield from self._snap(app, "10_what_if")

        # 11 - comparacion de dos perfiles (antes / despues de optimizar)
        try:
            p_before, p_after = self._write_demo_profiles(app)
            self._ask_open_queue = [str(p_before), str(p_after)]
            app._compare_profiles()
        except Exception as e:
            self._log_failure("11_comparar_perfiles", f"{type(e).__name__}: {e}")
        yield ("delay", 700)
        yield from self._snap(app, "11_comparar_perfiles")
        try:
            app._close_compare_window()
        except Exception:
            pass
        try:
            self.dialog.close()
        except Exception:
            pass
        yield ("delay", 250)

        # 12 - error: desconexion simulada durante una captura activa.
        # DemoPPK2 lanza PPK2Error dentro del hilo de captura ~1.1 s despues de
        # iniciar: la app sigue su ruta de error real (dialogo + estado "Error").
        try:
            app.ppk2.set_sleep_mode(False)
            if hasattr(app.ppk2, "arm_disconnect"):
                app.ppk2.arm_disconnect(1.1)
            app._capture_active()
        except Exception as e:
            self._log_failure("12_error_desconexion", f"{type(e).__name__}: {e}")
        yield ("until", lambda: self.dialog.current is not None, 12.0)
        # Reflect the unplug in the top bar and keep the status bar on one line.
        try:
            app.ppk2.disconnect()
        except Exception:
            pass
        app._set_connected(False)
        app._set_status("Error: PPK2 desconectado durante la captura (simulado).")
        yield ("delay", 350)
        yield from self._snap(app, "12_error_desconexion")
        try:
            self.dialog.close()
        except Exception:
            pass
        yield ("delay", 200)
        # Reconnect the mock so the remaining screenshots show a normal state.
        try:
            app._toggle_connect()
        except Exception:
            pass
        yield ("delay", 300)

        # 13 - acerca de (con atribucion a Bluebird Labs)
        try:
            app._show_about()
        except Exception as e:
            self._log_failure("13_acerca_de", f"{type(e).__name__}: {e}")
        yield ("delay", 600)
        yield from self._snap(app, "13_acerca_de")
        try:
            app._close_about_window()
        except Exception:
            pass
        try:
            self.dialog.close()
        except Exception:
            pass
        yield ("delay", 250)

        # 14 - selector de quimica desplegado (si hay mas de una quimica).
        # El popup nativo de CTkComboBox bloquea el bucle de Tk y no lo captura
        # ImageGrab, asi que el demo dibuja una lista equivalente bajo el combo.
        try:
            values = [v for v in app.chem_combo.cget("values") if v]
            if len(values) > 1:
                self._dropdown = DemoDropdown(app, app.chem_combo, values, app.chem_var.get())
                yield ("delay", 450)
                yield from self._snap(app, "14_selector_quimica")
                self._dropdown.close()
                self._dropdown = None
        except Exception as e:
            self._log_failure("14_selector_quimica", f"{type(e).__name__}: {e}")
            try:
                if getattr(self, "_dropdown", None) is not None:
                    self._dropdown.close()
            except Exception:
                pass
            self._dropdown = None
        yield ("delay", 200)

        # 15-16 - barrido de descarga escalonado: en curso y completado.
        app.scroll_left_to(1.0)
        app.sweep_mode_var.set("Escalonado")
        app.sweep_points_var.set("4")
        app.sweep_dist_var.set("Uniforme")
        app.sweep_active_var.set("0.3")
        app.sweep_sleep_var.set("0.3")
        app.sweep_settle_var.set("0")
        app.sweep_settle_auto_var.set(False)
        app.sweep_real_sleep_var.set("10")
        app.sweep_drop_var.set("Ninguna")
        app._on_sweep_mode_change()
        yield ("delay", 200)
        try:
            app._start_sweep()
        except Exception as e:
            self._log_failure("15_barrido_en_curso", f"{type(e).__name__}: {e}")
        yield ("until", lambda: bool(app.sweep_busy) and app.sweep_progress.get() >= 0.30, 25.0)
        yield from self._snap(app, "15_barrido_en_curso")
        yield ("until", lambda: (not app.sweep_busy) and app.sweep_result is not None, 60.0)
        yield ("delay", 300)
        try:
            app._show_sweep_result()
            yield ("delay", 500)
            yield from self._snap(app, "16_barrido_completo")
            app._close_sweep_result_window()
        except Exception as e:
            self._log_failure("16_barrido_completo", f"{type(e).__name__}: {e}")
        yield ("delay", 250)

        # 17 - rampa comprimida con anomalias (cambio de pico y reinicio).
        try:
            app.ppk2.set_sleep_mode(False)
            app.ppk2._brownout_mv = 3700
            app.ppk2._peak_change_mv = 3900
            app.ppk2._peak_change_ratio = 0.35
            app.sweep_mode_var.set("Rampa comprimida")
            app.ramp_start_var.set("4.2")
            app.ramp_end_var.set("3.6")
            app.ramp_speed_var.set("150")
            app.ramp_max_step_var.set("25")
            app.ramp_active_period_var.set("0.5")
            app.sweep_points_var.set("6")
            app.sweep_active_var.set("0.2")
            app.sweep_drop_var.set("Corriente pico")
            app._on_sweep_mode_change()
            app._start_sweep()
        except Exception as e:
            self._log_failure("17_barrido_rampa_anomalias", f"{type(e).__name__}: {e}")
        yield ("until", lambda: (not app.sweep_busy) and app.sweep_result is not None, 60.0)
        try:
            app._show_sweep_result()
            yield ("delay", 500)
            yield from self._snap(app, "17_barrido_rampa_anomalias")
            app._close_sweep_result_window()
        except Exception as e:
            self._log_failure("17_barrido_rampa_anomalias", f"{type(e).__name__}: {e}")
        yield ("delay", 250)

        # 18 - confirmacion de brownout (aviso exacto, no se ejecuta).
        try:
            app._start_brownout()
            yield ("delay", 500)
            yield from self._snap(app, "18_brownout")
            dialog = getattr(app, "_sweep_brownout_dialog", None)
            if dialog is not None:
                dialog.cancel()
        except Exception as e:
            self._log_failure("18_brownout", f"{type(e).__name__}: {e}")
        yield ("delay", 200)

    # ---- script helpers ----
    def _draw_range_selection(self, app) -> None:
        """Draw a selection rectangle over a clean burst region of the active plot."""
        if app.active_result is None:
            return
        x, y = app.active_result.decimated_for_plot(6000)
        if x.size == 0:
            return
        x_max = float(x[-1])
        # Choose a window around a couple of bursts (deterministic)
        x1 = min(0.6, x_max * 0.15)
        x2 = min(2.2, x_max * 0.55)
        if x2 <= x1:
            x1, x2 = 0.0, x_max
        ymin, ymax = float(np.min(y)), float(np.max(y))
        pad = max(1e-6, (ymax - ymin) * 0.03)
        ymin -= pad
        ymax += pad

        plot = app.active_plot
        sel = getattr(plot, "_selector", None)
        if sel is not None:
            try:
                # RectangleSelector.extents is (xmin, xmax, ymin, ymax) in
                # matplotlib >= 3.5. Disable blitting for this still capture so
                # the rectangle is part of the regular canvas draw.
                sel.useblit = False
                sel.extents = (x1, x2, ymin, ymax)
                sel.set_visible(True)
                # RectangleSelector artists are "animated": regular Tk canvas
                # draws skip them (they are only painted via blit). Make the
                # rectangle part of the normal draw for this still capture.
                try:
                    sel._selection_artist.set_animated(False)
                except Exception:
                    pass
                try:
                    sel.update()
                except Exception:
                    pass
            except Exception:
                sel = None
        if sel is None:
            # Fallback: draw a rectangle patch directly
            from matplotlib.patches import Rectangle
            plot.ax.add_patch(Rectangle((x1, ymin), x2 - x1, ymax - ymin,
                                        facecolor=app.colors["accent"], edgecolor=app.colors["accent"],
                                        alpha=0.2))
        # NOTE: the demo selection must NOT modify xlim/ylim: the normal view
        # (2 % margins + endpoint ticks) is kept exactly as after the capture.
        # Populate the selection (overlay buttons + in-axes info label + status)
        # using the same path as an interactive mouse selection.
        try:
            app._on_range_select("active", x1, x2)
        except Exception as e:
            self._log_failure("09_seleccion_de_rango", f"{type(e).__name__}: {e}")
        plot.canvas.draw_idle()
        plot.canvas.draw()
        try:
            plot.canvas.flush_events()
        except Exception:
            pass

    def _apply_what_if(self, app) -> None:
        cap_act_ma = app._float(app._cap_text("active_ma"), 8.0)
        cap_act_s = app._float(app._cap_text("active_s"), 4.0)
        cap_sl_ma = app._float(app._cap_text("sleep_ma"), 0.1)
        cap_sl_s = app._float(app._cap_text("sleep_s"), 10.0)
        if cap_act_ma <= 0:
            cap_act_ma = 8.0
        if cap_sl_ma <= 0:
            cap_sl_ma = 0.1
        # What-if: faster/lower-power active phase, longer sleep interval.
        # Values are written with the same number format used everywhere else.
        from core.formatting import fmt_num
        app._set_opt("active_ma", fmt_num("active_ma", cap_act_ma * 0.72))
        app._set_opt("active_s", fmt_num("active_s", cap_act_s * 0.85))
        app._set_opt("sleep_ma", fmt_num("sleep_ma", cap_sl_ma * 0.95))
        app._set_opt("sleep_s", fmt_num("sleep_s", cap_sl_s * 1.5))
        app._set_opt("cutoff_v", fmt_num("cutoff_v", app._float(app.cutoff_var.get(), 3.2)))
        app._set_opt("eff_mah", app._cap_text("eff_mah"))
        app._clear_status()
        app._recalc_optimized(mark_applied=True)
        app._set_status("Vida optimizada calculada (what-if).")

    def _write_demo_profiles(self, app) -> tuple[Path, Path]:
        data = app._gather_profile_data()
        before = json.loads(json.dumps(data))
        after = json.loads(json.dumps(data))
        # "Antes": optimizado igual a lo capturado (sin mejoras)
        captured = data.get("captured", {})
        before["optimized"] = dict(captured)
        before.setdefault("battery", {})["note"] = "Perfil antes de optimizar"
        after.setdefault("battery", {})["note"] = "Perfil despues de optimizar"
        p_before = self.profiles_dir / "perfil_antes.json"
        p_after = self.profiles_dir / "perfil_despues.json"
        save_profile(p_before, before)
        save_profile(p_after, after)
        return p_before, p_after


# ---------------------------------------------------------------------------
# index.html
# ---------------------------------------------------------------------------
def _size_sort_key(name: str):
    try:
        w, h = name.lower().split("x")
        return (int(w), int(h))
    except Exception:
        return (0, 0)


def build_index(out_dir: str | Path) -> Path:
    """Regenerate index.html scanning the output folder (grouped by theme/size)."""
    out_dir = Path(out_dir)
    theme_order = {"dark": 0, "light": 1}
    themes = [d for d in out_dir.iterdir() if d.is_dir() and not d.name.startswith("_")
              and any(c.is_dir() for c in d.iterdir())]
    themes.sort(key=lambda d: (theme_order.get(d.name, 9), d.name))

    total_shots = 0
    sections_html = []
    for td in themes:
        size_dirs = [d for d in td.iterdir() if d.is_dir()]
        size_dirs.sort(key=lambda d: _size_sort_key(d.name))
        size_blocks = []
        for sd in size_dirs:
            pngs = sorted(p for p in sd.glob("*.png") if not p.name.startswith("graf_"))
            cards = []
            for png in pngs:
                num = png.stem.split("_", 1)[0]
                rel = png.relative_to(out_dir).as_posix()
                graphs = sorted(sd.glob(f"graf_*_{num}.png"))
                graph_links = "".join(
                    f'<a class="g" href="{html.escape(g.relative_to(out_dir).as_posix())}" target="_blank">'
                    f'{html.escape(g.stem.replace("graf_", "").replace("_" + num, ""))}</a>'
                    for g in graphs
                )
                cards.append(
                    f'<figure class="card">'
                    f'<a href="{html.escape(rel)}" target="_blank">'
                    f'<img src="{html.escape(rel)}" loading="lazy" alt="{html.escape(png.stem)}"></a>'
                    f'<figcaption><span class="name">{html.escape(png.stem)}</span>'
                    f'<span class="graphs">Gráficos: {graph_links or "-"}</span></figcaption>'
                    f'</figure>'
                )
                total_shots += 1
            size_blocks.append(
                f'<h3>{html.escape(td.name)} · {html.escape(sd.name)} '
                f'<span class="count">({len(pngs)} capturas)</span></h3>'
                f'<div class="grid">{"".join(cards) or "<p>Sin capturas.</p>"}</div>'
            )
        sections_html.append(
            f'<section class="theme theme-{html.escape(td.name)}">'
            f'<h2>Tema {html.escape(td.name)}</h2>{"".join(size_blocks)}</section>'
        )

    now = _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    doc = f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BattLab PPK2 v{html.escape(__version__)} — Capturas demo</title>
<style>
  :root {{ color-scheme: light; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 28px 32px 60px; font-family: 'Segoe UI', system-ui, sans-serif;
         background: #f5f6f8; color: #1f2328; }}
  h1 {{ margin: 0 0 6px; font-size: 24px; }}
  .meta {{ color: #5a6270; font-size: 13px; margin-bottom: 24px; }}
  h2 {{ margin: 34px 0 6px; padding-bottom: 6px; border-bottom: 2px solid #d5d9e0; font-size: 20px; }}
  h3 {{ margin: 22px 0 10px; font-size: 15px; color: #3a424e; }}
  .count {{ color: #7a8290; font-weight: 400; font-size: 13px; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(420px, 1fr)); gap: 18px; }}
  .card {{ margin: 0; background: #fff; border: 1px solid #d5d9e0; border-radius: 10px;
           overflow: hidden; box-shadow: 0 1px 3px rgba(0,0,0,.06); }}
  .card img {{ display: block; width: 100%; height: auto; }}
  figcaption {{ padding: 9px 12px 11px; font-size: 13px; display: flex; flex-direction: column; gap: 4px; }}
  .name {{ font-weight: 600; font-family: Consolas, 'Cascadia Mono', monospace; }}
  .graphs {{ color: #5a6270; font-size: 12px; }}
  .graphs a.g {{ color: #0078d4; margin-right: 10px; text-decoration: none; }}
  .graphs a.g:hover {{ text-decoration: underline; }}
  .hint {{ background:#fff8e1; border:1px solid #f0d58c; padding:10px 14px; border-radius:8px;
           font-size:13px; margin-bottom:10px; }}
</style>
</head>
<body>
<h1>BattLab PPK2 v{html.escape(__version__)} — Demo de interfaz</h1>
<div class="meta">Generado: {html.escape(now)} · Modo simulación (FakePPK2) · Tema/tamaño agrupados abajo · {total_shots} capturas</div>
<div class="hint">Haz clic en una miniatura para abrir la captura a tamaño completo. Los enlaces “activo / sleep / soc”
abren las figuras de matplotlib guardadas a 150 DPI.</div>
{"".join(sections_html) if sections_html else "<p>No se encontraron capturas.</p>"}
</body>
</html>
"""
    idx = out_dir / "index.html"
    idx.write_text(doc, encoding="utf-8")
    return idx


# ---------------------------------------------------------------------------
# Orquestador (proceso principal) y worker (una ventana por combinacion)
# ---------------------------------------------------------------------------
def _parse_size(value: str) -> tuple[int, int]:
    try:
        w, h = str(value).lower().split("x")
        return int(w), int(h)
    except Exception:
        raise SystemExit(f"--size invalido: {value!r} (usa 1366x768, 1920x1080 o both)")


def run_demo(out_dir: Optional[str] = None, theme: str = "both", size: str = "both",
             seed: int = 1234, exit_when_done: bool = False) -> None:
    """Orchestrator: runs one worker process per (theme, size) combination."""
    if out_dir:
        out = Path(out_dir)
    else:
        stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        out = Path.cwd() / "demo_screenshots" / stamp
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    # The output folder may be reused. These logs describe one run, so stale
    # errors from an earlier demo must not be reported as current failures.
    for log_name in ("errors.txt", "demo_manifest.jsonl"):
        log_path = out / log_name
        try:
            if log_path.exists():
                log_path.unlink()
        except OSError as e:
            print(f"[demo][WARN] no se pudo limpiar {log_path.name}: {e}", flush=True)

    themes = ["dark", "light"] if theme == "both" else [theme]
    sizes = [(1366, 768), (1920, 1080)] if size == "both" else [_parse_size(size)]

    combos = [(t, s) for t in themes for s in sizes]
    print(f"[demo] salida: {out}", flush=True)
    print(f"[demo] combinaciones: {len(combos)}", flush=True)

    def _base_cmd() -> list[str]:
        if getattr(sys, "frozen", False):
            return [sys.executable]
        return [sys.executable, str(Path(__file__).resolve().parents[1] / "main.py")]

    for i, (t, (w, h)) in enumerate(combos):
        is_last = i == len(combos) - 1
        cmd = _base_cmd() + [
            "--demo-worker",
            "--theme", t,
            "--size", f"{w}x{h}",
            "--out", str(out),
            "--seed", str(seed),
        ]
        wait_for_it = (not is_last) or exit_when_done
        if wait_for_it:
            cmd.append("--exit")
            print(f"[demo] ejecutando {t} {w}x{h} ...", flush=True)
            rc = subprocess.run(cmd).returncode
            if rc != 0:
                print(f"[demo][ERROR] {t} {w}x{h} termino con codigo {rc}", flush=True)
        else:
            print(f"[demo] ejecutando {t} {w}x{h} (la ventana quedara abierta al terminar) ...", flush=True)
            subprocess.Popen(cmd)
            break

    # Regenerate the index and print a summary (the last open worker also
    # regenerates the index when it finishes its script).
    try:
        build_index(out)
    except Exception as e:
        print(f"[demo][ERROR] index.html: {e}", flush=True)

    print(f"[demo] capturas en: {out}", flush=True)
    idx = out / "index.html"
    if idx.exists():
        print(f"[demo] indice: {idx}", flush=True)
    err = out / "errors.txt"
    if err.exists():
        print("[demo] hubo fallos; ver errors.txt:", flush=True)
        try:
            print(err.read_text(encoding="utf-8"), flush=True)
        except Exception:
            pass


def run_demo_worker(out_dir: str, theme: str, size: str, seed: int = 1234,
                    exit_when_done: bool = False) -> None:
    """Worker entry point (one window). Called by run_demo in a subprocess."""
    enable_dpi_awareness()
    w, h = _parse_size(size)
    try:
        runner = DemoRunner(Path(out_dir), theme, (w, h), seed=seed, exit_when_done=exit_when_done)
        runner.start()
    except Exception:
        tb = traceback.format_exc()
        try:
            Path(out_dir).mkdir(parents=True, exist_ok=True)
            with (Path(out_dir) / "errors.txt").open("a", encoding="utf-8") as f:
                f.write(f"[{theme} {size}] worker fallo:\n{tb}\n")
        except Exception:
            pass
        print(tb, flush=True)
        raise
