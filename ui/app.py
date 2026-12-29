from __future__ import annotations

import json
import math
import os
import queue
import re
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Optional

import customtkinter as ctk
import numpy as np

from core.battery import (
    average_current_ma,
    battery_life_days,
    battery_life_hours,
    effective_capacity_mah,
    list_soc_profiles,
    load_soc_profile,
    profile_defaults,
    soc_at_cutoff,
)
from core.capture import CaptureConfig, CaptureThread, band_stats, compute_stats, decimate_minmax
from core.calibration import DEFAULT_GAINS, validate_gains
from core.formatting import DASH, FIELD_FORMATS, fmt_num, parse_num
from core.ppk2_driver import FakePPK2, PPK2Error, PPK2Hardware, SAMPLE_RATE_HZ
from core.profiles import export_csv_xy, load_profile, save_profile
from core.sweep import (
    BrownoutResult,
    SweepCancelled,
    SweepConfig,
    estimate_sweep_seconds,
    export_sweep_csv,
    measure_settle_time,
    run_brownout,
    run_sweep,
    sample_average,
    save_sweep,
    sweep_result_from_dict,
    voltage_mv_for_soc,
)
from core.paths import app_icon_path, soc_profiles_dir, ensure_user_data_dir
from core.version import __version__

from .plots import MplPlot
from .calibration import CalibrationWindow
from .theme import COLORS, LIGHT_COLORS, STR, get_language, set_language
from .windows import AboutWindow, BrownoutConfirmDialog, CompareWindow, HelpWindow, SweepResultWindow


class ToolTip:
    def __init__(self, widget, text: str, colors: Optional[dict] = None):
        self.widget = widget
        self.text = text
        self.colors = colors or COLORS
        self.tip = None
        self._after_id = None
        widget.bind("<Enter>", self._schedule)
        widget.bind("<Leave>", self.hide)

    def _schedule(self, _=None):
        if self.tip is None and self._after_id is None and self.text:
            try:
                self._after_id = self.widget.after(1000, self.show)
            except Exception:
                self._after_id = None

    def show(self, _=None):
        self._after_id = None
        if self.tip or not self.text:
            return
        x = self.widget.winfo_rootx() + 18
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        c = self.colors
        self.tip = tw = ctk.CTkToplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        lbl = ctk.CTkLabel(tw, text=self.text, fg_color=c.get("tooltip_bg", "#333"),
                           corner_radius=6, text_color=c.get("tooltip_fg", "#eee"),
                           padx=8, pady=6, wraplength=340, justify="left",
                           font=ctk.CTkFont(size=11))
        lbl.pack()
        try:
            tw.lift()
        except Exception:
            pass

    def hide(self, _=None):
        if self._after_id is not None:
            try:
                self.widget.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        if self.tip:
            try:
                self.tip.destroy()
            except Exception:
                pass
            self.tip = None


class InfoHint:
    """'ⓘ' icon with hover tooltip and click popover."""

    def __init__(self, parent, title: str, text: str, colors: dict):
        self.colors = colors
        self.title = title
        self.text = text
        self.pop = None
        self.btn = ctk.CTkButton(
            parent, text="ⓘ", width=22, height=22, corner_radius=11,
            fg_color="transparent", hover_color=colors["panel_alt"],
            text_color=colors["accent"], border_width=0,
            font=ctk.CTkFont(size=14), command=self.toggle,
        )
        self.tip = ToolTip(self.btn, text, colors)

    def toggle(self):
        if self.pop is not None:
            self.close()
            return
        b = self.btn
        c = self.colors
        pop = ctk.CTkToplevel(b)
        pop.wm_overrideredirect(True)
        self.pop = pop
        frame = ctk.CTkFrame(pop, fg_color=c["panel_alt"], border_width=1,
                             border_color=c["border"], corner_radius=6)
        frame.pack(fill="both", expand=True, padx=1, pady=1)
        ctk.CTkLabel(frame, text=self.title, font=ctk.CTkFont(size=12, weight="bold"),
                     text_color=c["text"]).pack(anchor="w", padx=10, pady=(8, 2))
        ctk.CTkLabel(frame, text=self.text, wraplength=300, justify="left",
                     text_color=c["text"], font=ctk.CTkFont(size=11)).pack(
            anchor="w", padx=10, pady=(0, 8))
        pop.update_idletasks()
        w = 324
        h = max(40, int(frame.winfo_reqheight()))
        x = b.winfo_rootx() + b.winfo_width() + 6
        y = b.winfo_rooty() - 4
        sw, sh = b.winfo_screenwidth(), b.winfo_screenheight()
        if x + w > sw - 8:
            x = max(8, b.winfo_rootx() - w - 2)
        if y + h > sh - 40:
            y = max(8, sh - h - 60)
        pop.geometry(f"{w}x{h}+{int(x)}+{int(y)}")
        try:
            pop.lift()
        except Exception:
            pass
        self.tip.hide()

    def close(self):
        if self.pop is not None:
            try:
                self.pop.destroy()
            except Exception:
                pass
            self.pop = None
        self.tip.hide()


class _SweepDeviceAdapter:
    """Adapt the PPK2 wrapper to the pure ``SweepDevice`` interface.

    Keeps one continuous measurement session open (ppk2-api 0.9.2 allows
    ``set_source_voltage()`` while measuring) and returns currents in mA.
    """

    def __init__(self, ppk2, initial_mv: int, restore_output: bool, cancel=None):
        self.ppk2 = ppk2
        self.initial_mv = int(initial_mv)
        self.restore_output = bool(restore_output)
        self.cancel = cancel
        self._session = False

    def _check_cancel(self):
        if self.cancel is not None and self.cancel():
            raise SweepCancelled("Operación cancelada por el usuario.")

    def begin_session(self):
        if self._session:
            return
        try:
            self.ppk2.get_data()  # drain stale bytes
        except Exception:
            pass
        self.ppk2.start_measuring()
        self._session = True

    def end_session(self):
        if not self._session:
            return
        self._session = False
        try:
            self.ppk2.stop_measuring()
        except Exception:
            pass

    def set_voltage_mv(self, mv: int):
        self.ppk2.set_source_voltage_mv(int(mv))

    def capture_samples(self, duration_s: float, discard_s: float = 0.0):
        self._check_cancel()
        if not self._session:
            self.begin_session()
        target = max(1, int(float(duration_s) * SAMPLE_RATE_HZ))
        skip = max(0, int(float(discard_s) * SAMPLE_RATE_HZ))
        chunks = []
        collected = 0
        deadline = time.monotonic() + float(duration_s) + float(discard_s) + 10.0
        while collected < target + skip and time.monotonic() < deadline:
            self._check_cancel()
            reader = getattr(self.ppk2, "read_samples", None)
            if callable(reader):
                ua, _bits = reader()
            else:
                buf = self.ppk2.get_data()
                ua, _bits = self.ppk2.get_samples(buf) if buf else ([], [])
            if ua:
                arr = np.asarray(ua, dtype=np.float64) / 1000.0
                chunks.append(arr)
                collected += int(arr.size)
            else:
                time.sleep(0.005)
        if not chunks:
            raise RuntimeError("El PPK2 no entregó muestras durante la captura del barrido.")
        if collected < target + skip:
            raise RuntimeError(
                f"Captura incompleta del barrido: {collected}/{target + skip} muestras antes del timeout."
            )
        data = np.concatenate(chunks)[: target + skip]
        return data[skip: skip + target].tolist()

    def settle(self, seconds: float):
        deadline = time.monotonic() + max(0.0, float(seconds))
        while time.monotonic() < deadline:
            self._check_cancel()
            # Keep the USB stream drained while the output settles, otherwise
            # the next capture can decode samples acquired at the prior voltage.
            reader = getattr(self.ppk2, "read_samples", None)
            if callable(reader):
                reader()
            else:
                buf = self.ppk2.get_data()
                if buf:
                    self.ppk2.get_samples(buf)
            time.sleep(min(0.005, max(0.0, deadline - time.monotonic())))

    def measure_settle(self, mv, max_s: float, tolerance: float, window_s: float):
        trace = []
        started = time.monotonic()
        limit = max(0.0, float(max_s))
        while time.monotonic() - started < limit:
            self._check_cancel()
            values = self.capture_samples(0.02, 0.0)
            if values:
                trace.append((time.monotonic() - started, sample_average(values)))
        return measure_settle_time(trace, tolerance, window_s, max_s)

    def restart_measure(self):
        self.end_session()
        self.begin_session()

    def restore_voltage(self):
        self.end_session()
        try:
            self.ppk2.set_source_voltage_mv(self.initial_mv)
        except Exception:
            pass
        try:
            self.ppk2.toggle_dut_power(self.restore_output)
        except Exception:
            pass


