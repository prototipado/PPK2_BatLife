from __future__ import annotations

import json
import os
import queue
import threading
import time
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
    soc_at_cutoff,
)
from core.capture import CaptureConfig, CaptureThread, compute_stats, decimate_minmax
from core.formatting import DASH, FIELD_FORMATS, fmt_num, parse_num
from core.ppk2_driver import FakePPK2, PPK2Error, PPK2Hardware
from core.profiles import export_csv_xy, load_profile, save_profile
from core.paths import soc_profiles_dir, ensure_user_data_dir
from core.version import __version__

from .plots import MplPlot
from .theme import COLORS, LIGHT_COLORS, STR
from .windows import AboutWindow, CompareWindow


class ToolTip:
    def __init__(self, widget, text: str, colors: Optional[dict] = None):
        self.widget = widget
        self.text = text
        self.colors = colors or COLORS
        self.tip = None
        widget.bind("<Enter>", self.show)
        widget.bind("<Leave>", self.hide)

    def show(self, _=None):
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


class BattLabApp(ctk.CTk):
    def __init__(self, mock: bool = False, soc_dir: Optional[Path] = None,
                 theme: str = "dark", window_size: Optional[tuple[int, int]] = None,
                 ppk2=None):
        super().__init__()
        self.mock = mock
        self.soc_dir = Path(soc_dir) if soc_dir else soc_profiles_dir()
        self.theme = "light" if str(theme).lower() == "light" else "dark"
        self.colors = LIGHT_COLORS if self.theme == "light" else COLORS

        ctk.set_appearance_mode(self.theme)
        ctk.set_default_color_theme("blue")

        self.title(f"{STR['app_title']}  v{__version__}")
        if window_size:
            self.geometry(f"{int(window_size[0])}x{int(window_size[1])}")
        else:
            self.geometry("1500x920")
        self.minsize(1100, 680)
        self.configure(fg_color=self.colors["bg"])

        # Reusable themed widget styles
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

        # State
        if ppk2 is not None:
            self.ppk2 = ppk2
        else:
            self.ppk2 = FakePPK2() if mock else PPK2Hardware()
        self.msg_queue: "queue.Queue[dict]" = queue.Queue()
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
        self.user_data_dir = ensure_user_data_dir()
        self._optimized_applied = False
        self._active_sel = None
        self._sleep_sel = None
        self._sel_overlays: dict = {}
        self._plot_hosts: dict = {}
        self._info_hints = []
        self._compare_window = None
        self._about_window = None

        self._build_ui()
        self._load_soc_profiles()
        self._set_defaults()
        self._refresh_ports()
        self._poll_queue()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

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

        ctk.CTkLabel(top, text="BattLab PPK2", font=ctk.CTkFont(size=18, weight="bold"),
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

        self.sim_label = ctk.CTkLabel(top, text=("MODO SIMULACIÓN" if self.mock else ""),
                                      text_color=c["warn"], font=ctk.CTkFont(weight="bold"))
        self.sim_label.pack(side="left", padx=10)

        ctk.CTkButton(top, text=STR["about"], width=90, height=26,
                      command=self._show_about, **self.btn_outline).pack(side="right", padx=10)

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
        act_frame.grid_rowconfigure(1, weight=1)
        act_frame.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(act_frame, text=STR["active_chart"], font=ctk.CTkFont(weight="bold"),
                     text_color=c["text"]).grid(row=0, column=0, sticky="w", padx=8, pady=4)
        act_plot_host = ctk.CTkFrame(act_frame, fg_color=c["panel"])
        act_plot_host.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 6))
        act_plot_host.grid_rowconfigure(0, weight=1)
        act_plot_host.grid_columnconfigure(0, weight=1)
        self._plot_hosts["active"] = act_plot_host
        self.active_plot = MplPlot(act_plot_host, title="", xlabel="Tiempo (s)",
                                   ylabel="Corriente (mA)", colors=c, save_name="perfil_activo")
        self.active_plot.widget.grid(row=0, column=0, sticky="nsew")
        self.active_plot.get_toolbar().grid(row=1, column=0, sticky="w", pady=(2, 0))

        # Sleep plot
        sl_frame = ctk.CTkFrame(center, fg_color=c["panel"], corner_radius=8)
        sl_frame.grid(row=1, column=0, sticky="nsew", pady=(0, 6))
        sl_frame.grid_rowconfigure(1, weight=1)
        sl_frame.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(sl_frame, text=STR["sleep_chart"], font=ctk.CTkFont(weight="bold"),
                     text_color=c["text"]).grid(row=0, column=0, sticky="w", padx=8, pady=4)
        sl_plot_host = ctk.CTkFrame(sl_frame, fg_color=c["panel"])
        sl_plot_host.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 6))
        sl_plot_host.grid_rowconfigure(0, weight=1)
        sl_plot_host.grid_columnconfigure(0, weight=1)
        self._plot_hosts["sleep"] = sl_plot_host
        self.sleep_plot = MplPlot(sl_plot_host, title="", xlabel="Tiempo (s)",
                                  ylabel="Corriente (mA)", colors=c, save_name="perfil_sleep")
        self.sleep_plot.widget.grid(row=0, column=0, sticky="nsew")
        self.sleep_plot.get_toolbar().grid(row=1, column=0, sticky="w", pady=(2, 0))

        # SOC plot
        soc_frame = ctk.CTkFrame(center, fg_color=c["panel"], corner_radius=8)
        soc_frame.grid(row=2, column=0, sticky="nsew")
        soc_frame.grid_rowconfigure(1, weight=1)
        soc_frame.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(soc_frame, text=STR["soc_chart"], font=ctk.CTkFont(weight="bold"),
                     text_color=c["text"]).grid(row=0, column=0, sticky="w", padx=8, pady=4)
        soc_plot_host = ctk.CTkFrame(soc_frame, fg_color=c["panel"])
        soc_plot_host.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 6))
        soc_plot_host.grid_rowconfigure(0, weight=1)
        soc_plot_host.grid_columnconfigure(0, weight=1)
        self.soc_plot = MplPlot(soc_plot_host, title="", xlabel="SOC (%)", ylabel="OCV (V)",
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
        return lbl

    def _build_step1(self, parent):
        c = self.colors
        body = self._section(parent, STR["step1"],
                             info_title=STR["dut_warning_title"],
                             info_text=STR["dut_warning_long"])
        body.grid_columnconfigure(1, weight=1)

        self.chem_var = ctk.StringVar(value="")
        self.chem_combo = ctk.CTkComboBox(body, variable=self.chem_var, values=[],
                                          command=lambda _: self._on_profile_change(),
                                          **self.combo_kw)
        self._row(body, STR["chemistry"], self.chem_combo, 0)

        self.capacity_var = ctk.StringVar(value="2600")
        self.capacity_entry = ctk.CTkEntry(body, textvariable=self.capacity_var, **self.entry_kw)
        self._row(body, STR["capacity_mah"], self.capacity_entry, 1)
        self.capacity_entry.bind("<FocusOut>", lambda e: self._on_battery_setting_changed())
        self.capacity_entry.bind("<Return>", lambda e: self._on_battery_setting_changed())

        self.cells_var = ctk.StringVar(value="1")
        self.cells_combo = ctk.CTkComboBox(body, variable=self.cells_var, values=["1", "2", "3", "4"],
                                           width=80, command=lambda _: self._on_profile_change(),
                                           **self.combo_kw)
        self._row(body, STR["cells"], self.cells_combo, 2)

        self.cutoff_var = ctk.StringVar(value="3.2")
        self.cutoff_entry = ctk.CTkEntry(body, textvariable=self.cutoff_var, **self.entry_kw)
        self._row(body, STR["dut_cutoff"], self.cutoff_entry, 3)
        self.cutoff_entry.bind("<FocusOut>", lambda e: self._on_battery_setting_changed())
        self.cutoff_entry.bind("<Return>", lambda e: self._on_battery_setting_changed())

        self.vout_var = ctk.StringVar(value="3.7")
        self.vout_combo = ctk.CTkComboBox(
            body, variable=self.vout_var, values=["0.8", "1.2", "1.5", "2.4", "3.0", "3.2",
                                                  "3.3", "3.6", "3.7", "4.2", "4.5", "5.0"],
            command=lambda _: None, **self.combo_kw)
        self._row(body, STR["vout"], self.vout_combo, 4)

        # Output controls
        btns = ctk.CTkFrame(body, fg_color="transparent")
        btns.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(3, 1))
        btns.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkButton(btns, text=STR["output_on"], height=26, command=self._output_on,
                      **self.btn_green).grid(row=0, column=0, padx=2, sticky="ew")
        ctk.CTkButton(btns, text=STR["output_off"], height=26, command=self._output_off,
                      **self.btn_red).grid(row=0, column=1, padx=2, sticky="ew")

        self.output_on_capture_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(body, text=STR["output_on_capture"], variable=self.output_on_capture_var,
                        checkbox_width=18, checkbox_height=18, font=self._f_label,
                        **self.check_kw).grid(row=6, column=0, columnspan=2, sticky="w", pady=1)

        note = ctk.CTkLabel(body, text=STR["no_shunt"], text_color=c["muted"], wraplength=320,
                            justify="left", anchor="w", font=self._f_small)
        note.grid(row=7, column=0, columnspan=2, sticky="w", pady=(1, 0))
        ToolTip(note, "El Power Profiler Kit II cambia de rango automáticamente; por eso no se necesita ni existe selección de shunt como en el BattLab-One original.", c)

    def _build_step2(self, parent):
        c = self.colors
        body = self._section(parent, STR["step2"])
        body.grid_columnconfigure(1, weight=1)

        self.active_dur_var = ctk.StringVar(value="10")
        self._row(body, STR["duration_s"],
                  ctk.CTkEntry(body, textvariable=self.active_dur_var, **self.entry_kw), 0)

        self.use_trigger_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(body, text=STR["use_trigger"], variable=self.use_trigger_var,
                        checkbox_width=18, checkbox_height=18, font=self._f_label,
                        **self.check_kw).grid(row=1, column=0, columnspan=2, sticky="w", pady=1)

        self.trigger_ma_var = ctk.StringVar(value="1.0")
        self._row(body, STR["trigger_level"],
                  ctk.CTkEntry(body, textvariable=self.trigger_ma_var, **self.entry_kw), 2,
                  tooltip="Disparo por flanco ascendente: inicia cuando la corriente supera el umbral; termina cuando cae por debajo (con margen) o por timeout.")

        btns = ctk.CTkFrame(body, fg_color="transparent")
        btns.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(3, 1))
        btns.grid_columnconfigure((0, 1), weight=1)
        self.cap_active_btn = ctk.CTkButton(btns, text=STR["capture_active"], height=26,
                                            command=self._capture_active, **self.btn_primary)
        self.cap_active_btn.grid(row=0, column=0, padx=2, sticky="ew")
        self.stop_active_btn = ctk.CTkButton(btns, text=STR["stop"], height=26,
                                             command=self._stop_capture, **self.btn_neutral)
        self.stop_active_btn.grid(row=0, column=1, padx=2, sticky="ew")

        self.active_progress = ctk.CTkProgressBar(body, **self.progress_kw)
        self.active_progress.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(4, 1))
        self.active_progress.set(0)
        self.active_progress_label = ctk.CTkLabel(body, text="", text_color=c["muted"],
                                                  anchor="w", justify="left", font=self._f_small)
        self.active_progress_label.grid(row=5, column=0, columnspan=2, sticky="w")

        self.active_stats_label = ctk.CTkLabel(body, text=STR["stats_active"], text_color=c["muted"],
                                               anchor="w", justify="left", font=self._f_small)
        self.active_stats_label.grid(row=6, column=0, columnspan=2, sticky="w", pady=(1, 0))

        ctk.CTkButton(body, text=STR["apply_selection_active"], height=26,
                      command=lambda: self._apply_selection_to_optimized("active"),
                      **self.btn_outline).grid(row=7, column=0, columnspan=2, sticky="ew", pady=(3, 0))

    def _build_step3(self, parent):
        c = self.colors
        body = self._section(parent, STR["step3"])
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

    def _build_results(self, parent):
        c = self.colors
        parent.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(parent, text=STR["step4"], font=ctk.CTkFont(size=14, weight="bold"),
                     text_color=c["accent"]).grid(row=0, column=0, sticky="w", padx=10, pady=(8, 2))

        # Big life cards: Capturado / Optimizado, same width always (uniform + equal weight)
        cards = ctk.CTkFrame(parent, fg_color="transparent")
        cards.grid(row=1, column=0, sticky="ew", padx=8, pady=1)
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
        parent.grid_rowconfigure(5, weight=1)
        self._set_stats_text(STR["stats_empty"])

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
            try:
                self.ppk2.disconnect()
            finally:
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
            self._set_status(f"Salida DUT ON ({self.vout_var.get()} V)")
        except Exception as e:
            messagebox.showerror("Salida DUT", str(e))

    def _output_off(self):
        self._clear_status()
        if not self._ensure_connected():
            return
        try:
            self.ppk2.toggle_dut_power(False)
            self._set_status("Salida DUT OFF")
        except Exception as e:
            messagebox.showerror("Salida DUT", str(e))

    # ---------------- SOC chart -----------------
    def _on_profile_change(self):
        self._clear_status()
        self._update_soc_chart()
        self._recalc_if_captured()

    def _on_battery_setting_changed(self):
        self._update_soc_chart()
        self._recalc_if_captured()

    def _recalc_if_captured(self):
        if self.active_result is not None or self.sleep_result is not None:
            self._recalc_captured()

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
            self.soc_plot.plot_line(profile.soc, profile.ocv, color=self.colors["accent"], linewidth=1.0)
            # mark cutoff point: find y at soc_state
            y = None
            for i in range(len(profile.ocv) - 1):
                if float(profile.ocv[i]) < float(cutoff):
                    y = profile.ocv[i]
            if y is not None:
                self.soc_plot.plot_marker(soc_state, y, color=self.colors["danger"], size=35)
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
            self._set_status(f"Salida DUT ON ({self.vout_var.get()} V) para captura")

    def _start_capture(self, kind: str):
        if self._busy:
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
            cfg = CaptureConfig(
                mode=mode,
                duration_s=duration,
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

    def _handle_msg(self, msg: dict):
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
                "trigger_ma": self._float(self.trigger_ma_var.get(), 1.0),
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
            if "dut_cutoff_v" in b:
                self.cutoff_var.set(str(b["dut_cutoff_v"]))
            if "source_voltage_v" in b:
                self.vout_var.set(str(b["source_voltage_v"]))
        cs = data.get("capture_settings", {})
        if cs:
            if "active_duration_s" in cs:
                self.active_dur_var.set(str(cs["active_duration_s"]))
            if "sleep_duration_s" in cs:
                self.sleep_dur_var.set(str(cs["sleep_duration_s"]))
            if "trigger_mode" in cs:
                self.use_trigger_var.set(bool(cs["trigger_mode"]))
            if "trigger_ma" in cs:
                self.trigger_ma_var.set(str(cs["trigger_ma"]))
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
        try:
            d1 = load_profile(p1)
            d2 = load_profile(p2)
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

    def _close_about_window(self):
        win = self._about_window
        self._about_window = None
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
        self._set_status("Reiniciado.")

    def _on_close(self):
        try:
            if self._status_after_id is not None:
                self.after_cancel(self._status_after_id)
        except Exception:
            pass
        try:
            self._close_compare_window()
            self._close_about_window()
            for h in self._info_hints:
                h.close()
        except Exception:
            pass
        try:
            if self.capture_thread and self.capture_thread.is_alive():
                self.capture_thread.stop()
                self.capture_thread.join(timeout=1.0)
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