class BattLabApp(ctk.CTk):
    def __init__(self, mock: bool = False, soc_dir: Optional[Path] = None,
                 theme: Optional[str] = None, window_size: Optional[tuple[int, int]] = None,
                 ppk2=None):
        super().__init__()
        self.mock = mock
        self.soc_dir = Path(soc_dir) if soc_dir else soc_profiles_dir()
        self.user_data_dir = ensure_user_data_dir()
        settings = self._load_ui_settings()
        initial_theme = theme if theme is not None else settings.get("theme", "dark")
        self.theme = "light" if str(initial_theme).lower() == "light" else "dark"
        self.lang = set_language(settings.get("lang", "es"))
        self.colors = dict(LIGHT_COLORS if self.theme == "light" else COLORS)

        ctk.set_appearance_mode(self.theme)
        ctk.set_default_color_theme("blue")

        self.title(f"{STR['app_title']}  v{__version__}")
        icon_path = app_icon_path()
        if icon_path is not None:
            try:
                self.iconbitmap(str(icon_path))
            except Exception:
                pass
        if window_size:
            self.geometry(f"{int(window_size[0])}x{int(window_size[1])}")
        else:
            self.geometry("1500x920")
        self.minsize(1100, 680)
        self.configure(fg_color=self.colors["bg"])

        self._refresh_theme_styles()

        # State
        if ppk2 is not None:
            self.ppk2 = ppk2
        else:
            self.ppk2 = FakePPK2() if mock else PPK2Hardware()
        self._calibration_window = None
        self.msg_queue: "queue.Queue[dict]" = queue.Queue()
        self._io_log_lines = deque(maxlen=400)
        set_io_logger = getattr(self.ppk2, "set_io_logger", None)
        if callable(set_io_logger):
            set_io_logger(lambda direction, message: self.msg_queue.put({
                "type": "io_log", "direction": direction, "message": message,
            }))
        self.capture_thread: Optional[CaptureThread] = None
        self.active_result = None  # CaptureResult
        self.sleep_result = None
        self.active_samples_ma = np.array([], dtype=np.float64)
        self.sleep_samples_ma = np.array([], dtype=np.float64)
        self.active_stats = None
        self.sleep_stats = None
        self._after_id = None
        self._status_after_id = None
        self._busy = False
        self._optimized_applied = False
        self._active_sel = None
        self._sleep_sel = None
        self._sel_overlays: dict = {}
        self._plot_hosts: dict = {}
        self._info_hints = []
        self._compare_window = None
        self._about_window = None
        self._help_window = None
        # Discharge sweep state
        self.sweep_thread = None
        self.brownout_thread = None
        self.sweep_cancel = None
        self.brownout_cancel = None
        self._active_sweep_adapter = None
        self._sweep_prev_mode = "source"
        self._sweep_prev_voltage_mv = 3700
        self._sweep_prev_output_on = False
        self._dut_output_on = False
        self.sweep_busy = False
        self._disconnect_waiting_for_sweep = False
        self._disconnect_waiting_for_capture = False
        self._closing_after_sweep = False
        self._emergency_stop_requested = False
        self.sweep_result = None
        self.brownout_result = None
        self.sweep_result_window = None
        self._sweep_brownout_dialog = None

        self._build_ui()
        self._load_soc_profiles()
        self._apply_profile_defaults()
        self._set_defaults()
        self._refresh_ports()
        self._poll_queue()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _set_operation_controls_enabled(self, enabled: bool):
        """Prevent competing serial commands while capture/sweep owns the device."""
        state = "normal" if enabled and not self._busy and not self.sweep_busy else "disabled"
        for name in ("cap_active_btn", "cap_sleep_btn", "output_on_btn", "output_off_btn",
                     "mode_seg", "sweep_start_btn"):
            widget = getattr(self, name, None)
            if widget is not None:
                try:
                    widget.configure(state=state)
                except Exception:
                    pass

    def _load_ui_settings(self) -> dict:
        try:
            data = json.loads((self.user_data_dir / "ui_settings.json").read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, ValueError, TypeError):
            pass
        return {}

    def _save_ui_settings(self):
        try:
            (self.user_data_dir / "ui_settings.json").write_text(
                json.dumps({"theme": self.theme, "lang": self.lang}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

    def _load_theme_preference(self) -> str:
        return "light" if str(self._load_ui_settings().get("theme", "dark")).lower() == "light" else "dark"

    def _refresh_theme_styles(self):
        c = self.colors
        self.btn_primary = dict(fg_color=c["primary"], hover_color=c["primary_hover"],
                                text_color=c["on_primary"])
        self.btn_outline = dict(fg_color="transparent", border_width=1, text_color=c["text"],
                                border_color=c["border"], hover_color=c["panel_alt"])
        self.btn_neutral = dict(fg_color=c["neutral"], hover_color=c["neutral_hover"],
                                text_color=c["on_neutral"])
        self.btn_green = dict(fg_color=c["green"], hover_color=c["green_hover"],
                              text_color=c["on_green"])
        self.btn_red = dict(fg_color=c["red"], hover_color=c["red_hover"],
                            text_color=c["on_red"])
        self.btn_seg = dict(
            selected_color=c["seg_selected"], selected_hover_color=c["seg_selected_hover"],
            unselected_color=c["seg_unselected"], unselected_hover_color=c["seg_unselected_hover"],
            text_color=c["seg_text"], text_color_disabled=c["muted"],
        )
        self.combo_kw = dict(
            height=26, fg_color=c["panel_alt"], border_color=c["border"],
            button_color=c["border"], button_hover_color=c["muted"],
            dropdown_fg_color=c["panel"], dropdown_hover_color=c["panel_alt"],
            dropdown_text_color=c["text"], text_color=c["text"],
            text_color_disabled=c["muted"], dropdown_font=ctk.CTkFont(size=12),
        )
        self.entry_kw = dict(height=26, fg_color=c["panel_alt"], border_color=c["border"],
                             text_color=c["text"])
        self.check_kw = dict(
            fg_color=c["accent"], hover_color=c["accent"],
            checkmark_color=("#ffffff" if self.theme == "light" else "#10171d"),
            border_color=c["muted"], text_color=c["text"],
        )
        self.progress_kw = dict(height=8, fg_color=c["border"], progress_color=c["accent"])

    def _recolor_widget_tree(self, widget, old_colors: dict, new_colors: dict):
        role_by_option = {
            "fg_color": ("bg", "panel", "panel_alt", "primary", "neutral", "green", "red",
                         "accent", "accent2", "warn", "danger", "seg_selected", "seg_unselected",
                         "toolbar_bg"),
            "bg_color": ("bg", "panel", "panel_alt", "plot_bg"),
            "text_color": ("text", "muted", "accent", "accent2", "warn", "danger", "primary",
                           "on_primary", "on_neutral", "on_green", "on_red", "seg_text", "toolbar_fg"),
            "text_color_disabled": ("muted",),
            "border_color": ("border",),
            "hover_color": ("primary_hover", "panel_alt", "neutral_hover", "green_hover", "red_hover",
                            "accent", "seg_selected_hover", "seg_unselected_hover", "toolbar_hover"),
            "button_color": ("border",),
            "button_hover_color": ("muted",),
            "dropdown_fg_color": ("panel",),
            "dropdown_hover_color": ("panel_alt",),
            "dropdown_text_color": ("text",),
            "progress_color": ("accent",),
            "checkmark_color": ("text",),
            "selected_color": ("seg_selected",),
            "selected_hover_color": ("seg_selected_hover",),
            "unselected_color": ("seg_unselected",),
            "unselected_hover_color": ("seg_unselected_hover",),
            "placeholder_text_color": ("muted",),
            "scrollbar_button_color": ("border",),
            "scrollbar_button_hover_color": ("muted",),
            "scrollbar_fg_color": ("panel_alt",),
            "scrollbar_hover_color": ("muted",),
            "background": ("plot_bg", "bg", "panel", "panel_alt"),
            "bg": ("plot_bg", "bg", "panel", "panel_alt"),
            "foreground": ("text", "plot_fg", "muted"),
            "fg": ("text", "plot_fg", "muted"),
        }
        updates = {}
        for option, roles in role_by_option.items():
            try:
                value = widget.cget(option)
            except Exception:
                continue
            if isinstance(value, str):
                for role in roles:
                    if value == old_colors.get(role) and role in new_colors:
                        updates[option] = new_colors[role]
                        break
        if updates:
            try:
                widget.configure(**updates)
            except Exception:
                pass
        try:
            children = widget.winfo_children()
        except Exception:
            children = []
        for child in children:
            self._recolor_widget_tree(child, old_colors, new_colors)

    def _set_theme(self, theme: str):
        new_theme = "light" if str(theme).lower() == "light" else "dark"
        if new_theme == self.theme:
            return
        old_colors = dict(self.colors)
        new_palette = LIGHT_COLORS if new_theme == "light" else COLORS
        self.theme = new_theme
        self.colors.clear()
        self.colors.update(new_palette)
        ctk.set_appearance_mode(new_theme)
        self._refresh_theme_styles()
        self.configure(fg_color=self.colors["bg"])
        self._recolor_widget_tree(self, old_colors, self.colors)
        MplPlot.apply_theme_to_all(old_colors, self.colors)
        if hasattr(self, "appearance_var"):
            self.appearance_var.set(STR["theme_light"] if new_theme == "light" else STR["theme_dark"])
        self._save_ui_settings()

    def _on_theme_select(self, value):
        self._set_theme("light" if str(value) == STR["theme_light"] else "dark")

    def _on_lang_select(self, value):
        self._set_language("en" if str(value) == STR["lang_en"] else "es")

    def _set_language(self, lang: str):
        new_lang = "en" if str(lang).lower() == "en" else "es"
        if new_lang == get_language():
            return
        if self._busy or self.sweep_busy:
            if hasattr(self, "lang_var"):
                self.lang_var.set(STR["lang_en"] if self.lang == "en" else STR["lang_es"])
            return

        # Snapshot current state before rebuilding UI widgets with new language.
        profile_snap = self._gather_profile_data()
        port_val = self.port_var.get()
        port_values = list(self.port_combo.cget("values"))
        mode_val = self.mode_var.get()
        out_on_cap = bool(self.output_on_capture_var.get())
        trig_pin = self._selected_trigger_pin()
        connected = self.ppk2.is_connected()
        conn_port = getattr(self.ppk2, "port", None) or "PPK2"
        active_res = self.active_result
        sleep_res = self.sleep_result
        sweep_res = self.sweep_result
        brownout_res = self.brownout_result

        for win_attr in ("_help_window", "_about_window", "_compare_window", "sweep_result_window"):
            win = getattr(self, win_attr, None)
            if win is not None:
                try:
                    win.destroy()
                except Exception:
                    pass
                setattr(self, win_attr, None)

        self.lang = set_language(new_lang)
        self._save_ui_settings()
        self.title(f"{STR['app_title']}  v{__version__}")
        icon_path = app_icon_path()
        if icon_path is not None:
            try:
                self.iconbitmap(str(icon_path))
            except Exception:
                pass

        for child in list(self.winfo_children()):
            child.destroy()

        self._info_hints = []
        self._sel_overlays = {}
        self._plot_hosts = {}
        self._build_ui()
        self._load_soc_profiles()
        self._apply_profile_data(profile_snap)

        self.port_combo.configure(values=port_values)
        self.port_var.set(port_val)
        self.mode_var.set(mode_val)
        self.output_on_capture_var.set(out_on_cap)
        if trig_pin is not None:
            self.trigger_source_var.set(f"Pin D{trig_pin}")
        else:
            self.trigger_source_var.set(STR["trigger_source_current"])
        self._on_trigger_source_change()
        self._set_connected(connected, conn_port)

        self.active_result = active_res
        self.sleep_result = sleep_res
        self.sweep_result = sweep_res
        self.brownout_result = brownout_res
        if active_res is not None:
            self._plot_result("active", active_res)
        if sleep_res is not None:
            self._plot_result("sleep", sleep_res)
        self._update_soc_chart()

    # ---------------- UI -----------------
    def _build_ui(self):
        self._f_label = ctk.CTkFont(size=12)
        self._f_small = ctk.CTkFont(size=11)
        self._f_cell = ctk.CTkFont(size=12)
        c = self.colors

        # Top bar
        top = ctk.CTkFrame(self, fg_color=c["panel"], corner_radius=0, height=46)
        top.pack(side="top", fill="x")
        top.pack_propagate(False)
        self.top_bar = top

        ctk.CTkLabel(top, text="Battlab PPK2", font=ctk.CTkFont(size=18, weight="bold"),
                     text_color=c["accent"]).pack(side="left", padx=12)

        self.status_dot = ctk.CTkLabel(top, text="●", text_color=c["danger"], font=ctk.CTkFont(size=16))
        self.status_dot.pack(side="left", padx=(10, 2))
        self.status_label = ctk.CTkLabel(top, text=STR["status_disconnected"], text_color=c["muted"])
        self.status_label.pack(side="left", padx=(0, 10))

        self.port_var = ctk.StringVar(value="(auto)")
        self.port_combo = ctk.CTkComboBox(top, variable=self.port_var, values=["(auto)"],
                                          width=180, **self.combo_kw)
        self.port_combo.pack(side="left", padx=4)
        ctk.CTkButton(top, text=STR["refresh"], width=80, height=26,
                      command=self._refresh_ports, **self.btn_primary).pack(side="left", padx=4)
        self.connect_btn = ctk.CTkButton(top, text=STR["connect"], width=110, height=26,
                                         command=self._toggle_connect, **self.btn_primary)
        self.connect_btn.pack(side="left", padx=4)

        self.mode_var = ctk.StringVar(value="source")
        self.mode_seg = ctk.CTkSegmentedButton(top, values=["source", "ampere"], variable=self.mode_var,
                                               height=26, command=self._on_mode_change,
                                               font=ctk.CTkFont(size=12), **self.btn_seg)
        self.mode_seg.pack(side="left", padx=(14, 4))

        self.sim_label = ctk.CTkLabel(top, text=(STR["sim_mode_banner"] if self.mock else ""),
                                      text_color=c["warn"], font=ctk.CTkFont(weight="bold"))
        self.sim_label.pack(side="left", padx=10)

        self.about_button = ctk.CTkButton(top, text=STR["about"], width=90, height=26,
                                          command=self._show_about, **self.btn_outline)
        self.about_button.pack(side="right", padx=10)
        self.help_button = ctk.CTkButton(top, text=STR["help"], width=72, height=26,
                                         command=self._show_help, **self.btn_outline)
        self.help_button.pack(side="right", padx=(0, 2))
        self.calibration_button = ctk.CTkButton(
            top, text=("Calibration" if self.lang == "en" else "Calibración"),
            width=94, height=26, command=self._show_calibration, **self.btn_outline)
        self.calibration_button.pack(side="right", padx=(0, 4))
        self.appearance_var = ctk.StringVar(
            value=STR["theme_light"] if self.theme == "light" else STR["theme_dark"])
        self.appearance_switch = ctk.CTkSegmentedButton(
            top, values=[STR["theme_dark"], STR["theme_light"]],
            variable=self.appearance_var, width=130, height=26,
            command=self._on_theme_select, font=ctk.CTkFont(size=11), **self.btn_seg)
        self.appearance_switch.pack(side="right", padx=(0, 8))
        self.lang_var = ctk.StringVar(
            value=STR["lang_en"] if self.lang == "en" else STR["lang_es"])
        self.lang_switch = ctk.CTkSegmentedButton(
            top, values=[STR["lang_es"], STR["lang_en"]],
            variable=self.lang_var, width=86, height=26,
            command=self._on_lang_select, font=ctk.CTkFont(size=11), **self.btn_seg)
        self.lang_switch.pack(side="right", padx=(0, 6))

        # Bottom status bar: packed BEFORE the expanding main area so it always
        # keeps its 28 px (otherwise at 1366x768 it gets pushed out of the window).
        bottom = ctk.CTkFrame(self, fg_color=c["panel_alt"], corner_radius=0, height=28)
        bottom.pack(side="bottom", fill="x")
        bottom.pack_propagate(False)
        self.bottom_status = ctk.CTkLabel(bottom, text=STR["ready"], text_color=c["muted"],
                                          anchor="w", font=self._f_label)
        self.bottom_status.pack(side="left", padx=10)

        # Main layout
        main = ctk.CTkFrame(self, fg_color=c["bg"])
        main.pack(side="top", fill="both", expand=True, padx=8, pady=6)
        main.grid_columnconfigure(1, weight=4, minsize=520)
        main.grid_columnconfigure(2, weight=1, minsize=400)
        main.grid_rowconfigure(0, weight=1)

        # Left sidebar (steps 1-3)
        left = ctk.CTkScrollableFrame(main, fg_color=c["bg"], width=350,
                                      scrollbar_button_color=c["border"],
                                      scrollbar_button_hover_color=c["muted"])
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6), pady=0)
        self.left_panel = left

        self._build_step1(left)
        self._build_step2(left)
        self._build_step3(left)
        self._build_sweep(left)

        # Center plots
        center = ctk.CTkFrame(main, fg_color=c["bg"])
        center.grid(row=0, column=1, sticky="nsew", padx=(0, 6))
        center.grid_rowconfigure(0, weight=3)
        center.grid_rowconfigure(1, weight=2)
        center.grid_rowconfigure(2, weight=2)
        center.grid_columnconfigure(0, weight=1)

        # Active plot
        act_frame = ctk.CTkFrame(center, fg_color=c["panel"], corner_radius=8)
        act_frame.grid(row=0, column=0, sticky="nsew", pady=(0, 6))
        self.active_plot_frame = act_frame
        act_frame.grid_rowconfigure(1, weight=1)
        act_frame.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(act_frame, text=STR["active_chart"], font=ctk.CTkFont(weight="bold"),
                     text_color=c["text"]).grid(row=0, column=0, sticky="w", padx=8, pady=4)
        act_plot_host = ctk.CTkFrame(act_frame, fg_color=c["panel"])
        act_plot_host.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 6))
        act_plot_host.grid_rowconfigure(0, weight=1)
        act_plot_host.grid_columnconfigure(0, weight=1)
        self._plot_hosts["active"] = act_plot_host
        self.active_plot = MplPlot(act_plot_host, title="", xlabel=STR["axis_time_s"],
                                   ylabel=STR["axis_current_ma"], colors=c, save_name="perfil_activo")
        self.active_plot.widget.grid(row=0, column=0, sticky="nsew")
        self.active_plot.get_toolbar().grid(row=1, column=0, sticky="w", pady=(2, 0))

        # Sleep plot
        sl_frame = ctk.CTkFrame(center, fg_color=c["panel"], corner_radius=8)
        sl_frame.grid(row=1, column=0, sticky="nsew", pady=(0, 6))
        self.sleep_plot_frame = sl_frame
        sl_frame.grid_rowconfigure(1, weight=1)
        sl_frame.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(sl_frame, text=STR["sleep_chart"], font=ctk.CTkFont(weight="bold"),
                     text_color=c["text"]).grid(row=0, column=0, sticky="w", padx=8, pady=4)
        sl_plot_host = ctk.CTkFrame(sl_frame, fg_color=c["panel"])
        sl_plot_host.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 6))
        sl_plot_host.grid_rowconfigure(0, weight=1)
        sl_plot_host.grid_columnconfigure(0, weight=1)
        self._plot_hosts["sleep"] = sl_plot_host
        self.sleep_plot = MplPlot(sl_plot_host, title="", xlabel=STR["axis_time_s"],
                                  ylabel=STR["axis_current_ma"], colors=c, save_name="perfil_sleep")
        self.sleep_plot.widget.grid(row=0, column=0, sticky="nsew")
        self.sleep_plot.get_toolbar().grid(row=1, column=0, sticky="w", pady=(2, 0))

        # SOC plot
        soc_frame = ctk.CTkFrame(center, fg_color=c["panel"], corner_radius=8)
        soc_frame.grid(row=2, column=0, sticky="nsew")
        self.soc_plot_frame = soc_frame
        soc_frame.grid_rowconfigure(1, weight=1)
        soc_frame.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(soc_frame, text=STR["soc_chart"], font=ctk.CTkFont(weight="bold"),
                     text_color=c["text"]).grid(row=0, column=0, sticky="w", padx=8, pady=4)
        soc_plot_host = ctk.CTkFrame(soc_frame, fg_color=c["panel"])
        soc_plot_host.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 6))
        soc_plot_host.grid_rowconfigure(0, weight=1)
        soc_plot_host.grid_columnconfigure(0, weight=1)
        self.soc_plot = MplPlot(soc_plot_host, title="", xlabel=STR["axis_soc"], ylabel="OCV (V)",
                                colors=c, figsize=(5, 2.2), show_toolbar=False, save_name="curva_soc")
        self.soc_plot.widget.grid(row=0, column=0, sticky="nsew")

        # Right panel: results (scrollable so it never overflows on short screens)
        right = ctk.CTkScrollableFrame(main, fg_color=c["panel"], corner_radius=8, width=400,
                                       scrollbar_button_color=c["border"],
                                       scrollbar_button_hover_color=c["muted"])
        right.grid(row=0, column=2, sticky="nsew")
        self.right_panel = right
        right_body = ctk.CTkFrame(right, fg_color="transparent")
        right_body.pack(fill="both", expand=True)
        self._build_results(right_body)

    def _section(self, parent, title, info_title=None, info_text=None):
        c = self.colors
        frame = ctk.CTkFrame(parent, fg_color=c["panel"], corner_radius=8)
        frame.pack(fill="x", padx=0, pady=(0, 6))
        head = ctk.CTkFrame(frame, fg_color="transparent")
        head.pack(fill="x", padx=8, pady=(3, 0))
        ctk.CTkLabel(head, text=title, font=ctk.CTkFont(size=13, weight="bold"),
                     text_color=c["accent"]).pack(side="left")
        if info_text:
            hint = InfoHint(head, info_title or title, info_text, c)
            hint.btn.pack(side="right")
            self._info_hints.append(hint)
        body = ctk.CTkFrame(frame, fg_color="transparent")
        body.pack(fill="x", padx=8, pady=(1, 5))
        return body

    def _row(self, parent, label, widget, row, col=0, padx=3, pady=1, tooltip=None):
        lbl = ctk.CTkLabel(parent, text=label, text_color=self.colors["text"],
                           font=self._f_label)
        lbl.grid(row=row, column=col * 2, sticky="w", padx=padx, pady=pady)
        widget.grid(row=row, column=col * 2 + 1, sticky="ew", padx=padx, pady=pady)
        if tooltip:
            ToolTip(lbl, tooltip, self.colors)
            ToolTip(widget, tooltip, self.colors)
        return lbl

    def _build_step1(self, parent):
        c = self.colors
        body = self._section(parent, STR["step1"],
                             info_title=STR["dut_warning_title"],
                             info_text=STR["dut_warning_long"])
        self.step1_frame = body.master
        body.grid_columnconfigure(1, weight=1)

        self.chem_var = ctk.StringVar(value="")
        self.chem_combo = ctk.CTkComboBox(body, variable=self.chem_var, values=[],
                                          command=lambda _: self._on_profile_change(),
                                          **self.combo_kw)
        self._row(body, STR["chemistry"], self.chem_combo, 0)
        ToolTip(self.chem_combo,
                "Al cambiar el perfil se ajustan capacidad, corte, voltaje de salida y rango de barrido según la curva OCV y la tecnología del CSV. Después puedes editarlos manualmente.",
                c)

        self.capacity_var = ctk.StringVar(value="2600")
        self.capacity_entry = ctk.CTkEntry(body, textvariable=self.capacity_var, **self.entry_kw)
        self._row(body, STR["capacity_mah"], self.capacity_entry, 1)
        self.capacity_entry.bind("<FocusOut>", lambda e: self._on_battery_setting_changed())
        self.capacity_entry.bind("<Return>", lambda e: self._on_battery_setting_changed())

        self.cells_var = ctk.StringVar(value="1")
        self.cells_combo = ctk.CTkComboBox(body, variable=self.cells_var, values=["1", "2", "3", "4"],
                                           width=80, command=lambda _: self._on_battery_setting_changed(),
                                           **self.combo_kw)
        self._row(body, STR["cells"], self.cells_combo, 2)

        self.cells_parallel_var = ctk.StringVar(value="1")
        self.cells_parallel_combo = ctk.CTkComboBox(
            body, variable=self.cells_parallel_var, values=["1", "2", "3", "4"],
            width=80, command=lambda _: self._on_battery_setting_changed(),
            **self.combo_kw)
        self._row(body, STR["cells_parallel"], self.cells_parallel_combo, 3)

        self.cutoff_var = ctk.StringVar(value="3.2")
        self.cutoff_entry = ctk.CTkEntry(body, textvariable=self.cutoff_var, **self.entry_kw)
        self._row(body, STR["dut_cutoff"], self.cutoff_entry, 4)
        self.cutoff_entry.bind("<FocusOut>", lambda e: self._on_battery_setting_changed())
        self.cutoff_entry.bind("<Return>", lambda e: self._on_battery_setting_changed())

        self.vout_var = ctk.StringVar(value="3.7")
        self.vout_combo = ctk.CTkComboBox(
            body, variable=self.vout_var, values=["0.8", "1.2", "1.5", "2.4", "3.0", "3.2",
                                                  "3.3", "3.6", "3.7", "4.2", "4.5", "5.0"],
            command=lambda _: None, **self.combo_kw)
        self._row(body, STR["vout"], self.vout_combo, 5)

        # Output controls
        btns = ctk.CTkFrame(body, fg_color="transparent")
        btns.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(3, 1))
        self.output_buttons_frame = btns
        btns.grid_columnconfigure((0, 1), weight=1)
        self.output_on_btn = ctk.CTkButton(btns, text=STR["output_on"], height=26,
                                           command=self._output_on, **self.btn_green)
        self.output_on_btn.grid(row=0, column=0, padx=2, sticky="ew")
        self.output_off_btn = ctk.CTkButton(btns, text=STR["output_off"], height=26,
                                            command=self._output_off, **self.btn_red)
        self.output_off_btn.grid(row=0, column=1, padx=2, sticky="ew")

        self.output_on_capture_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(body, text=STR["output_on_capture"], variable=self.output_on_capture_var,
                        checkbox_width=18, checkbox_height=18, font=self._f_label,
                        **self.check_kw).grid(row=7, column=0, columnspan=2, sticky="w", pady=1)

        note = ctk.CTkLabel(body, text=STR["no_shunt"], text_color=c["muted"], wraplength=320,
                            justify="left", anchor="w", font=self._f_small)
        note.grid(row=8, column=0, columnspan=2, sticky="w", pady=(1, 0))
        ToolTip(note, "El Power Profiler Kit II cambia de rango automáticamente; por eso no se necesita ni existe selección de shunt como en el BattLab-One original.", c)

    def _build_step2(self, parent):
        c = self.colors
        body = self._section(parent, STR["step2"])
        self.step2_frame = body.master
        body.grid_columnconfigure(1, weight=1)

        self.active_dur_var = ctk.StringVar(value="10")
        self._row(body, STR["duration_s"],
                  ctk.CTkEntry(body, textvariable=self.active_dur_var, **self.entry_kw), 0)

        self.use_trigger_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(body, text=STR["use_trigger"], variable=self.use_trigger_var,
                        checkbox_width=18, checkbox_height=18, font=self._f_label,
                        **self.check_kw).grid(row=1, column=0, columnspan=2, sticky="w", pady=1)

        self.trigger_source_var = ctk.StringVar(value=STR["trigger_source_current"])
        self.trigger_source_combo = ctk.CTkComboBox(
            body, variable=self.trigger_source_var,
            values=[STR["trigger_source_current"]] + [f"Pin D{i}" for i in range(8)],
            state="readonly", command=self._on_trigger_source_change, **self.combo_kw)
        self._row(body, STR["trigger_source"], self.trigger_source_combo, 2,
                  tooltip="Elige si el disparo usa el umbral de corriente o uno de los 8 pines digitales de entrada del PPK2 (D0–D7, flanco ascendente).")

        self.trigger_ma_var = ctk.StringVar(value="1.0")
        self.trigger_ma_entry = ctk.CTkEntry(body, textvariable=self.trigger_ma_var, **self.entry_kw)
        self._row(body, STR["trigger_level"], self.trigger_ma_entry, 3,
                  tooltip="Disparo por flanco ascendente: inicia cuando la corriente supera el umbral; termina cuando cae por debajo (con margen) o por timeout.")

        btns = ctk.CTkFrame(body, fg_color="transparent")
        btns.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(3, 1))
        btns.grid_columnconfigure((0, 1), weight=1)
        self.cap_active_btn = ctk.CTkButton(btns, text=STR["capture_active"], height=26,
                                            command=self._capture_active, **self.btn_primary)
        self.cap_active_btn.grid(row=0, column=0, padx=2, sticky="ew")
        self.stop_active_btn = ctk.CTkButton(btns, text=STR["stop"], height=26,
                                             command=self._stop_capture, **self.btn_neutral)
        self.stop_active_btn.grid(row=0, column=1, padx=2, sticky="ew")

        self.active_progress = ctk.CTkProgressBar(body, **self.progress_kw)
        self.active_progress.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(4, 1))
        self.active_progress.set(0)
        self.active_progress_label = ctk.CTkLabel(body, text="", text_color=c["muted"],
                                                  anchor="w", justify="left", font=self._f_small)
        self.active_progress_label.grid(row=6, column=0, columnspan=2, sticky="w")

        self.active_stats_label = ctk.CTkLabel(body, text=STR["stats_active"], text_color=c["muted"],
                                               anchor="w", justify="left", font=self._f_small)
        self.active_stats_label.grid(row=7, column=0, columnspan=2, sticky="w", pady=(1, 0))

        ctk.CTkButton(body, text=STR["apply_selection_active"], height=26,
                      command=lambda: self._apply_selection_to_optimized("active"),
                      **self.btn_outline).grid(row=8, column=0, columnspan=2, sticky="ew", pady=(3, 0))

    def _build_step3(self, parent):
        c = self.colors
        body = self._section(parent, STR["step3"])
        self.step3_frame = body.master
        body.grid_columnconfigure(1, weight=1)

        self.sleep_dur_var = ctk.StringVar(value="10")
        self._row(body, STR["duration_s"],
                  ctk.CTkEntry(body, textvariable=self.sleep_dur_var, **self.entry_kw), 0)

        btns = ctk.CTkFrame(body, fg_color="transparent")
        btns.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(3, 1))
        btns.grid_columnconfigure((0, 1), weight=1)
        self.cap_sleep_btn = ctk.CTkButton(btns, text=STR["capture_sleep"], height=26,
                                           command=self._capture_sleep, **self.btn_primary)
        self.cap_sleep_btn.grid(row=0, column=0, padx=2, sticky="ew")
        self.stop_sleep_btn = ctk.CTkButton(btns, text=STR["stop"], height=26,
                                            command=self._stop_capture, **self.btn_neutral)
        self.stop_sleep_btn.grid(row=0, column=1, padx=2, sticky="ew")

        self.sleep_progress = ctk.CTkProgressBar(body, **self.progress_kw)
        self.sleep_progress.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(4, 1))
        self.sleep_progress.set(0)
        self.sleep_progress_label = ctk.CTkLabel(body, text="", text_color=c["muted"],
                                                 anchor="w", justify="left", font=self._f_small)
        self.sleep_progress_label.grid(row=3, column=0, columnspan=2, sticky="w")

        self.sleep_stats_label = ctk.CTkLabel(body, text=STR["stats_active"], text_color=c["muted"],
                                              anchor="w", justify="left", font=self._f_small)
        self.sleep_stats_label.grid(row=4, column=0, columnspan=2, sticky="w", pady=(1, 0))

        ctk.CTkButton(body, text=STR["apply_selection_sleep"], height=26,
                      command=lambda: self._apply_selection_to_optimized("sleep"),
                      **self.btn_outline).grid(row=5, column=0, columnspan=2, sticky="ew", pady=(3, 0))

    def _build_sweep(self, parent):
        c = self.colors
        body = self._section(parent, STR["step5"],
                             info_title=STR["sweep_voltage_warning"],
                             info_text=STR["sweep_voltage_warning"])
        self.sweep_frame = body.master
        body.grid_columnconfigure(1, weight=1)

        self.sweep_start_var = ctk.StringVar(value="4.2")
        self._row(body, STR["ramp_start_v"], ctk.CTkEntry(
            body, textvariable=self.sweep_start_var, **self.entry_kw), 0,
            tooltip="Voltaje inicial del barrido, en la salida del PPK2.")
        self.sweep_end_var = ctk.StringVar(value="3.2")
        self._row(body, STR["ramp_end_v"], ctk.CTkEntry(
            body, textvariable=self.sweep_end_var, **self.entry_kw), 1,
            tooltip="Voltaje final del barrido. Debe ser menor que el inicial.")
        self.sweep_speed_var = ctk.StringVar(value="5")
        self._row(body, STR["ramp_speed"], ctk.CTkEntry(
            body, textvariable=self.sweep_speed_var, **self.entry_kw), 2,
            tooltip="Velocidad media máxima entre puntos, en mV/s. La captura y la estabilización pueden alargar el recorrido.")
        self.sweep_step_var = ctk.StringVar(value="25")
        self._row(body, STR["ramp_max_step"], ctk.CTkEntry(
            body, textvariable=self.sweep_step_var, **self.entry_kw), 3,
            tooltip="Separación máxima entre voltajes medidos. Un paso menor da más puntos.")
        self.sweep_capture_var = ctk.StringVar(value="1.0")
        self._row(body, STR["sweep_capture_s"], ctk.CTkEntry(
            body, textvariable=self.sweep_capture_var, **self.entry_kw), 4,
            tooltip="Tiempo de medición en cada voltaje. Se guarda la corriente media observada.")
        self.sweep_settle_var = ctk.StringVar(value="2.0")
        self._row(body, STR["sweep_settle_s"], ctk.CTkEntry(
            body, textvariable=self.sweep_settle_var, **self.entry_kw), 5,
            tooltip="Espera después de cambiar el voltaje y antes de medir.")
        self.sweep_settle_max_var = ctk.StringVar(value="10.0")
        self._row(body, STR["sweep_settle_max_s"], ctk.CTkEntry(
            body, textvariable=self.sweep_settle_max_var, **self.entry_kw), 6,
            tooltip="Tiempo máximo de estabilización automática.")
        self.sweep_settle_auto_var = ctk.BooleanVar(value=False)
        settle_auto_check = ctk.CTkCheckBox(
            body, text=STR["sweep_settle_auto"], variable=self.sweep_settle_auto_var,
            checkbox_width=18, checkbox_height=18, font=self._f_label, **self.check_kw)
        settle_auto_check.grid(row=7, column=0, columnspan=2, sticky="w", pady=1)
        ToolTip(settle_auto_check, "Espera hasta que la corriente se estabilice o se alcance el máximo.", c)
        self.sweep_drop_var = ctk.StringVar(value=STR["sweep_drop_peak"])
        drop_combo = ctk.CTkComboBox(
            body, variable=self.sweep_drop_var,
            values=[STR["sweep_drop_peak"], STR["sweep_drop_avg"], STR["sweep_drop_none"]],
            **self.combo_kw)
        self._row(body, STR["sweep_drop"], drop_combo, 8,
                  tooltip="Elige la corriente de referencia inicial para la corrección ESR. Ninguna desactiva la corrección.")
        self.sweep_restart_var = ctk.BooleanVar(value=False)
        restart_check = ctk.CTkCheckBox(
            body, text="Reiniciar medición por paso", variable=self.sweep_restart_var,
            checkbox_width=18, checkbox_height=18, font=self._f_label, **self.check_kw)
        restart_check.grid(row=9, column=0, columnspan=2, sticky="w", pady=1)
        ToolTip(restart_check, "Reinicia la adquisición del PPK2 al cambiar de nivel. Puede aumentar la duración.", c)

        ctk.CTkLabel(body, text=STR["sweep_voltage_warning"], text_color=c["warn"],
                     wraplength=320, justify="left", anchor="w",
                     font=self._f_small).grid(row=17, column=0, columnspan=2, sticky="w", pady=(4, 0))

        btns = ctk.CTkFrame(body, fg_color="transparent")
        btns.grid(row=19, column=0, columnspan=2, sticky="ew", pady=(4, 1))
        btns.grid_columnconfigure((0, 1), weight=1)
        self.sweep_start_btn = ctk.CTkButton(btns, text=STR["sweep_start"], height=26,
                                             command=self._start_sweep, **self.btn_primary)
        self.sweep_start_btn.grid(row=0, column=0, padx=2, sticky="ew")
        self.sweep_cancel_btn = ctk.CTkButton(btns, text=STR["sweep_cancel"], height=26,
                                              command=self._stop_sweep, **self.btn_neutral)
        self.sweep_cancel_btn.grid(row=0, column=1, padx=2, sticky="ew")
        self.sweep_cancel_btn.configure(state="disabled")

        self.sweep_progress = ctk.CTkProgressBar(body, **self.progress_kw)
        self.sweep_progress.grid(row=20, column=0, columnspan=2, sticky="ew", pady=(4, 1))
        self.sweep_progress.set(0)
        self.sweep_progress_label = ctk.CTkLabel(body, text="", text_color=c["muted"],
                                                 anchor="w", justify="left", font=self._f_small)
        self.sweep_progress_label.grid(row=21, column=0, columnspan=2, sticky="w")

        btns2 = ctk.CTkFrame(body, fg_color="transparent")
        btns2.grid(row=22, column=0, columnspan=2, sticky="ew", pady=(3, 1))
        btns2.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkButton(btns2, text=STR["sweep_results"], height=26,
                      command=self._show_sweep_result, **self.btn_outline).grid(
            row=0, column=0, padx=2, sticky="ew")
        ctk.CTkButton(btns2, text=STR["sweep_brownout"], height=26,
                      command=self._start_brownout, **self.btn_outline).grid(
            row=0, column=1, padx=2, sticky="ew")

        self.brownout_step_var = ctk.StringVar(value="50")
        self._row(body, STR["brownout_step_mv"],
                  ctk.CTkEntry(body, textvariable=self.brownout_step_var, **self.entry_kw), 23,
                  tooltip="Tamaño de cada reducción de voltaje durante la búsqueda de brownout.")
        self.brownout_pause_var = ctk.StringVar(value="3")
        self._row(body, STR["brownout_pause_s"],
                  ctk.CTkEntry(body, textvariable=self.brownout_pause_var, **self.entry_kw), 24,
                  tooltip="Tiempo de espera en cada nivel antes de comprobar si el dispositivo sigue funcionando.")
        self.brownout_drop_var = ctk.StringVar(value="0.5")
        self._row(body, STR["brownout_drop"],
                  ctk.CTkEntry(body, textvariable=self.brownout_drop_var, **self.entry_kw), 25,
                  tooltip="Caída relativa de corriente que se considera indicio de brownout. 0,5 representa una caída del 50 % respecto al nivel estable.")

        self.sweep_brownout_apply_btn = ctk.CTkButton(
            body, text=STR["sweep_brownout_apply"], height=26,
            command=self._apply_brownout_to_cutoff, **self.btn_outline)
        self.sweep_brownout_apply_btn.grid(row=26, column=0, columnspan=2, sticky="ew", pady=(2, 0))
        self.sweep_brownout_apply_btn.configure(state="disabled")
        ctk.CTkButton(body, text=STR["sweep_emergency"], height=26,
                      command=self._emergency_stop_sweep, **self.btn_red).grid(
            row=27, column=0, columnspan=2, sticky="ew", pady=(2, 0))

        self.sweep_summary_label = ctk.CTkLabel(body, text=STR["sweep_no_result"],
                                                text_color=c["muted"], anchor="w",
                                                justify="left", font=self._f_small, wraplength=320)
        self.sweep_summary_label.grid(row=28, column=0, columnspan=2, sticky="w", pady=(3, 0))
        for variable in (self.sweep_start_var, self.sweep_end_var, self.sweep_speed_var,
                         self.sweep_step_var, self.sweep_capture_var, self.sweep_settle_var):
            variable.trace_add("write", lambda *_: self._update_sweep_estimate())
        self._update_sweep_estimate()

    # ---------------- Discharge sweep -----------------
    def _drop_key(self) -> str:
        value = str(self.sweep_drop_var.get()).strip().lower()
        if value == str(STR["sweep_drop_avg"]).lower():
            return "average"
        if value == str(STR["sweep_drop_none"]).lower():
            return "none"
        return "peak"

    def _sweep_config(self) -> SweepConfig:
        initial_mv = int(round(self._float(self.vout_var.get(), 3.7) * 1000.0))
        def required_number(variable, label):
            try:
                value = float(variable.get().strip().replace(",", "."))
                if not math.isfinite(value):
                    raise ValueError
                return value
            except (TypeError, ValueError):
                raise ValueError(f"{label}: introduce un número válido.") from None

        return SweepConfig(
            mode="single",
            rated_capacity_mah=self._float(self.capacity_var.get(), 2600.0),
            cutoff_v=self._float(self.cutoff_var.get(), 3.2),
            cells_series=max(1, int(self._float(self.cells_var.get(), 1))),
            cells_parallel=max(1, int(self._float(self.cells_parallel_var.get(), 1))),
            start_v=required_number(self.sweep_start_var, "Inicio"),
            end_v=required_number(self.sweep_end_var, "Fin"),
            speed_mv_s=required_number(self.sweep_speed_var, "Velocidad"),
            max_step_mv=required_number(self.sweep_step_var, "Paso máximo"),
            restart_each_step=bool(self.sweep_restart_var.get()),
            capture_s=max(0.05, self._float(self.sweep_capture_var.get(), 1.0)),
            settle_s=max(0.0, self._float(self.sweep_settle_var.get(), 2.0)),
            settle_auto=bool(self.sweep_settle_auto_var.get()),
            settle_max_s=max(0.1, self._float(self.sweep_settle_max_var.get(), 10.0)),
            drop_criterion=self._drop_key(),
            initial_voltage_mv=max(800, min(5000, initial_mv)),
            brownout_step_mv=max(1, int(self._float(self.brownout_step_var.get(), 50))),
            brownout_pause_s=max(0.1, self._float(self.brownout_pause_var.get(), 3.0)),
            brownout_drop_ratio=max(0.01, min(0.99, self._float(self.brownout_drop_var.get(), 0.5))),
        )

    def _selected_trigger_pin(self) -> Optional[int]:
        val = (self.trigger_source_var.get() or "").strip()
        if val.startswith("Pin D") and len(val) == 6 and val[5].isdigit():
            pin = int(val[5])
            if 0 <= pin <= 7:
                return pin
        return None

    def _on_trigger_source_change(self, _=None):
        is_digital = self._selected_trigger_pin() is not None
        self.trigger_ma_entry.configure(state="disabled" if is_digital else "normal")

    def _update_sweep_estimate(self):
        if self.sweep_busy:
            return
        try:
            cfg = self._sweep_config()
            seconds = estimate_sweep_seconds(cfg)
            self.sweep_progress_label.configure(
                text=f"Tiempo estimado: {seconds / 60.0:.1f} min")
        except Exception:
            self.sweep_progress_label.configure(text="")

    def _sweep_summary_text(self, result) -> str:
        if result is None:
            return STR["sweep_no_result"]
        lines = [
            f"{STR['sweep_life_h']}: {fmt_num('life_h', result.life_hours)}   "
            f"{STR['sweep_life_d']}: {fmt_num('life_d', result.life_days)}",
            f"{STR['sweep_simple_h']}: {fmt_num('life_h', result.simple_life_hours)}   "
            f"{STR['sweep_diff']}: {result.difference_percent:+.2f} %",
        ]
        if result.anomalies:
            kinds = sorted({a.kind for a in result.anomalies})
            lines.append(f"{STR['sweep_anomaly_list']}: " + ", ".join(kinds))
        return "\n".join(lines)

    def _prepare_sweep_device(self, config: SweepConfig) -> bool:
        if not self._ensure_connected():
            return False
        try:
            self._sweep_prev_mode = str(self.mode_var.get())
            self._sweep_prev_voltage_mv = int(round(self._float(self.vout_var.get(), 3.7) * 1000))
            self._sweep_prev_output_on = bool(
                getattr(self.ppk2, "_dut_on", self._dut_output_on))
            self._dut_output_on = self._sweep_prev_output_on
            self.ppk2.use_source_meter()
            start_mv = (int(round(config.start_v * 1000))
                        if config.start_v is not None else config.initial_voltage_mv)
            self.ppk2.set_source_voltage_mv(start_mv)
            self.ppk2.toggle_dut_power(True)
            self._dut_output_on = True
            return True
        except Exception as e:
            messagebox.showerror(STR["sweep_error"], str(e))
            self._restore_sweep_device()
            return False

    def _restore_sweep_device(self):
        prev_mode = getattr(self, "_sweep_prev_mode", "source")
        prev_mv = int(getattr(self, "_sweep_prev_voltage_mv", 3700))
        prev_on = bool(getattr(self, "_sweep_prev_output_on", False))
        try:
            if str(prev_mode) == "ampere":
                self.ppk2.use_ampere_meter()
            else:
                self.ppk2.use_source_meter()
                self.ppk2.set_source_voltage_mv(prev_mv)
        except Exception:
            pass
        try:
            self.ppk2.toggle_dut_power(prev_on)
            self._dut_output_on = prev_on
        except Exception:
            pass

    def _sweep_thread_body(self, purpose: str, config: SweepConfig, event: threading.Event,
                           path: Optional[Path]):
        result_msg = None
        terminal_msg = None
        adapter = None
        try:
            if path is None:
                raise ValueError(STR["sweep_no_profile"])
            profile = load_soc_profile(path)

            def progress(payload: dict):
                nonlocal result_msg
                msg = dict(payload)
                if msg.get("type") == "done":
                    result_msg = msg
                    return
                msg["module"] = "sweep"
                self.msg_queue.put(msg)

            adapter = _SweepDeviceAdapter(self.ppk2, config.initial_voltage_mv,
                                          self._sweep_prev_output_on, event.is_set)
            self._active_sweep_adapter = adapter
            if purpose == "brownout":
                result = run_brownout(
                    adapter, config.initial_voltage_mv,
                    step_mv=config.brownout_step_mv,
                    pause_s=config.brownout_pause_s,
                    drop_ratio=config.brownout_drop_ratio,
                    capture_s=config.capture_s,
                    cancel=event.is_set, progress=progress)
                result_msg = {"type": "brownout_done", "result": result}
            else:
                run_sweep(config, profile, adapter, cancel=event.is_set, progress=progress)
        except SweepCancelled:
            terminal_msg = {"module": "sweep", "type": "cancelled"}
            result_msg = None
        except Exception as e:
            terminal_msg = {"module": "sweep", "type": "error",
                            "error": f"{type(e).__name__}: {e}"}
            result_msg = None
        finally:
            if adapter is not None:
                try:
                    adapter.restore_voltage()
                except Exception:
                    pass
            self._active_sweep_adapter = None
            self._restore_sweep_device()
            if result_msg is not None:
                result_msg["module"] = "sweep"
                self.msg_queue.put(result_msg)
            elif terminal_msg is not None:
                self.msg_queue.put(terminal_msg)

    def _start_sweep_thread(self, purpose: str, config: SweepConfig):
        # Tk variables may only be read from the main thread.
        path = self._current_profile_path()
        event = threading.Event()
        self.sweep_cancel = event
        self.sweep_busy = True
        self._set_operation_controls_enabled(False)
        self.sweep_start_btn.configure(state="disabled")
        self.sweep_cancel_btn.configure(state="normal")
        self.sweep_progress.set(0)
        self.sweep_progress_label.configure(text=STR["sweep_running"])
        self.sweep_summary_label.configure(text=STR["sweep_running"])
        self._set_status(STR["sweep_running"])
        thread = threading.Thread(
            target=self._sweep_thread_body, args=(purpose, config, event, path),
            daemon=True, name=f"ppk2-{purpose}")
        if purpose == "brownout":
            self.brownout_thread = thread
        else:
            self.sweep_thread = thread
        thread.start()

    def _start_sweep(self):
        self._clear_status()
        if self.sweep_busy or self._busy:
            messagebox.showinfo(STR["step5"], STR["sweep_busy"])
            return
        try:
            config = self._sweep_config()
            estimate_sweep_seconds(config)  # Validate the range before enabling output.
        except Exception as e:
            messagebox.showerror(STR["sweep_error"], str(e))
            return
        if not self._prepare_sweep_device(config):
            return
        self.brownout_result = None
        self.sweep_brownout_apply_btn.configure(state="disabled")
        self._start_sweep_thread("sweep", config)

    def _stop_sweep(self):
        self._clear_status()
        if self.sweep_cancel is not None:
            self.sweep_cancel.set()
        self._set_status(STR["sweep_stopping"])

    def _emergency_stop_sweep(self):
        self._clear_status()
        self._emergency_stop_requested = True
        if self.sweep_cancel is not None:
            self.sweep_cancel.set()
        # The worker owns the serial connection during acquisition. Let it
        # restore voltage/output in its finally block before reporting stopped.
        self.sweep_progress_label.configure(text=STR["sweep_stopping"])
        self._set_status(STR["sweep_stopping"])

    def _start_brownout(self):
        self._clear_status()
        if self.sweep_busy or self._busy:
            messagebox.showinfo(STR["sweep_brownout"], STR["sweep_busy"])
            return
        dialog = BrownoutConfirmDialog(
            self, self.colors,
            on_confirm=self._run_brownout_confirmed)
        self._sweep_brownout_dialog = dialog

    def _run_brownout_confirmed(self):
        self._sweep_brownout_dialog = None
        try:
            config = self._sweep_config()
        except Exception as e:
            messagebox.showerror(STR["sweep_error"], str(e))
            return
        if not self._prepare_sweep_device(config):
            return
        self._start_sweep_thread("brownout", config)

    def _apply_brownout_to_cutoff(self):
        result = self.brownout_result
        if result is None:
            return
        mv = result.last_stable_mv
        self.cutoff_var.set(f"{mv / 1000.0:.2f}")
        self._on_battery_setting_changed()
        self._set_status(f"{STR['brownout_last_stable']}: {mv / 1000.0:.2f} V")

    def _handle_sweep_msg(self, msg: dict):
        mtype = msg.get("type")
        if mtype == "start":
            estimate = float(msg.get("estimated_s", 0.0))
            total = int(msg.get("total_points", 0))
            note = f"{STR['sweep_running']} · tiempo estimado: {estimate / 60.0:.1f} min"
            if total:
                note = f"0/{total} · " + note
            self.sweep_progress_label.configure(text=note)
            self._set_status(note)
            for warning in (msg.get("warnings") or []):
                self._set_status(str(warning))
            return
        if mtype == "point":
            index = int(msg.get("index", 0)) + 1
            total = max(1, int(msg.get("total", 1)))
            self.sweep_progress.set(min(1.0, index / total))
            soc = float(msg.get("soc", 0.0))
            mv = int(msg.get("voltage_mv", 0))
            current = float(msg.get("i_avg_ma", 0.0))
            remaining = float(msg.get("remaining_s", 0.0)) / 60.0
            self.sweep_progress_label.configure(
                text=(f"{index}/{total} · SOC {soc:.1f} % · {mv} mV · {current:.3f} mA"
                      f" · restante {remaining:.1f} min"))
            return
        if mtype == "ramp_progress":
            pct = max(0.0, min(100.0, float(msg.get("percent", 0.0))))
            remaining = float(msg.get("remaining_s", 0.0)) / 60.0
            mv = int(msg.get("voltage_mv", 0))
            current = float(msg.get("current_ma", 0.0))
            self.sweep_progress.set(pct / 100.0)
            self.sweep_progress_label.configure(
                text=(f"{pct:.0f} % · {mv} mV · {current:.3f} mA"
                      f" · restante {remaining:.1f} min"))
            return
        if mtype == "brownout_step":
            mv = int(msg.get("voltage_mv", 0))
            current = float(msg.get("current_ma", 0.0))
            self.sweep_progress_label.configure(
                text=f"{STR['brownout_progress']}: {mv} mV · {current:.3f} mA")
            return
        if mtype == "settle":
            self._set_status(f"{STR['settle_progress']}: {float(msg.get('settle_s', 0.0)):.2f} s")
            return
        if mtype == "point_skipped":
            reason = msg.get("reason", "")
            self._set_status(
                f"{STR['point_skipped_progress']} {float(msg.get('soc', 0.0)):.1f} % omitido: {reason}")
            return
        if mtype == "cancelled":
            self.sweep_busy = False
            self._set_operation_controls_enabled(True)
            self.sweep_start_btn.configure(state="normal")
            self.sweep_cancel_btn.configure(state="disabled")
            emergency = self._emergency_stop_requested
            self._emergency_stop_requested = False
            label = STR["sweep_emergency_done"] if emergency else STR["sweep_cancelled"]
            status = STR["sweep_emergency_status"] if emergency else STR["sweep_cancelled"]
            self.sweep_progress_label.configure(text=label)
            self._set_status(status)
            return
        if mtype == "error":
            self.sweep_busy = False
            self._set_operation_controls_enabled(True)
            self.sweep_start_btn.configure(state="normal")
            self.sweep_cancel_btn.configure(state="disabled")
            messagebox.showerror(STR["sweep_error"], str(msg.get("error", "Error desconocido")))
            self.sweep_progress_label.configure(text=STR["sweep_error"])
            self._set_status(f"{STR['sweep_error']}: {msg.get('error')}")
            return
        if mtype == "done":
            self.sweep_busy = False
            self._set_operation_controls_enabled(True)
            self.sweep_start_btn.configure(state="normal")
            self.sweep_cancel_btn.configure(state="disabled")
            self.sweep_progress.set(1.0)
            self.sweep_result = msg.get("result")
            self.sweep_summary_label.configure(text=self._sweep_summary_text(self.sweep_result))
            saved_to = self._save_sweep_automatically(self.sweep_result)
            self._update_soc_chart()
            self._show_sweep_result()
            if saved_to:
                note = f"{STR['sweep_done']} Datos guardados en: {saved_to}"
            elif getattr(self, "_sweep_save_error", None):
                note = f"{STR['sweep_done']} No se pudieron guardar: {self._sweep_save_error}"
            else:
                note = STR["sweep_done"]
            self.sweep_progress_label.configure(text=note)
            self._set_status(note)
            return
        if mtype == "brownout_done":
            self.sweep_busy = False
            self._set_operation_controls_enabled(True)
            self.sweep_start_btn.configure(state="normal")
            self.sweep_cancel_btn.configure(state="disabled")
            self.sweep_progress.set(1.0)
            self.brownout_result = msg.get("result")
            self.sweep_brownout_apply_btn.configure(state="normal")
            result = self.brownout_result
            if result is not None:
                stable_v = result.last_stable_mv / 1000.0
                event_v = (result.event_mv / 1000.0) if result.event_mv is not None else DASH
                text = (f"{STR['brownout_last_stable']}: {stable_v:.2f} V\n"
                        f"{STR['brownout_event']}: {event_v} V ({result.reason})")
                self.sweep_summary_label.configure(text=text)
                self._set_status(f"{STR['brownout_last_stable']}: {stable_v:.2f} V")
            return

    def _save_sweep_automatically(self, result) -> Optional[str]:
        """Persist every completed sweep in the user's documents folder."""
        self._sweep_save_error = None
        if result is None:
            return None
        try:
            out_dir = self.user_data_dir / "Barridos"
            out_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            profile = re.sub(r"[^A-Za-z0-9_-]+", "_", result.profile_name).strip("_")
            stem = f"barrido_{profile + '_' if profile else ''}{stamp}"
            save_sweep(out_dir / f"{stem}.json", result)
            export_sweep_csv(out_dir / f"{stem}.csv", result)
            return str(out_dir)
        except Exception as exc:
            self._sweep_save_error = str(exc)
            return None

    def _close_sweep_result_window(self):
        win = getattr(self, "sweep_result_window", None)
        self.sweep_result_window = None
        if win is not None:
            try:
                win.close()
            except Exception:
                pass

    def _show_sweep_result(self):
        self._clear_status()
        if self.sweep_result is None:
            messagebox.showinfo(STR["sweep_window_title"], STR["sweep_no_result"])
            return
        self._close_sweep_result_window()
        self.sweep_result_window = SweepResultWindow(
            self, self.colors, self.sweep_result, on_send=self._send_sweep_to_optimized)

    def _send_sweep_to_optimized(self, result):
        points = list(result.points or [])
        if not points:
            messagebox.showinfo(STR["sweep_window_title"], STR["sweep_no_result"])
            return
        avg_ma = (result.effective_capacity_mah / result.life_hours
                  if result.life_hours > 0 else sum(p.i_avg_ma for p in points) / len(points))
        # Use the integrated average in both phases so a later
        # _recalc_optimized() reproduces exactly the same life.
        values = {
            "active_ma": avg_ma,
            "active_s": result.config.capture_s,
            "sleep_ma": avg_ma,
            "sleep_s": result.config.capture_s,
            "cutoff_v": result.config.cutoff_v,
            "eff_mah": result.effective_capacity_mah,
            "avg_ma": avg_ma,
            "life_h": result.life_hours,
            "life_d": result.life_days,
        }
        for key, value in values.items():
            self._set_opt(key, fmt_num(key, value))
        self._optimized_applied = True
        cap_h = None if self._cap_text("life_h") == "" else self._float(self._cap_text("life_h"), None)
        cap_d = None if self._cap_text("life_d") == "" else self._float(self._cap_text("life_d"), None)
        self._update_cards(cap_h=cap_h, cap_d=cap_d,
                           opt_h=result.life_hours, opt_d=result.life_days)
        self._set_status(STR["sweep_sent"])

    def _build_results(self, parent):
        c = self.colors
        self.results_frame = parent
        parent.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(parent, text=STR["step4"], font=ctk.CTkFont(size=14, weight="bold"),
                     text_color=c["accent"]).grid(row=0, column=0, sticky="w", padx=10, pady=(8, 2))

        # Big life cards: Capturado / Optimizado, same width always (uniform + equal weight)
        cards = ctk.CTkFrame(parent, fg_color="transparent")
        cards.grid(row=1, column=0, sticky="ew", padx=8, pady=1)
        self.life_cards_frame = cards
        cards.grid_columnconfigure(0, weight=1, uniform="life_cards")
        cards.grid_columnconfigure(1, weight=1, uniform="life_cards")
        cards.grid_rowconfigure(0, weight=1)
        self.cap_hours_lbl, self.cap_days_lbl, self.cap_card = self._life_card(
            cards, STR["captured"], 0, "cap")
        self.opt_hours_lbl, self.opt_days_lbl, self.opt_card = self._life_card(
            cards, STR["optimized"], 1, "opt")

        # Table: header and values live in the SAME grid so columns align exactly
        table = ctk.CTkFrame(parent, fg_color="transparent")
        table.grid(row=2, column=0, sticky="ew", padx=10, pady=(4, 0))
        table.grid_columnconfigure(0, weight=0)
        table.grid_columnconfigure((1, 2), weight=1, uniform="res")
        hfont = ctk.CTkFont(size=11, weight="bold")
        ctk.CTkLabel(table, text=STR["tbl_field"], text_color=c["muted"], font=hfont,
                     anchor="w", justify="left").grid(row=0, column=0, sticky="ew", padx=4, pady=(0, 2))
        ctk.CTkLabel(table, text=STR["captured"], text_color=c["muted"], font=hfont,
                     anchor="center", justify="center").grid(row=0, column=1, sticky="ew", pady=(0, 2))
        ctk.CTkLabel(table, text=STR["optimized"], text_color=c["muted"], font=hfont,
                     anchor="center", justify="center").grid(row=0, column=2, sticky="ew", padx=4, pady=(0, 2))

        self.res_rows = {}
        fields = [
            ("active_ma", STR["tbl_active_ma"]),
            ("active_s", STR["tbl_active_s"]),
            ("sleep_ma", STR["tbl_sleep_ma"]),
            ("sleep_s", STR["tbl_sleep_s"]),
            ("cutoff_v", STR["tbl_cutoff_v"]),
            ("eff_mah", STR["tbl_eff_mah"]),
            ("avg_ma", STR["tbl_avg_ma"]),
            ("life_h", STR["tbl_life_h"]),
            ("life_d", STR["tbl_life_d"]),
        ]
        cell_font = self._f_cell
        opt_entry_kw = dict(height=23, fg_color=c["panel_alt"], border_color=c["border"],
                            text_color=c["text"], font=cell_font, justify="center")
        for i, (key, label) in enumerate(fields):
            r = i + 1
            ctk.CTkLabel(table, text=label, text_color=c["text"], anchor="w",
                         font=cell_font).grid(row=r, column=0, sticky="w", padx=4, pady=1)
            cap = ctk.CTkLabel(table, text=DASH, text_color=c["text"], anchor="center",
                               justify="center", font=cell_font)
            cap.grid(row=r, column=1, sticky="ew", pady=1)
            opt = ctk.CTkEntry(table, width=92, **opt_entry_kw)
            opt.grid(row=r, column=2, sticky="ew", padx=4, pady=1)
            self.res_rows[key] = (cap, opt)

        # Buttons
        btns = ctk.CTkFrame(parent, fg_color="transparent")
        btns.grid(row=3, column=0, sticky="ew", padx=10, pady=(6, 2))
        self.profile_actions_frame = btns
        btns.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkButton(btns, text=STR["optimize"], height=26, command=self._optimize,
                      **self.btn_primary).grid(row=0, column=0, padx=2, pady=1, sticky="ew")
        ctk.CTkButton(btns, text=STR["reset"], height=26, command=self._reset_all,
                      **self.btn_neutral).grid(row=0, column=1, padx=2, pady=1, sticky="ew")
        ctk.CTkButton(btns, text=STR["save_profile"], height=26, command=self._save_profile,
                      **self.btn_primary).grid(row=1, column=0, padx=2, pady=1, sticky="ew")
        ctk.CTkButton(btns, text=STR["load_profile"], height=26, command=self._load_profile,
                      **self.btn_primary).grid(row=1, column=1, padx=2, pady=1, sticky="ew")
        ctk.CTkButton(btns, text=STR["export_active"], height=26, command=self._export_active,
                      **self.btn_outline).grid(row=2, column=0, padx=2, pady=1, sticky="ew")
        ctk.CTkButton(btns, text=STR["export_sleep"], height=26, command=self._export_sleep,
                      **self.btn_outline).grid(row=2, column=1, padx=2, pady=1, sticky="ew")
        ctk.CTkButton(btns, text=STR["comparison"], height=26, command=self._compare_profiles,
                      **self.btn_outline).grid(row=3, column=0, columnspan=2, padx=2, pady=1, sticky="ew")

        # Stats
        ctk.CTkLabel(parent, text=STR["stats"], font=ctk.CTkFont(size=13, weight="bold"),
                     text_color=c["accent"]).grid(row=4, column=0, sticky="w", padx=10, pady=(5, 1))
        self.stats_box = ctk.CTkTextbox(parent, height=100, fg_color=c["panel_alt"],
                                        text_color=c["text"],
                                        font=ctk.CTkFont(family="Consolas", size=11),
                                        scrollbar_button_color=c["border"],
                                        scrollbar_button_hover_color=c["muted"])
        self.stats_box.grid(row=5, column=0, sticky="ew", padx=10, pady=(0, 6))
        parent.grid_rowconfigure(5, weight=0)
        self._set_stats_text(STR["stats_empty"])

        terminal_head = ctk.CTkFrame(parent, fg_color="transparent")
        terminal_head.grid(row=6, column=0, sticky="ew", padx=10, pady=(2, 1))
        terminal_head.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(terminal_head, text="Terminal PPK2 · TX/RX",
                     font=ctk.CTkFont(size=13, weight="bold"),
                     text_color=c["accent"]).grid(row=0, column=0, sticky="w")
        ctk.CTkButton(terminal_head, text="Limpiar", width=68, height=23,
                      command=self._clear_io_terminal, **self.btn_outline).grid(
            row=0, column=1, sticky="e")
        self.io_terminal = ctk.CTkTextbox(
            parent, height=150, wrap="word", fg_color=c["panel_alt"],
            text_color=c["text"], font=ctk.CTkFont(family="Consolas", size=10),
            scrollbar_button_color=c["border"], scrollbar_button_hover_color=c["muted"],
        )
        self.io_terminal.grid(row=7, column=0, sticky="nsew", padx=10, pady=(0, 8))
        parent.grid_rowconfigure(7, weight=1)
        self._append_io_log("INFO", "Listo; conecta el PPK2 para registrar TX/RX.")

    def _life_card(self, parent, title, col, key):
        c = self.colors
        card = ctk.CTkFrame(parent, fg_color=c["panel_alt"], corner_radius=8,
                            border_width=1, border_color=c["border"])
        card.grid(row=0, column=col, padx=3, pady=1, sticky="nsew")
        card.grid_columnconfigure(0, weight=1, uniform=f"lc_{key}")
        card.grid_columnconfigure(1, weight=1, uniform=f"lc_{key}")
        ctk.CTkLabel(card, text=title, text_color=c["muted"],
                     font=ctk.CTkFont(size=11, weight="bold")).grid(
            row=0, column=0, columnspan=2, sticky="ew", pady=(3, 0))
        color = c["accent"] if key == "cap" else c["muted"]
        hours = ctk.CTkLabel(card, text=DASH, font=ctk.CTkFont(size=18, weight="bold"),
                             text_color=color)
        hours.grid(row=1, column=0, sticky="ew")
        days = ctk.CTkLabel(card, text=DASH, font=ctk.CTkFont(size=18, weight="bold"),
                            text_color=color)
        days.grid(row=1, column=1, sticky="ew")
        ctk.CTkLabel(card, text=STR["stats_hours"], text_color=c["muted"],
                     font=ctk.CTkFont(size=11)).grid(row=2, column=0, sticky="ew", pady=(0, 3))
        ctk.CTkLabel(card, text=STR["stats_days"], text_color=c["muted"],
                     font=ctk.CTkFont(size=11)).grid(row=2, column=1, sticky="ew", pady=(0, 3))
        return hours, days, card

    # ---------------- Helpers -----------------
    def _set_status(self, text: str):
        try:
            self.bottom_status.configure(text=text)
        except Exception:
            return
        try:
            if self._status_after_id is not None:
                self.after_cancel(self._status_after_id)
        except Exception:
            pass
        self._status_after_id = None
        if text:
            try:
                self._status_after_id = self.after(8000, lambda t=str(text): self._expire_status(t))
            except Exception:
                pass
        try:
            self.update_idletasks()
        except Exception:
            pass

    def _expire_status(self, token: str):
        self._status_after_id = None
        try:
            if self.bottom_status.cget("text") == token:
                self.bottom_status.configure(text="")
        except Exception:
            pass

    def _clear_status(self):
        try:
            if self._status_after_id is not None:
                self.after_cancel(self._status_after_id)
        except Exception:
            pass
        self._status_after_id = None
        try:
            self.bottom_status.configure(text="")
        except Exception:
            pass

    def scroll_left_to(self, frac: float) -> None:
        """Scroll the left sidebar (0.0 = top, 1.0 = bottom). Used by demo mode."""
        try:
            self.left_panel._parent_canvas.yview_moveto(float(frac))
            self.update_idletasks()
        except Exception:
            pass

    def scroll_right_to(self, frac: float) -> None:
        """Scroll the results panel (0.0 = top, 1.0 = bottom). Used by demo mode."""
        try:
            self.right_panel._parent_canvas.yview_moveto(float(frac))
            self.update_idletasks()
        except Exception:
            pass

    def _set_stats_text(self, text: str):
        self.stats_box.configure(state="normal")
        self.stats_box.delete("1.0", "end")
        self.stats_box.insert("1.0", text)
        self.stats_box.configure(state="disabled")

    def _append_io_log(self, direction: str, message: str):
        line = f"{time.strftime('%H:%M:%S')} {direction:>4}  {message}"
        self._io_log_lines.append(line)
        self.io_terminal.configure(state="normal")
        self.io_terminal.delete("1.0", "end")
        self.io_terminal.insert("end", "\n".join(self._io_log_lines) + "\n")
        self.io_terminal.see("end")
        self.io_terminal.configure(state="disabled")

    def _clear_io_terminal(self):
        self._io_log_lines.clear()
        self.io_terminal.configure(state="normal")
        self.io_terminal.delete("1.0", "end")
        self.io_terminal.configure(state="disabled")

    def _set_connected(self, connected: bool, port: str = ""):
        if connected:
            self.status_dot.configure(text_color=self.colors["accent2"])
            self.status_label.configure(text=f"{STR['status_connected']} ({port})")
            self.connect_btn.configure(text=STR["disconnect"])
        else:
            self.status_dot.configure(text_color=self.colors["danger"])
            self.status_label.configure(text=STR["status_disconnected"])
            self.connect_btn.configure(text=STR["connect"])

    def _load_soc_profiles(self):
        profiles = list_soc_profiles(self.soc_dir)
        names = [p.name for p in profiles]
        self.chem_combo.configure(values=names if names else ["(sin perfiles)"])
        if names:
            # prefer LiIon.csv if present
            pick = names[0]
            for n in names:
                if n.lower() == "liion.csv":
                    pick = n
                    break
            self.chem_var.set(pick)

    def _current_profile_path(self) -> Optional[Path]:
        name = self.chem_var.get().strip()
        if not name:
            return None
        p = self.soc_dir / name
        return p if p.exists() else None

    def _set_defaults(self):
        for k in ("active_ma", "sleep_ma"):
            self._set_opt(k, fmt_num(k, 0))
            self._set_cap(k, DASH)
        for k in ("active_s", "sleep_s"):
            self._set_opt(k, fmt_num(k, 0))
            self._set_cap(k, DASH)
        for k in ("cutoff_v", "eff_mah"):
            self._set_cap(k, DASH)
            self._set_opt(k, DASH)
        for k in ("avg_ma", "life_h", "life_d"):
            self._set_cap(k, DASH)
            self._set_opt(k, DASH)
        self._optimized_applied = False
        self._update_cards(cap_h=None, cap_d=None, opt_h=None, opt_d=None)
        self._update_soc_chart()

    def _get_opt(self, key: str) -> str:
        return self.res_rows[key][1].get().strip()

    def _set_opt(self, key: str, value: str):
        e = self.res_rows[key][1]
        e.delete(0, "end")
        e.insert(0, value)

    def _set_cap(self, key: str, value: str):
        self.res_rows[key][0].configure(text=value)

    def _float(self, s: str, default: float = 0.0) -> float:
        v = parse_num(s)
        return default if v is None else float(v)

    # ---------------- PPK2 control -----------------
    def _refresh_ports(self):
        self._clear_status()
        try:
            devs = self.ppk2.list_devices()
            vals = [d.port for d in devs] or (["MOCK"] if self.mock else ["(auto)"])
            self.port_combo.configure(values=vals)
            if vals:
                self.port_var.set(vals[0])
        except Exception as e:
            if self.mock:
                self.port_combo.configure(values=["MOCK"])
                self.port_var.set("MOCK")
            else:
                self.port_combo.configure(values=["(auto)"])
                self._set_status(f"Error listando puertos: {e}")

    def _toggle_connect(self):
        self._clear_status()
        if self.ppk2.is_connected():
            if self.sweep_busy:
                self._stop_sweep()
                self._disconnect_waiting_for_sweep = True
                self.connect_btn.configure(state="disabled")
                self.after(100, self._disconnect_when_sweep_stops)
                return
            if self._busy:
                self._disconnect_waiting_for_capture = True
                self.connect_btn.configure(state="disabled")
                self._stop_capture()
                self._set_status("Deteniendo captura antes de desconectar...")
                self.after(100, self._disconnect_when_capture_stops)
                return
            try:
                self.ppk2.disconnect()
            finally:
                self._dut_output_on = False
                self._set_connected(False)
                self._set_status("PPK2 desconectado.")
            return
        port = self.port_var.get().strip()
        if port in ("(auto)", "", "MOCK") and not self.mock:
            port = None
        try:
            self._set_status("Conectando...")
            self.ppk2.connect(port)
            # default to source meter
            try:
                self.ppk2.use_source_meter()
                self._apply_source_voltage()
                self.ppk2.toggle_dut_power(False)
                self._dut_output_on = False
            except Exception:
                pass
            actual = getattr(self.ppk2, "port", port) or "PPK2"
            self._set_connected(True, str(actual))
            self._set_status(f"Conectado a {actual}")
        except Exception as e:
            self._set_connected(False)
            messagebox.showerror("Conexión PPK2", str(e))
            self._set_status(f"Error de conexión: {e}")

    def _ensure_connected(self) -> bool:
        if not self.ppk2.is_connected():
            # in mock mode auto-connect
            if self.mock:
                self.ppk2.connect("MOCK")
                self._set_connected(True, "MOCK")
                return True
            messagebox.showwarning("PPK2", STR["no_device"])
            return False
        return True

    def _on_mode_change(self, _=None):
        self._clear_status()
        if not self.ppk2.is_connected():
            return
        try:
            if self.mode_var.get() == "ampere":
                self.ppk2.use_ampere_meter()
            else:
                self.ppk2.use_source_meter()
                self._apply_source_voltage()
        except Exception as e:
            messagebox.showerror("Modo PPK2", str(e))

    def _apply_source_voltage(self):
        mv = int(self._float(self.vout_var.get(), 3.7) * 1000)
        self.ppk2.set_source_voltage_mv(mv)

    def _output_on(self):
        self._clear_status()
        if not self._ensure_connected():
            return
        try:
            self._apply_source_voltage()
            self.ppk2.toggle_dut_power(True)
            self._dut_output_on = True
            self._set_status(f"Salida DUT ON ({self.vout_var.get()} V)")
        except Exception as e:
            messagebox.showerror("Salida DUT", str(e))

    def _output_off(self):
        self._clear_status()
        if not self._ensure_connected():
            return
        try:
            self.ppk2.toggle_dut_power(False)
            self._dut_output_on = False
            self._set_status("Salida DUT OFF")
        except Exception as e:
            messagebox.showerror("Salida DUT", str(e))

    # ---------------- SOC chart -----------------
    @staticmethod
    def _fmt_profile_number(value: float, decimals: int = 2) -> str:
        text = f"{float(value):.{decimals}f}"
        if "." in text:
            text = text.rstrip("0")
            if text.endswith("."):
                text += "0"
        return text

    def _set_vout_value(self, value: str):
        value = str(value).strip()
        if not value:
            return
        values = [str(v) for v in self.vout_combo.cget("values")]
        if value not in values:
            try:
                values.append(value)
                values.sort(key=lambda v: float(v))
                self.vout_combo.configure(values=values)
            except ValueError:
                pass
        self.vout_var.set(value)

    def _apply_profile_defaults(self):
        """Fill battery fields from the selected CSV curve and chemistry."""
        path = self._current_profile_path()
        if path is None:
            return None
        try:
            defaults = profile_defaults(load_soc_profile(path), path.name)
        except Exception as e:
            self._set_status(f"Error perfil: {e}")
            return None
        if defaults.capacity_mah is not None:
            self.capacity_var.set(
                f"{defaults.capacity_mah:.1f}".rstrip("0").rstrip("."))
        # Shipped _2/_3 profiles already carry the series-scaled OCV curve;
        # keep series cells at 1 so the sweep does not multiply it twice.
        self.cells_var.set("1")
        self.cutoff_var.set(self._fmt_profile_number(defaults.cutoff_v))
        self._set_vout_value(self._fmt_profile_number(defaults.nominal_v))
        self.sweep_start_var.set(self._fmt_profile_number(defaults.sweep_start_v))
        self.sweep_end_var.set(self._fmt_profile_number(defaults.sweep_end_v))
        return defaults

    def _on_profile_change(self):
        self._clear_status()
        defaults = self._apply_profile_defaults()
        self._update_soc_chart()
        self._recalc_if_captured()
        if defaults is not None:
            self._set_status(STR["profile_defaults_applied"].format(
                name=self.chem_var.get(), tech=defaults.technology))

    def _on_battery_setting_changed(self):
        self._update_soc_chart()
        self._recalc_if_captured()

    def _recalc_if_captured(self):
        if self.active_result is not None or self.sleep_result is not None:
            self._recalc_captured()

    @staticmethod
    def _sweep_matches_profile(sweep, profile, profile_path: Path) -> bool:
        if sweep is None or not sweep.points:
            return False
        saved_file = str(getattr(sweep, "profile_file", "") or "").strip()
        if saved_file:
            return Path(saved_file).name.casefold() == profile_path.name.casefold()

        # Older sweep JSON stored only the CSV's first header row, which is
        # identical in the shipped profiles. Infer the match from V(SOC).
        errors = []
        cfg = sweep.config
        use_esr = str(cfg.drop_criterion).lower() not in ("none", "ninguna", "no", "false")
        for point in sweep.points:
            expected_mv, _ocv, _esr = voltage_mv_for_soc(
                profile, point.soc_percent, sweep.i_ref_ma,
                cfg.cells_series, cfg.cells_parallel, use_esr,
            )
            if expected_mv is not None:
                errors.append(abs(float(expected_mv) - float(point.voltage_mv)))
        return bool(errors) and (sum(errors) / len(errors) <= 25.0)

    def _update_soc_chart(self):
        p = self._current_profile_path()
        if not p:
            return
        try:
            profile = load_soc_profile(p)
            cutoff = self._float(self.cutoff_var.get(), 3.2)
            soc_state = soc_at_cutoff(profile, cutoff)
            eff = effective_capacity_mah(self._float(self.capacity_var.get(), 0), cutoff, profile)
            self._set_opt("cutoff_v", fmt_num("cutoff_v", cutoff))
            self._set_opt("eff_mah", fmt_num("eff_mah", eff))
            # plot
            self.soc_plot.clear()
            sweep = self.sweep_result
            show_sweep = self._sweep_matches_profile(sweep, profile, p)
            self.soc_plot.plot_line(
                profile.soc, profile.ocv, color=self.colors["accent"], linewidth=1.0,
                label="OCV del perfil" if show_sweep else None,
            )
            voltage_ax = None
            if show_sweep:
                sweep_soc = [point.soc_percent for point in sweep.points]
                # The PPK2 reports current only; these are the output-voltage
                # setpoints used by the sweep, not a separate voltage reading.
                sweep_voltage = [point.voltage_mv / 1000.0 for point in sweep.points]
                voltage_ax = self.soc_plot.plot_secondary_line(
                    sweep_soc, sweep_voltage, "V salida PPK2 (V)",
                    color=self.colors["accent2"],
                    label="V salida programada (barrido)",
                )
                handles, labels = self.soc_plot.ax.get_legend_handles_labels()
                voltage_handles, voltage_labels = voltage_ax.get_legend_handles_labels()
                legend = self.soc_plot.ax.legend(
                    handles + voltage_handles, labels + voltage_labels,
                    loc="best", fontsize=7, facecolor=self.colors["panel"],
                    edgecolor=self.colors["grid"], labelcolor=self.colors["plot_fg"],
                )
                legend.get_frame().set_alpha(0.9)
            # mark cutoff point: find y at soc_state
            y = None
            for i in range(len(profile.ocv) - 1):
                if float(profile.ocv[i]) < float(cutoff):
                    y = profile.ocv[i]
            if y is not None:
                self.soc_plot.plot_marker(soc_state, y, color=self.colors["danger"], size=35)
            if voltage_ax is not None:
                # OCV is per cell; the right axis is the PPK2 pack setpoint.
                # Synchronize scales so the two curves can be compared visually.
                y0, y1 = self.soc_plot.ax.get_ylim()
                n_series = max(1, int(sweep.config.cells_series))
                voltage_ax.set_ylim(y0 * n_series, y1 * n_series)
            self.soc_plot.draw()
            # store effective cap for display if no capture yet
            self._set_cap("eff_mah", fmt_num("eff_mah", eff))
            self._set_cap("cutoff_v", fmt_num("cutoff_v", cutoff))
        except Exception as e:
            self._set_status(f"Error SOC: {e}")

    # ---------------- Capture -----------------
    def _apply_output_if_needed(self):
        if self.output_on_capture_var.get():
            self._apply_source_voltage()
            self.ppk2.toggle_dut_power(True)
            self._dut_output_on = True
            self._set_status(f"Salida DUT ON ({self.vout_var.get()} V) para captura")

    def _start_capture(self, kind: str):
        if self._busy or self.sweep_busy:
            messagebox.showinfo("Captura", "Ya hay una captura en curso.")
            return
        if not self._ensure_connected():
            return
        self._clear_status()
        try:
            self._apply_source_voltage()
            if self.mode_var.get() == "ampere":
                self.ppk2.use_ampere_meter()
            else:
                self.ppk2.use_source_meter()
                self._apply_source_voltage()
        except Exception as e:
            messagebox.showerror("PPK2", str(e))
            return

        try:
            self._apply_output_if_needed()
        except Exception as e:
            messagebox.showerror("Salida DUT", str(e))
            return

        if kind == "active":
            duration = max(0.1, self._float(self.active_dur_var.get(), 10.0))
            mode = "trigger" if self.use_trigger_var.get() else "fixed"
            trig_ma = max(0.001, self._float(self.trigger_ma_var.get(), 1.0))
            trig_pin = self._selected_trigger_pin()
            cfg = CaptureConfig(
                mode=mode,
                duration_s=duration,
                trig_source="digital" if trig_pin is not None else "current",
                trig_digital_pin=trig_pin if trig_pin is not None else 0,
                trig_current_ma=trig_ma,
                trig_stop_below_ma=trig_ma * 0.8,
                trig_max_s=max(duration, 30.0),
                ignore_first_ms=50.0,
            )
            self.active_progress.set(0)
            self.active_progress_label.configure(text="Iniciando captura activa...")
        else:
            duration = max(0.1, self._float(self.sleep_dur_var.get(), 10.0))
            cfg = CaptureConfig(mode="fixed", duration_s=duration, ignore_first_ms=100.0)
            self.sleep_progress.set(0)
            self.sleep_progress_label.configure(text="Iniciando captura sleep...")

        # Start measuring
        try:
            # drain stale buffer
            try:
                self.ppk2.get_data()
            except Exception:
                pass
            self.ppk2.start_measuring()
        except Exception as e:
            messagebox.showerror("PPK2", f"No se pudo iniciar la medición: {e}")
            return

        # New capture: previous selection on this plot is no longer valid.
        self._clear_selection(kind, status=False)
        self._busy = True
        self._set_operation_controls_enabled(False)
        self._capture_kind = kind
        self.capture_thread = CaptureThread(self.ppk2, cfg, self.msg_queue)
        self.capture_thread.start()
        self._set_status(f"Capturando {kind}...")

    def _capture_active(self):
        self._start_capture("active")

    def _capture_sleep(self):
        self._start_capture("sleep")

    def _stop_capture(self):
        self._clear_status()
        if self.capture_thread and self.capture_thread.is_alive():
            self.capture_thread.stop()
            self._set_status("Deteniendo captura...")
        else:
            # try to stop measuring anyway
            try:
                if self.ppk2.is_connected():
                    self.ppk2.stop_measuring()
            except Exception:
                pass

    def _poll_queue(self):
        try:
            while True:
                msg = self.msg_queue.get_nowait()
                self._handle_msg(msg)
        except queue.Empty:
            pass
        self._after_id = self.after(100, self._poll_queue)

    def _sweep_worker_alive(self) -> bool:
        return any(thread is not None and thread.is_alive()
                   for thread in (self.sweep_thread, self.brownout_thread))

    def _capture_worker_alive(self) -> bool:
        return self.capture_thread is not None and self.capture_thread.is_alive()

    def _disconnect_when_capture_stops(self):
        if not self._disconnect_waiting_for_capture:
            return
        if self._capture_worker_alive() or self._busy:
            self.after(100, self._disconnect_when_capture_stops)
            return
        self._disconnect_waiting_for_capture = False
        try:
            self.ppk2.disconnect()
        finally:
            self._dut_output_on = False
            self._set_connected(False)
            self.connect_btn.configure(state="normal")
            self._set_status("PPK2 desconectado.")

    def _disconnect_when_sweep_stops(self):
        if not self._disconnect_waiting_for_sweep:
            return
        if self._sweep_worker_alive():
            self.after(100, self._disconnect_when_sweep_stops)
            return
        self._disconnect_waiting_for_sweep = False
        try:
            self.ppk2.disconnect()
        finally:
            self._dut_output_on = False
            self._set_connected(False)
            self.connect_btn.configure(state="normal")
            self._set_status("PPK2 desconectado.")
    def _handle_msg(self, msg: dict):
        if msg.get("module") == "sweep":
            self._handle_sweep_msg(msg)
            return
        if msg.get("type") == "io_log":
            self._append_io_log(msg.get("direction", "INFO"), msg.get("message", ""))
            return
        kind = getattr(self, "_capture_kind", None)
        mtype = msg.get("type")
        if mtype == "progress":
            pct = float(msg.get("percent", 0.0)) / 100.0
            note = msg.get("note", "")
            if kind == "active":
                self.active_progress.set(pct)
                self.active_progress_label.configure(text=note)
            elif kind == "sleep":
                self.sleep_progress.set(pct)
                self.sleep_progress_label.configure(text=note)
            preview = msg.get("preview")
            if preview and kind in ("active", "sleep"):
                try:
                    self._draw_preview(kind, preview[0], preview[1])
                except Exception:
                    pass
            self._set_status(note)
        elif mtype == "status":
            self._set_status(msg.get("note", ""))
        elif mtype == "error":
            self._busy = False
            try:
                self.ppk2.stop_measuring()
            except Exception:
                pass
            messagebox.showerror("Captura", msg.get("error", "Error desconocido"))
            self._set_status(f"Error: {msg.get('error')}")
            if kind == "active":
                self.active_progress_label.configure(text="Error")
            elif kind == "sleep":
                self.sleep_progress_label.configure(text="Error")
            # A failed capture must not leave the partial live preview on screen:
            # restore the last good plot and mark the stats as previous capture.
            if kind in ("active", "sleep"):
                self._show_previous_stats(kind)
                self._restore_data_plot(kind)
            self._set_operation_controls_enabled(True)
            if not self.ppk2.is_connected():
                self._dut_output_on = False
                self._set_connected(False)
        elif mtype == "done":
            self._busy = False
            try:
                self.ppk2.stop_measuring()
            except Exception:
                pass
            result = msg.get("result")
            if kind == "active":
                self._on_active_done(result)
            elif kind == "sleep":
                self._on_sleep_done(result)
            self._set_operation_controls_enabled(True)
            self._set_status("Captura completa.")

    def _show_previous_stats(self, kind: str):
        lbl = self.active_stats_label if kind == "active" else self.sleep_stats_label
        st = self.active_stats if kind == "active" else self.sleep_stats
        if st is None:
            lbl.configure(text=STR["stats_active"])
        else:
            lbl.configure(text=(
                f"{STR['previous_capture']}\n"
                f"Prom: {st.avg_ma:.3f} mA   Dur: {st.duration_s:.2f} s\n"
                f"Mín: {st.min_ma:.3f} mA   Máx: {st.max_ma:.3f} mA"
            ))

    def _plot_result(self, kind: str, result):
        if kind == "active":
            plot, color = self.active_plot, self.colors["accent"]
        else:
            plot, color = self.sleep_plot, self.colors["accent2"]
        ignore_n = int((float(getattr(result.config, "ignore_first_ms", 0.0)) / 1000.0)
                       * int(result.sample_rate_hz))
        if 0 < ignore_n < result.samples_ma.size:
            t, ymin, ymax, yavg = band_stats(
                result.samples_ma[ignore_n:], result.sample_rate_hz,
                max_bins=480, smooth_bins=5)
            x = t + ignore_n / float(result.sample_rate_hz)
        else:
            x, ymin, ymax, yavg = result.band_for_plot(max_bins=480, smooth_bins=5)
        plot.clear()
        duration = float(getattr(result.stats, "duration_s", x[-1] if x.size else 0.0))
        plot.plot_current_band(x, ymin, ymax, yavg, color=color, x_max_s=duration)
        plot.draw()

    def _restore_data_plot(self, kind: str):
        """Redraw the plot of the last successful capture after an error/abort."""
        self._remove_selection_frame(kind)
        if kind == "active":
            self._active_sel = None
        else:
            self._sleep_sel = None
        result = self.active_result if kind == "active" else self.sleep_result
        plot = self.active_plot if kind == "active" else self.sleep_plot
        if result is None:
            try:
                plot.clear()
                plot.draw()
            except Exception:
                pass
            return
        try:
            self._plot_result(kind, result)
            if kind == "active":
                plot.enable_range_selector(lambda x1, y1, x2, y2: self._on_range_select("active", x1, x2))
            else:
                plot.enable_range_selector(lambda x1, y1, x2, y2: self._on_range_select("sleep", x1, x2))
        except Exception:
            pass

    def _draw_preview(self, kind: str, x, y):
        """Live preview of a capture in progress."""
        if kind == "active":
            plot, color = self.active_plot, self.colors["accent"]
        else:
            plot, color = self.sleep_plot, self.colors["accent2"]
        plot.clear()
        plot.plot_current_line(x, y, color=color, linewidth=0.8)
        plot.draw()

    def _on_active_done(self, result):
        self.active_result = result
        self.active_samples_ma = result.samples_ma
        self.active_stats = result.stats
        self._optimized_applied = False
        st = result.stats
        self.active_progress.set(1.0)
        self.active_progress_label.configure(text=f"Completo: {st.n_samples} muestras")
        self.active_stats_label.configure(
            text=(f"Prom: {st.avg_ma:.3f} mA   Dur: {st.duration_s:.2f} s\n"
                  f"Mín: {st.min_ma:.3f} mA   Máx: {st.max_ma:.3f} mA"))

        # plot band + moving average
        self._remove_selection_frame("active")
        self._active_sel = None
        self._plot_result("active", result)
        # enable range selection
        self.active_plot.enable_range_selector(lambda x1, y1, x2, y2: self._on_range_select("active", x1, x2))

        # update table (captured values, formatted per field rules)
        cap_ma = fmt_num("active_ma", st.avg_ma)
        cap_s = fmt_num("active_s", st.duration_s)
        self._set_cap("active_ma", cap_ma)
        self._set_cap("active_s", cap_s)
        self._set_opt("active_ma", cap_ma)
        self._set_opt("active_s", cap_s)
        # update effective capacity from current cutoff/profile
        self._update_effective_capacity_fields()
        self._recalc_captured()
        self._refresh_stats_box()

    def _on_sleep_done(self, result):
        self.sleep_result = result
        self.sleep_samples_ma = result.samples_ma
        self.sleep_stats = result.stats
        self._optimized_applied = False
        st = result.stats
        self.sleep_progress.set(1.0)
        self.sleep_progress_label.configure(text=f"Completo: {st.n_samples} muestras")
        self.sleep_stats_label.configure(
            text=(f"Prom: {st.avg_ma:.3f} mA   Dur: {st.duration_s:.2f} s\n"
                  f"Mín: {st.min_ma:.3f} mA   Máx: {st.max_ma:.3f} mA"))

        self._remove_selection_frame("sleep")
        self._sleep_sel = None
        self._plot_result("sleep", result)
        self.sleep_plot.enable_range_selector(lambda x1, y1, x2, y2: self._on_range_select("sleep", x1, x2))

        cap_ma = fmt_num("sleep_ma", st.avg_ma)
        cap_s = fmt_num("sleep_s", st.duration_s)
        self._set_cap("sleep_ma", cap_ma)
        self._set_cap("sleep_s", cap_s)
        self._set_opt("sleep_ma", cap_ma)
        self._set_opt("sleep_s", cap_s)
        self._update_effective_capacity_fields()
        self._recalc_captured()
        self._refresh_stats_box()

    # ---------------- Selection -----------------
    def _plot_for_kind(self, kind: str) -> MplPlot:
        return self.active_plot if kind == "active" else self.sleep_plot

    def _remove_selection_frame(self, kind: str):
        frame = self._sel_overlays.pop(kind, None)
        if frame is not None:
            try:
                frame.destroy()
            except Exception:
                pass

    def _clear_selection(self, kind: str, status: bool = False):
        """Clear selection visuals + stored selection without touching xlim/ylim."""
        self._remove_selection_frame(kind)
        plot = self._plot_for_kind(kind)
        try:
            plot.clear_range_selection(redraw=True)
        except Exception:
            pass
        if kind == "active":
            self._active_sel = None
        else:
            self._sleep_sel = None
        if status:
            self._set_status("Selección cancelada.")

    def _cancel_selection(self, kind: str):
        self._clear_status()
        self._clear_selection(kind, status=True)

    def _show_selection_overlay(self, kind: str, sel: dict):
        """Floating label + action buttons over the graph (top-right corner)."""
        self._remove_selection_frame(kind)
        host = self._plot_hosts.get(kind)
        if host is None:
            return
        c = self.colors
        frame = ctk.CTkFrame(host, fg_color=c["panel_alt"], border_width=1,
                             border_color=c["border"], corner_radius=6)
        info = (f"I prom {sel['avg_ma']:.3f} mA · dur {sel['duration_s']:.2f} s"
                f" · máx {sel['max_ma']:.3f} mA")
        ctk.CTkLabel(frame, text=info, font=ctk.CTkFont(size=11, weight="bold"),
                     text_color=c["text"]).grid(row=0, column=0, columnspan=2, sticky="w",
                                                padx=8, pady=(4, 2))
        ctk.CTkButton(frame, text=STR["apply_selection_button"], height=24, width=132,
                      font=ctk.CTkFont(size=11),
                      command=lambda k=kind: self._apply_selection_to_optimized(k),
                      **self.btn_primary).grid(row=1, column=0, padx=(6, 2), pady=(0, 5), sticky="ew")
        ctk.CTkButton(frame, text=STR["cancel"], height=24, width=68,
                      font=ctk.CTkFont(size=11),
                      command=lambda k=kind: self._cancel_selection(k),
                      **self.btn_outline).grid(row=1, column=1, padx=(2, 6), pady=(0, 5), sticky="ew")
        frame.place(relx=1.0, rely=0.0, x=-6, y=4, anchor="ne")
        try:
            frame.lift()
        except Exception:
            pass
        self._sel_overlays[kind] = frame

    def _on_range_select(self, kind: str, x1: float, x2: float):
        if x1 > x2:
            x1, x2 = x2, x1
        if kind == "active":
            data = self.active_samples_ma
            sr = self.active_result.sample_rate_hz if self.active_result else 100000
        else:
            data = self.sleep_samples_ma
            sr = self.sleep_result.sample_rate_hz if self.sleep_result else 100000
        if data is None or len(data) == 0:
            return
        i1 = max(0, int(x1 * sr))
        i2 = min(len(data), int(x2 * sr))
        if i2 <= i1:
            return
        seg = data[i1:i2]
        sel = {
            "avg_ma": float(np.mean(seg)),
            "min_ma": float(np.min(seg)),
            "max_ma": float(np.max(seg)),
            "duration_s": float(len(seg)) / sr,
            "x1": x1, "x2": x2,
        }
        if kind == "active":
            self._active_sel = sel
            label = "activa"
        else:
            self._sleep_sel = sel
            label = "sleep"
        self._show_selection_overlay(kind, sel)
        # Also draw the info on the matplotlib axes so it is part of the
        # figure (and of exported PNGs). Does not touch xlim/ylim.
        try:
            self._plot_for_kind(kind).show_selection_info(
                f"I prom {sel['avg_ma']:.3f} mA · dur {sel['duration_s']:.2f} s"
                f" · máx {sel['max_ma']:.3f} mA")
        except Exception:
            pass
        self._set_status(
            f"Selección {label}: I prom {sel['avg_ma']:.3f} mA · {sel['duration_s']:.2f} s"
            f" · máx {sel['max_ma']:.3f} mA"
        )

    def _apply_selection_to_optimized(self, kind: str):
        self._clear_status()
        sel = self._active_sel if kind == "active" else self._sleep_sel
        if not sel:
            messagebox.showinfo("Selección", "Primero arrastra un rectángulo sobre el gráfico para seleccionar un rango.")
            return
        if kind == "active":
            self._set_opt("active_ma", fmt_num("active_ma", sel["avg_ma"]))
            self._set_opt("active_s", fmt_num("active_s", sel["duration_s"]))
        else:
            self._set_opt("sleep_ma", fmt_num("sleep_ma", sel["avg_ma"]))
            self._set_opt("sleep_s", fmt_num("sleep_s", sel["duration_s"]))
        self._recalc_optimized(mark_applied=True)
        self._clear_selection(kind, status=False)
        self._set_status("Selección aplicada a optimizado.")

    # ---------------- Calculations / results -----------------
    def _update_effective_capacity_fields(self):
        p = self._current_profile_path()
        if not p:
            return
        profile = load_soc_profile(p)
        cutoff = self._float(self.cutoff_var.get(), 3.2)
        eff = effective_capacity_mah(self._float(self.capacity_var.get(), 0), cutoff, profile)
        self._set_cap("cutoff_v", fmt_num("cutoff_v", cutoff))
        self._set_cap("eff_mah", fmt_num("eff_mah", eff))
        self._set_opt("cutoff_v", fmt_num("cutoff_v", cutoff))
        self._set_opt("eff_mah", fmt_num("eff_mah", eff))

    def _captured_valid(self) -> bool:
        a_ma = self._float(self._cap_text("active_ma"))
        a_s = self._float(self._cap_text("active_s"))
        s_ma = self._float(self._cap_text("sleep_ma"))
        s_s = self._float(self._cap_text("sleep_s"))
        return a_ma > 0 and a_s > 0 and s_ma > 0 and s_s > 0

    def _update_cards(self, cap_h=None, cap_d=None, opt_h=None, opt_d=None):
        c = self.colors
        self.cap_hours_lbl.configure(
            text=DASH if cap_h is None else fmt_num("life_h", cap_h))
        self.cap_days_lbl.configure(
            text=DASH if cap_d is None else fmt_num("life_d", cap_d))
        if opt_h is None or opt_d is None:
            self.opt_hours_lbl.configure(text=DASH, text_color=c["muted"])
            self.opt_days_lbl.configure(text=DASH, text_color=c["muted"])
            try:
                self.opt_card.configure(border_color=c["border"], fg_color=c["panel_alt"])
            except Exception:
                pass
        else:
            self.opt_hours_lbl.configure(text=fmt_num("life_h", opt_h), text_color=c["accent2"])
            self.opt_days_lbl.configure(text=fmt_num("life_d", opt_d), text_color=c["accent2"])
            try:
                self.opt_card.configure(border_color=c["accent2"])
            except Exception:
                pass

    def _recalc_captured(self):
        p = self._current_profile_path()
        eff = None
        cutoff = self._float(self.cutoff_var.get(), 3.2)
        if p:
            profile = load_soc_profile(p)
            eff = effective_capacity_mah(self._float(self.capacity_var.get(), 0), cutoff, profile)
            self._set_cap("cutoff_v", fmt_num("cutoff_v", cutoff))
            self._set_cap("eff_mah", fmt_num("eff_mah", eff))
        avg = hours = days = None
        if self._captured_valid() and eff is not None and eff > 0:
            act_ma = self._float(self._cap_text("active_ma"))
            act_s = self._float(self._cap_text("active_s"))
            sl_ma = self._float(self._cap_text("sleep_ma"))
            sl_s = self._float(self._cap_text("sleep_s"))
            try:
                avg = average_current_ma(act_ma, act_s, sl_ma, sl_s)
                hours = battery_life_hours(eff, avg)
                days = hours / 24.0
            except Exception:
                avg = hours = days = None
        self._set_cap("avg_ma", DASH if avg is None else fmt_num("avg_ma", avg))
        self._set_cap("life_h", DASH if hours is None else fmt_num("life_h", hours))
        self._set_cap("life_d", DASH if days is None else fmt_num("life_d", days))
        self._update_cards(cap_h=hours, cap_d=days)
        self._recalc_optimized(mark_applied=False)

    def _cap_text(self, key: str) -> str:
        t = self.res_rows[key][0].cget("text")
        return "" if t in (DASH, "-", "") else str(t).strip()

    def _recalc_optimized(self, mark_applied: bool = True):
        if mark_applied:
            self._optimized_applied = True
        applied = self._optimized_applied
        act_ma = self._float(self._get_opt("active_ma"), 0.0)
        act_s = self._float(self._get_opt("active_s"), 0.0)
        sl_ma = self._float(self._get_opt("sleep_ma"), 0.0)
        sl_s = self._float(self._get_opt("sleep_s"), 0.0)
        cutoff = self._float(self._get_opt("cutoff_v"), self._float(self.cutoff_var.get(), 3.2))
        p = self._current_profile_path()
        if p:
            profile = load_soc_profile(p)
            eff = effective_capacity_mah(self._float(self.capacity_var.get(), 0), cutoff, profile)
        else:
            eff = self._float(self._get_opt("eff_mah"), 0.0)
        eff_manual = self._float(self._get_opt("eff_mah"), eff)
        if eff_manual > 0:
            eff = eff_manual
        valid = (
            applied and self._captured_valid()
            and act_ma > 0 and act_s > 0 and sl_ma > 0 and sl_s > 0 and eff > 0
        )
        if not valid:
            for k in ("avg_ma", "life_h", "life_d"):
                self._set_opt(k, DASH)
            self._update_cards(
                cap_h=None if self._cap_text("life_h") == "" else self._float(self._cap_text("life_h"), None),
                cap_d=None if self._cap_text("life_d") == "" else self._float(self._cap_text("life_d"), None),
                opt_h=None, opt_d=None,
            )
            return
        try:
            avg = average_current_ma(act_ma, act_s, sl_ma, sl_s)
            hours = battery_life_hours(eff, avg)
            days = hours / 24.0
        except Exception as e:
            self._set_status(f"Error en cálculo: {e}")
            return
        self._set_opt("avg_ma", fmt_num("avg_ma", avg))
        self._set_opt("life_h", fmt_num("life_h", hours))
        self._set_opt("life_d", fmt_num("life_d", days))
        self._set_opt("eff_mah", fmt_num("eff_mah", eff))
        cap_h = None if self._cap_text("life_h") == "" else self._float(self._cap_text("life_h"), None)
        cap_d = None if self._cap_text("life_d") == "" else self._float(self._cap_text("life_d"), None)
        self._update_cards(cap_h=cap_h, cap_d=cap_d, opt_h=hours, opt_d=days)

    def _optimize(self):
        self._clear_status()
        self._recalc_optimized(mark_applied=True)
        if self._get_opt("life_h") == DASH:
            self._set_status("Optimizar: faltan datos válidos de activo y sleep.")
        else:
            self._set_status("Vida optimizada calculada.")

    def _refresh_stats_box(self):
        lines = []
        if self.active_stats:
            s = self.active_stats
            lines.append("[Activo]")
            lines.append(f"  Promedio: {s.avg_ma:.3f} mA")
            lines.append(f"  Mínimo:   {s.min_ma:.3f} mA")
            lines.append(f"  Máximo:   {s.max_ma:.3f} mA")
            lines.append(f"  Duración: {s.duration_s:.2f} s")
            lines.append(f"  Muestras: {s.n_samples}")
        if self.sleep_stats:
            s = self.sleep_stats
            lines.append("")
            lines.append("[Sleep]")
            lines.append(f"  Promedio: {s.avg_ma:.3f} mA")
            lines.append(f"  Mínimo:   {s.min_ma:.3f} mA")
            lines.append(f"  Máximo:   {s.max_ma:.3f} mA")
            lines.append(f"  Duración: {s.duration_s:.2f} s")
            lines.append(f"  Muestras: {s.n_samples}")
        if not lines:
            lines = [STR["stats_empty"]]
        self._set_stats_text("\n".join(lines))

    # ---------------- File ops -----------------
    def _gather_profile_data(self) -> dict:
        def gcap(k):
            return self._cap_text(k)
        def gopt(k):
            return self._get_opt(k)
        data = {
            "battery": {
                "chemistry_profile": self.chem_var.get(),
                "rated_capacity_mah": self._float(self.capacity_var.get(), 0),
                "cells": int(self._float(self.cells_var.get(), 1)),
                "dut_cutoff_v": self._float(self.cutoff_var.get(), 0),
                "source_voltage_v": self._float(self.vout_var.get(), 0),
            },
            "capture_settings": {
                "active_duration_s": self._float(self.active_dur_var.get(), 10),
                "sleep_duration_s": self._float(self.sleep_dur_var.get(), 10),
                "trigger_mode": bool(self.use_trigger_var.get()),
                "trigger_source": (
                    f"D{self._selected_trigger_pin()}"
                    if self._selected_trigger_pin() is not None
                    else "current"
                ),
                "trigger_ma": self._float(self.trigger_ma_var.get(), 1.0),
            },
            "sweep_settings": {
                "start_v": self._float(self.sweep_start_var.get(), 4.2),
                "end_v": self._float(self.sweep_end_var.get(), 3.2),
                "speed_mv_s": self._float(self.sweep_speed_var.get(), 5.0),
                "max_step_mv": self._float(self.sweep_step_var.get(), 25.0),
                "capture_s": self._float(self.sweep_capture_var.get(), 1.0),
                "settle_s": self._float(self.sweep_settle_var.get(), 2.0),
                "settle_auto": bool(self.sweep_settle_auto_var.get()),
                "settle_max_s": self._float(self.sweep_settle_max_var.get(), 10.0),
                "drop_criterion": self._drop_key(),
                "restart_each_step": bool(self.sweep_restart_var.get()),
                "brownout_step_mv": self._float(self.brownout_step_var.get(), 50.0),
                "brownout_pause_s": self._float(self.brownout_pause_var.get(), 3.0),
                "brownout_drop_ratio": self._float(self.brownout_drop_var.get(), 0.5),
            },
            "captured": {k: gcap(k) for k in self.res_rows.keys()},
            "optimized": {k: gopt(k) for k in self.res_rows.keys()},
            "stats": {
                "active": self.active_stats.__dict__ if self.active_stats else None,
                "sleep": self.sleep_stats.__dict__ if self.sleep_stats else None,
            },
        }
        # optionally include decimated arrays
        if self.active_result is not None:
            x, y = self.active_result.decimated_for_plot(4000)
            data["active_decimated"] = {"t_s": x.tolist(), "i_ma": y.tolist()}
        if self.sleep_result is not None:
            x, y = self.sleep_result.decimated_for_plot(4000)
            data["sleep_decimated"] = {"t_s": x.tolist(), "i_ma": y.tolist()}
        if self.sweep_result is not None:
            data["sweep"] = self.sweep_result.to_dict()
            summary = {
                "sweep_life_h": self.sweep_result.life_hours,
                "sweep_simple_h": self.sweep_result.simple_life_hours,
                "sweep_diff": self.sweep_result.difference_percent,
            }
            data["captured"].update(summary)
            data["optimized"].update(summary)
        if self.brownout_result is not None:
            result = self.brownout_result
            data["brownout"] = {
                "initial_mv": result.initial_mv,
                "last_stable_mv": result.last_stable_mv,
                "event_mv": result.event_mv,
                "reason": result.reason,
            }
            for key in ("captured", "optimized"):
                data[key]["sweep_brownout"] = result.last_stable_mv
        return data

    def _save_profile(self):
        self._clear_status()
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON", "*.json")],
            initialdir=str(self.user_data_dir),
            initialfile="perfil_bateria.json",
        )
        if not path:
            return
        try:
            save_profile(path, self._gather_profile_data())
            self._set_status(f"Perfil guardado: {path}")
        except Exception as e:
            messagebox.showerror("Guardar perfil", str(e))

    def _load_profile(self):
        self._clear_status()
        path = filedialog.askopenfilename(
            filetypes=[("JSON/CSV", "*.json *.csv"), ("JSON", "*.json"), ("CSV legado", "*.csv")],
            initialdir=str(self.user_data_dir),
        )
        if not path:
            return
        try:
            if path.lower().endswith(".csv"):
                from core.profiles import load_legacy_battlab_csv
                data = load_legacy_battlab_csv(path)
            else:
                data = load_profile(path)
            self._apply_profile_data(data)
            self._set_status(f"Perfil cargado: {path}")
        except Exception as e:
            messagebox.showerror("Abrir perfil", str(e))

    def _apply_profile_data(self, data: dict):
        b = data.get("battery", {})
        if b:
            chem = b.get("chemistry_profile")
            if chem:
                # try to match by filename
                for v in self.chem_combo.cget("values"):
                    if v.lower() == str(chem).lower() or v.lower() == Path(str(chem)).name.lower():
                        self.chem_var.set(v)
                        break
            if "rated_capacity_mah" in b:
                self.capacity_var.set(str(b["rated_capacity_mah"]))
            if "cells" in b:
                self.cells_var.set(str(int(float(b["cells"]))))
            if "cells_parallel" in b:
                self.cells_parallel_var.set(str(int(float(b["cells_parallel"]))))
            if "dut_cutoff_v" in b:
                self.cutoff_var.set(str(b["dut_cutoff_v"]))
            if "source_voltage_v" in b:
                self._set_vout_value(str(b["source_voltage_v"]))
        cs = data.get("capture_settings", {})
        if cs:
            if "active_duration_s" in cs:
                self.active_dur_var.set(str(cs["active_duration_s"]))
            if "sleep_duration_s" in cs:
                self.sleep_dur_var.set(str(cs["sleep_duration_s"]))
            if "trigger_mode" in cs:
                self.use_trigger_var.set(bool(cs["trigger_mode"]))
            if "trigger_source" in cs:
                src = str(cs["trigger_source"]).strip().upper()
                if src.startswith("D") and len(src) == 2 and src[1].isdigit() and 0 <= int(src[1]) <= 7:
                    self.trigger_source_var.set(f"Pin {src}")
                else:
                    self.trigger_source_var.set(STR["trigger_source_current"])
                self._on_trigger_source_change()
            if "trigger_ma" in cs:
                self.trigger_ma_var.set(str(cs["trigger_ma"]))
        ss = data.get("sweep_settings", {})
        if ss:
            numeric = (
                ("start_v", self.sweep_start_var),
                ("end_v", self.sweep_end_var),
                ("speed_mv_s", self.sweep_speed_var),
                ("max_step_mv", self.sweep_step_var),
                ("capture_s", self.sweep_capture_var),
                ("settle_s", self.sweep_settle_var),
                ("settle_max_s", self.sweep_settle_max_var),
                ("brownout_step_mv", self.brownout_step_var),
                ("brownout_pause_s", self.brownout_pause_var),
                ("brownout_drop_ratio", self.brownout_drop_var),
            )
            for key, variable in numeric:
                if key in ss:
                    num = parse_num(ss[key])
                    if num is not None:
                        if key in ("start_v", "end_v"):
                            variable.set(self._fmt_profile_number(num))
                        else:
                            variable.set(f"{num:g}")
            if "settle_auto" in ss:
                self.sweep_settle_auto_var.set(bool(ss["settle_auto"]))
            if "restart_each_step" in ss:
                self.sweep_restart_var.set(bool(ss["restart_each_step"]))
            if "drop_criterion" in ss:
                labels = {
                    "peak": STR["sweep_drop_peak"],
                    "average": STR["sweep_drop_avg"],
                    "none": STR["sweep_drop_none"],
                }
                self.sweep_drop_var.set(labels.get(
                    str(ss["drop_criterion"]).lower(), STR["sweep_drop_peak"]))
        cap = data.get("captured", {})
        for k, v in cap.items():
            if k in self.res_rows:
                num = parse_num(v)
                self._set_cap(k, DASH if num is None else fmt_num(k, num))
        opt = data.get("optimized", {})
        for k, v in opt.items():
            if k in self.res_rows:
                num = parse_num(v)
                self._set_opt(k, DASH if num is None else fmt_num(k, num))
        # load decimated curves if present
        ad = data.get("active_decimated")
        if ad and ad.get("t_s") and ad.get("i_ma"):
            x = np.array(ad["t_s"], dtype=float)
            y = np.array(ad["i_ma"], dtype=float)
            self.active_samples_ma = y.copy()  # approximate (no full data)
            self.active_plot.clear()
            self.active_plot.plot_line(x, y, color=self.colors["accent"])
            self.active_plot.draw()
        sd = data.get("sleep_decimated")
        if sd and sd.get("t_s") and sd.get("i_ma"):
            x = np.array(sd["t_s"], dtype=float)
            y = np.array(sd["i_ma"], dtype=float)
            self.sleep_samples_ma = y.copy()
            self.sleep_plot.clear()
            self.sleep_plot.plot_line(x, y, color=self.colors["accent2"])
            self.sleep_plot.draw()
        sweep_data = data.get("sweep")
        self.sweep_result = sweep_result_from_dict(sweep_data) if sweep_data else None
        try:
            self.sweep_summary_label.configure(text=self._sweep_summary_text(self.sweep_result))
        except Exception:
            pass
        brownout_data = data.get("brownout")
        if brownout_data:
            self.brownout_result = BrownoutResult(
                initial_mv=int(brownout_data.get("initial_mv", 0)),
                last_stable_mv=int(brownout_data.get("last_stable_mv", 0)),
                event_mv=(int(brownout_data["event_mv"])
                          if brownout_data.get("event_mv") is not None else None),
                reason=str(brownout_data.get("reason", "")),
            )
            self.sweep_brownout_apply_btn.configure(state="normal")
        else:
            self.brownout_result = None
            self.sweep_brownout_apply_btn.configure(state="disabled")
        self._update_soc_chart()
        # restore computed values/cards from loaded fields
        opt_life = parse_num(self._get_opt("life_h"))
        self._optimized_applied = bool(opt_life is not None and opt_life > 0)
        self._recalc_captured()
        self._refresh_stats_box()

    def _export_active(self):
        self._clear_status()
        if self.active_result is None or len(self.active_result.samples_ma) == 0:
            messagebox.showinfo("Exportar", "No hay datos activos para exportar.")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
            initialdir=str(self.user_data_dir),
            initialfile="captura_activa.csv",
        )
        if not path:
            return
        x = self.active_result.time_axis_s()
        y = self.active_result.samples_ma
        export_csv_xy(path, x.tolist(), y.tolist(), "time_s", "current_mA")
        self._set_status(f"Activo exportado: {path}")

    def _export_sleep(self):
        self._clear_status()
        if self.sleep_result is None or len(self.sleep_result.samples_ma) == 0:
            messagebox.showinfo("Exportar", "No hay datos sleep para exportar.")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
            initialdir=str(self.user_data_dir),
            initialfile="captura_sleep.csv",
        )
        if not path:
            return
        x = self.sleep_result.time_axis_s()
        y = self.sleep_result.samples_ma
        export_csv_xy(path, x.tolist(), y.tolist(), "time_s", "current_mA")
        self._set_status(f"Sleep exportado: {path}")

    def _compare_profiles(self):
        self._clear_status()
        p1 = filedialog.askopenfilename(title="Selecciona perfil A", filetypes=[("JSON", "*.json")], initialdir=str(self.user_data_dir))
        if not p1:
            return
        p2 = filedialog.askopenfilename(title="Selecciona perfil B", filetypes=[("JSON", "*.json")], initialdir=str(self.user_data_dir))
        if not p2:
            return
        def load_any(path):
            data = load_profile(path)
            if data.get("format") == "battlab-ppk2-sweep":
                result = sweep_result_from_dict(data)
                row = {
                    "sweep_life_h": result.life_hours,
                    "sweep_simple_h": result.simple_life_hours,
                    "sweep_diff": result.difference_percent,
                }
                return {"captured": dict(row), "optimized": dict(row)}
            return data

        try:
            d1 = load_any(p1)
            d2 = load_any(p2)
            self._close_compare_window()
            self._compare_window = CompareWindow(
                self, self.colors, d1, d2,
                name_a=Path(p1).stem, name_b=Path(p2).stem,
            )
            self._set_status(f"Comparando perfiles: {Path(p1).name} vs {Path(p2).name}")
        except Exception as e:
            messagebox.showerror("Comparación", str(e))

    def _close_compare_window(self):
        win = self._compare_window
        self._compare_window = None
        if win is not None:
            try:
                win.close()
            except Exception:
                pass

    def _show_about(self):
        self._clear_status()
        self._close_about_window()
        self._about_window = AboutWindow(self, self.colors, __version__, str(self.user_data_dir))

    def _show_calibration(self):
        if self._busy or self.sweep_busy:
            messagebox.showinfo("PPK2", "Stop measurement before calibration."
                                if self.lang == "en" else "Detené la medición antes de calibrar.")
            return
        win = self._calibration_window
        if win is not None and win.winfo_exists():
            win.focus()
            return
        self._calibration_window = CalibrationWindow(
            self, self.ppk2.calibration.gains, self._save_current_gains)

    def _save_current_gains(self, gains):
        gains = validate_gains(gains)
        if self._busy or self.sweep_busy:
            raise RuntimeError("Stop measurement first." if self.lang == "en" else "Detené la medición primero.")
        self.ppk2.set_session_gains(gains)
        self._set_status("Session gains applied." if self.lang == "en" else "Ganancias aplicadas a la sesión.")

    def _close_about_window(self):
        win = self._about_window
        self._about_window = None
        if win is not None:
            try:
                win.close()
            except Exception:
                pass

    def _show_help(self):
        self._close_help_window()
        self._help_window = HelpWindow(self, self.colors)

    def _close_help_window(self):
        win = self._help_window
        self._help_window = None
        if win is not None:
            try:
                win.close()
            except Exception:
                pass

    # ---------------- misc -----------------
    def _reset_all(self):
        self._clear_status()
        if self._busy:
            self._stop_capture()
        if self.sweep_busy:
            self._stop_sweep()
        self.sweep_result = None
        self.brownout_result = None
        self.sweep_brownout_apply_btn.configure(state="disabled")
        self.sweep_summary_label.configure(text=STR["sweep_no_result"])
        self.sweep_progress.set(0)
        self.sweep_progress_label.configure(text="")
        self._close_sweep_result_window()
        self._optimized_applied = False
        self.active_result = None
        self.sleep_result = None
        self.active_samples_ma = np.array([], dtype=np.float64)
        self.sleep_samples_ma = np.array([], dtype=np.float64)
        self.active_stats = None
        self.sleep_stats = None
        self._clear_selection("active", status=False)
        self._clear_selection("sleep", status=False)
        self.active_plot.clear(); self.active_plot.draw()
        self.sleep_plot.clear(); self.sleep_plot.draw()
        self.active_progress.set(0); self.sleep_progress.set(0)
        self.active_progress_label.configure(text="")
        self.sleep_progress_label.configure(text="")
        self.active_stats_label.configure(text=STR["stats_active"])
        self.sleep_stats_label.configure(text=STR["stats_active"])
        for k in ("active_ma", "sleep_ma", "active_s", "sleep_s"):
            self._set_cap(k, DASH)
            self._set_opt(k, fmt_num(k, 0))
        for k in ("cutoff_v", "eff_mah", "avg_ma", "life_h", "life_d"):
            self._set_cap(k, DASH)
            self._set_opt(k, DASH)
        self._update_soc_chart()
        self._update_cards()
        self._set_stats_text(STR["stats_empty"])
        self._update_sweep_estimate()
        self._set_status("Reiniciado.")

    def _on_close(self):
        calibration = self._calibration_window
        if calibration is not None and calibration.busy:
            calibration.cancel.set()
            self.after(100, self._on_close)
            return
        if self._closing_after_sweep:
            return
        try:
            if self._status_after_id is not None:
                self.after_cancel(self._status_after_id)
        except Exception:
            pass
        try:
            self._close_compare_window()
            self._close_about_window()
            self._close_help_window()
            self._close_sweep_result_window()
            dialog = getattr(self, "_sweep_brownout_dialog", None)
            if dialog is not None:
                self._sweep_brownout_dialog = None
                dialog.cancel()
            for h in self._info_hints:
                h.close()
        except Exception:
            pass
        try:
            if self._capture_worker_alive():
                self.capture_thread.stop()
        except Exception:
            pass
        try:
            if self.sweep_cancel is not None:
                self.sweep_cancel.set()
        except Exception:
            pass
        if self._sweep_worker_alive() or self._capture_worker_alive():
            self._closing_after_sweep = True
            self._set_status(STR["sweep_stopping"])
            self.after(100, self._finish_close_after_sweep)
            return
        self._finish_close()

    def _finish_close_after_sweep(self):
        if self._sweep_worker_alive() or self._capture_worker_alive():
            self.after(100, self._finish_close_after_sweep)
            return
        self._finish_close()

    def _finish_close(self):
        try:
            self._restore_sweep_device()
        except Exception:
            pass
        try:
            if self.ppk2.is_connected():
                self.ppk2.stop_measuring()
        except Exception:
            pass
        try:
            if self.ppk2.is_connected():
                self.ppk2.disconnect()
        except Exception:
            pass
        self.destroy()


def run_app(mock: bool = False):
    app = BattLabApp(mock=mock)
    app.mainloop()
