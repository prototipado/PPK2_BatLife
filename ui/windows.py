"""Non-modal top-level windows: profile comparison and About dialog."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from tkinter import filedialog, messagebox

import customtkinter as ctk

from core.formatting import DASH, FIELD_FORMATS, fmt_num, parse_num
from core.sweep import SweepResult, export_ramp_trace_csv, export_sweep_csv, save_sweep

from .plots import MplPlot
from .theme import STR


def _center_over(win, master, width: int, height: int, min_top: int = 0):
    x, y = 80, 80
    try:
        master.update_idletasks()
        try:
            scale = float(ctk.ScalingTracker.get_widget_scaling(win))
        except Exception:
            scale = 1.0
        w = int(round(width * scale))
        h = int(round(height * scale))
        mx, my = master.winfo_rootx(), master.winfo_rooty()
        mw, mh = master.winfo_width(), master.winfo_height()
        sw, sh = master.winfo_screenwidth(), master.winfo_screenheight()
        x = mx + max(0, (mw - w) // 2)
        y = my + max(0, (mh - h) // 2)
        x = max(0, min(x, max(0, sw - w)))
        y = max(min_top, min(y, max(min_top, sh - h - 60)))
    except Exception:
        pass
    win.geometry(f"{int(width)}x{int(height)}+{int(x)}+{int(y)}")

    def _clamp_after_map():
        # Window decorations and customtkinter's delayed scaling can make the
        # real client bottom larger than the estimate above.
        try:
            max_bottom = win.winfo_screenheight() - 60
            bottom = win.winfo_rooty() + win.winfo_height()
            if bottom > max_bottom:
                new_y = max(min_top, y - (bottom - max_bottom))
                win.geometry(f"{int(width)}x{int(height)}+{int(x)}+{int(new_y)}")
        except Exception:
            pass

    try:
        win.after(0, _clamp_after_map)
    except Exception:
        pass


def _primary_btn(colors: dict) -> dict:
    return dict(fg_color=colors["primary"], hover_color=colors["primary_hover"],
                text_color=colors["on_primary"])


def _seg_kwargs(colors: dict) -> dict:
    return dict(
        selected_color=colors["seg_selected"],
        selected_hover_color=colors["seg_selected_hover"],
        unselected_color=colors["seg_unselected"],
        unselected_hover_color=colors["seg_unselected_hover"],
        text_color=colors["seg_text"],
        text_color_disabled=colors["muted"],
    )


class CompareWindow(ctk.CTkToplevel):
    """Compare two profiles side by side (Capturado / Optimizado).

    Columns: Campo | Perfil A | Perfil B | Δ (absoluto y %).
    Green delta when the battery life improves in B, red when it gets worse.
    """

    ROWS: Tuple[Tuple[str, str, str], ...] = (
        ("active_ma", "I activa (mA)", "mA"),
        ("active_s", "t activa (s)", "s"),
        ("sleep_ma", "I sleep (mA)", "mA"),
        ("sleep_s", "t sleep (s)", "s"),
        ("avg_ma", "I promedio (mA)", "mA"),
        ("life_h", "Vida (h)", "h"),
        ("life_d", "Vida (días)", "d"),
        ("sweep_life_h", STR["compare_sweep_life_h"], "h"),
        ("sweep_simple_h", STR["compare_sweep_simple_h"], "h"),
        ("sweep_diff", STR["compare_sweep_diff"], "%"),
        ("sweep_brownout", STR["compare_sweep_brownout"], "mV"),
    )
    LIFE_KEYS = ("life_h", "life_d", "sweep_life_h")
    NEGATIVE_KEYS = ("sweep_diff",)

    def __init__(self, master, colors: dict, data_a: dict, data_b: dict,
                 name_a: str = "Perfil A", name_b: str = "Perfil B"):
        super().__init__(master)
        self.colors = colors
        self.data_a: Dict[str, Any] = data_a or {}
        self.data_b: Dict[str, Any] = data_b or {}
        self.name_a = name_a
        self.name_b = name_b
        self._closed = False

        self.title("Comparar perfiles")
        self.configure(fg_color=colors["bg"])
        self.resizable(True, True)
        self.minsize(760, 500)
        try:
            self.transient(master)
        except Exception:
            pass
        self.protocol("WM_DELETE_WINDOW", self.close)

        # Top bar: profile names + Capturado/Optimizado selector
        top = ctk.CTkFrame(self, fg_color=colors["panel"], corner_radius=8)
        top.pack(fill="x", padx=12, pady=(12, 8))
        top.grid_columnconfigure(0, weight=1)
        names = ctk.CTkFrame(top, fg_color="transparent")
        names.grid(row=0, column=0, sticky="w", padx=12, pady=8)
        ctk.CTkLabel(names, text=f"Perfil A: {name_a}", font=ctk.CTkFont(size=12, weight="bold"),
                     text_color=colors["text"]).pack(side="left")
        ctk.CTkLabel(names, text="   vs   ", font=ctk.CTkFont(size=12),
                     text_color=colors["muted"]).pack(side="left")
        ctk.CTkLabel(names, text=f"Perfil B: {name_b}", font=ctk.CTkFont(size=12, weight="bold"),
                     text_color=colors["text"]).pack(side="left")

        sel_box = ctk.CTkFrame(top, fg_color="transparent")
        sel_box.grid(row=0, column=1, sticky="e", padx=12, pady=6)
        ctk.CTkLabel(sel_box, text="Comparar:", text_color=colors["muted"],
                     font=ctk.CTkFont(size=12)).pack(side="left", padx=(0, 6))
        self.selected_var = ctk.StringVar(value="Optimizado")
        self.seg = ctk.CTkSegmentedButton(
            sel_box, values=["Capturado", "Optimizado"], variable=self.selected_var,
            command=lambda _v: self._refresh(), font=ctk.CTkFont(size=12),
            height=26, **_seg_kwargs(colors),
        )
        self.seg.pack(side="left")

        # Table
        table_wrap = ctk.CTkFrame(self, fg_color=colors["panel"], corner_radius=8)
        table_wrap.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        self.table = ctk.CTkFrame(table_wrap, fg_color="transparent")
        self.table.pack(fill="both", expand=True, padx=10, pady=(8, 8))
        t = self.table
        t.grid_columnconfigure(0, weight=0, minsize=150)
        t.grid_columnconfigure(1, weight=1, uniform="cmp")
        t.grid_columnconfigure(2, weight=1, uniform="cmp")
        t.grid_columnconfigure(3, weight=2, uniform="cmpd")

        hfont = ctk.CTkFont(size=12, weight="bold")
        headers = [
            (STR["tbl_field"], "w"),
            ("Perfil A", "center"),
            ("Perfil B", "center"),
            ("Δ (absoluto y %)", "center"),
        ]
        for col, (text, anchor) in enumerate(headers):
            ctk.CTkLabel(t, text=text, anchor=anchor, justify="center",
                         text_color=colors["muted"], font=hfont).grid(
                row=0, column=col, sticky="ew", padx=6, pady=(2, 6))
        sep = ctk.CTkFrame(t, height=1, fg_color=colors["border"])
        sep.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(0, 4))

        self._cells: Dict[str, Tuple[Any, Any, Any]] = {}
        cell_font = ctk.CTkFont(size=13)
        life_font = ctk.CTkFont(size=13, weight="bold")
        for i, (key, label, _unit) in enumerate(self.ROWS):
            r = i + 2
            is_life = key in self.LIFE_KEYS
            ctk.CTkLabel(t, text=label, anchor="w", text_color=colors["text"],
                         font=(life_font if is_life else cell_font)).grid(
                row=r, column=0, sticky="w", padx=6, pady=4)
            a_lbl = ctk.CTkLabel(t, text=DASH, anchor="center", text_color=colors["text"],
                                 font=cell_font)
            a_lbl.grid(row=r, column=1, sticky="ew", padx=6, pady=4)
            b_lbl = ctk.CTkLabel(t, text=DASH, anchor="center", text_color=colors["text"],
                                 font=cell_font)
            b_lbl.grid(row=r, column=2, sticky="ew", padx=6, pady=4)
            d_lbl = ctk.CTkLabel(t, text=DASH, anchor="center", text_color=colors["muted"],
                                 font=(life_font if is_life else cell_font))
            d_lbl.grid(row=r, column=3, sticky="ew", padx=6, pady=4)
            self._cells[key] = (a_lbl, b_lbl, d_lbl)

        # Footer: legend + close
        foot = ctk.CTkFrame(self, fg_color="transparent")
        foot.pack(fill="x", padx=14, pady=(0, 12))
        ctk.CTkLabel(
            foot,
            text="Δ verde: la vida mejora en Perfil B  ·  Δ rojo: empeora",
            text_color=colors["muted"], font=ctk.CTkFont(size=11),
        ).pack(side="left")
        ctk.CTkButton(foot, text="Cerrar", width=96, height=28, command=self.close,
                      **_primary_btn(colors)).pack(side="right")

        self._refresh()
        _center_over(self, master, 840, 580)
        try:
            self.lift()
        except Exception:
            pass

    def _refresh(self):
        source = "captured" if self.selected_var.get() == "Capturado" else "optimized"
        ca = self.data_a.get(source, {}) or {}
        cb = self.data_b.get(source, {}) or {}
        c = self.colors
        for key, _label, unit in self.ROWS:
            a_lbl, b_lbl, d_lbl = self._cells[key]
            a = parse_num(ca.get(key))
            b = parse_num(cb.get(key))
            allow_negative = key in self.NEGATIVE_KEYS
            a_ok = a is not None and (a > 0 or (allow_negative and a != 0))
            b_ok = b is not None and (b > 0 or (allow_negative and b != 0))
            a_lbl.configure(text=fmt_num(key, a) if a_ok else DASH)
            b_lbl.configure(text=fmt_num(key, b) if b_ok else DASH)
            if not (a_ok and b_ok):
                d_lbl.configure(text=DASH, text_color=c["muted"])
                continue
            dec = len(FIELD_FORMATS.get(key, ".2f").split(".")[1])
            dabs = b - a
            dpct = (dabs / a) * 100.0 if a != 0 else None
            abs_txt = f"{dabs:+.{dec}f} {unit}".strip()
            pct_txt = f"{dpct:+.2f} %" if dpct is not None else f"{DASH}"
            txt = f"{abs_txt}  ·  {pct_txt}"
            if key in self.LIFE_KEYS:
                if dabs > 1e-9:
                    color = c["accent2"]
                elif dabs < -1e-9:
                    color = c["danger"]
                else:
                    color = c["muted"]
            else:
                color = c["text"]
            d_lbl.configure(text=txt, text_color=color)

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self.destroy()
        except Exception:
            pass


class AboutWindow(ctk.CTkToplevel):
    """About dialog with a single title (window title bar only)."""

    def __init__(self, master, colors: dict, version: str, user_data_dir: str):
        super().__init__(master)
        self.colors = colors
        self._closed = False
        self.title(STR["about_title"])
        self.configure(fg_color=colors["panel"])
        self.resizable(False, False)
        try:
            self.transient(master)
        except Exception:
            pass
        self.protocol("WM_DELETE_WINDOW", self.close)

        width = 600
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=20, pady=(16, 6))
        ctk.CTkLabel(body, text=f"Battlab PPK2  ·  v{version}",
                     font=ctk.CTkFont(size=16, weight="bold"),
                     text_color=colors["accent"]).pack(anchor="w")
        for para in STR["about_text"].split("\n\n"):
            ctk.CTkLabel(body, text=para, justify="left", anchor="w", wraplength=width - 44,
                         text_color=colors["text"], font=ctk.CTkFont(size=12)).pack(
                anchor="w", pady=(10, 0))
        ctk.CTkLabel(body, text=f"Datos de usuario: {user_data_dir}", justify="left", anchor="w",
                     wraplength=width - 44, text_color=colors["muted"],
                     font=ctk.CTkFont(size=11)).pack(anchor="w", pady=(12, 0))
        ctk.CTkButton(self, text="Cerrar", width=100, height=28, command=self.close,
                      **_primary_btn(colors)).pack(anchor="e", padx=20, pady=(4, 14))

        self.update_idletasks()
        height = max(260, int(self.winfo_reqheight()))
        _center_over(self, master, width, height)
        try:
            self.lift()
        except Exception:
            pass

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self.destroy()
        except Exception:
            pass


class HelpWindow(ctk.CTkToplevel):
    """In-app guide to the measurement workflow, sweep modes and equations."""

    def __init__(self, master, colors: dict):
        super().__init__(master)
        self.colors = colors
        self._closed = False
        self.title(STR["help_title"])
        self.configure(fg_color=colors["bg"])
        self.resizable(True, True)
        self.minsize(900, 620)
        try:
            self.transient(master)
        except Exception:
            pass
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        ctk.CTkLabel(self, text=STR["help_title"],
                     font=ctk.CTkFont(size=19, weight="bold"),
                     text_color=colors["accent"]).grid(
            row=0, column=0, sticky="w", padx=18, pady=(12, 0))
        ctk.CTkLabel(self, text=STR["help_subtitle"],
                     font=ctk.CTkFont(size=12),
                     text_color=colors["muted"]).grid(
            row=1, column=0, sticky="w", padx=18, pady=(0, 6))
        self.tabs = ctk.CTkTabview(self, fg_color=colors["panel"])
        self.tabs.grid(row=2, column=0, sticky="nsew", padx=12, pady=4)
        tab_specs = (
            (STR["help_tab_guide"], "help_guide_blocks"),
            (STR["help_tab_sweep"], "help_sweep_blocks"),
            (STR["help_tab_formulas"], "help_formulas_blocks"),
            (STR["help_tab_trouble"], "help_trouble_blocks"),
            (STR["help_tab_glossary"], "help_glossary_blocks"),
        )
        for name, key in tab_specs:
            self.tabs.add(name)
            self._build_blocks_tab(self.tabs.tab(name), STR[key])

        ctk.CTkButton(self, text=STR["close"], width=100, height=28,
                      command=self.close, **_primary_btn(colors)).grid(
            row=3, column=0, sticky="e", padx=16, pady=(4, 12))
        _center_over(self, master, 1160, 790)
        try:
            self.lift()
        except Exception:
            pass

    def _scroll_page(self, parent):
        parent.grid_columnconfigure(0, weight=1)
        frame = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        frame.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
        parent.grid_rowconfigure(0, weight=1)
        frame.grid_columnconfigure(0, weight=1)
        return frame

    def _block(self, parent, title: str, body: str):
        frame = ctk.CTkFrame(parent, fg_color=self.colors["panel_alt"], corner_radius=7)
        frame.pack(fill="x", padx=6, pady=5)
        ctk.CTkLabel(frame, text=title, text_color=self.colors["accent"],
                     font=ctk.CTkFont(size=14, weight="bold"), anchor="w").pack(
            fill="x", padx=12, pady=(9, 3))
        ctk.CTkLabel(frame, text=body, text_color=self.colors["text"],
                     font=ctk.CTkFont(size=12), justify="left", anchor="w",
                     wraplength=1040).pack(fill="x", padx=12, pady=(0, 10))

    def _build_blocks_tab(self, parent, blocks):
        page = self._scroll_page(parent)
        for title, body in blocks:
            self._block(page, title, body)

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self.destroy()
        except Exception:
            pass


class SweepResultWindow(ctk.CTkToplevel):
    """Graphs, table and summary for one discharge sweep."""

    def __init__(self, master, colors: dict, result: SweepResult, on_send=None):
        super().__init__(master)
        self.colors = colors
        self.result = result
        self.on_send = on_send
        self._closed = False

        self.title(STR["sweep_window_title"])
        self.configure(fg_color=colors["bg"])
        self.resizable(True, True)
        try:
            self.transient(master)
        except Exception:
            pass
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=3)
        self.grid_rowconfigure(1, weight=2)
        self.grid_rowconfigure(2, weight=0)

        plots = ctk.CTkFrame(self, fg_color="transparent")
        plots.grid(row=0, column=0, sticky="nsew", padx=10, pady=(10, 4))
        plots.grid_columnconfigure((0, 1), weight=1, uniform="sweepplots")
        plots.grid_rowconfigure(1, weight=1)

        iv_frame = ctk.CTkFrame(plots, fg_color=colors["panel"], corner_radius=8)
        iv_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        iv_frame.grid_rowconfigure(1, weight=1)
        iv_frame.grid_columnconfigure(0, weight=1)
        iv_title = "Corriente vs V" if result.mode == "ramp" else STR["sweep_chart_iv"]
        ctk.CTkLabel(iv_frame, text=iv_title, font=ctk.CTkFont(weight="bold"),
                     text_color=colors["text"]).grid(row=0, column=0, sticky="w", padx=8, pady=3)
        self.iv_plot = MplPlot(iv_frame, title="", xlabel="V", ylabel="Corriente (mA)",
                               colors=colors, figsize=(5.2, 2.8), save_name="barrido_iv")
        self.iv_plot.widget.grid(row=1, column=0, sticky="nsew", padx=6)
        self.iv_plot.get_toolbar().grid(row=2, column=0, sticky="w", padx=6, pady=(2, 4))
        iv_note = (
            "La curva muestra la corriente medida después de estabilizar cada voltaje."
            if result.mode == "ramp" else
            "I prom pondera I activa y reposo con los tiempos configurados."
        )
        ctk.CTkLabel(
            iv_frame,
            text=iv_note + ("" if result.mode == "ramp" else
                            " Los puntos rojos señalan alertas detectadas."),
            text_color=colors["muted"], justify="left", anchor="w", wraplength=540,
            font=ctk.CTkFont(size=9),
        ).grid(row=3, column=0, sticky="ew", padx=8, pady=(0, 5))

        life_frame = ctk.CTkFrame(plots, fg_color=colors["panel"], corner_radius=8)
        life_frame.grid(row=0, column=1, sticky="nsew", padx=(4, 0))
        life_frame.grid_rowconfigure(1, weight=1)
        life_frame.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(life_frame, text=STR["sweep_chart_life"], font=ctk.CTkFont(weight="bold"),
                     text_color=colors["text"]).grid(row=0, column=0, sticky="w", padx=8, pady=3)
        self.life_plot = MplPlot(life_frame, title="", xlabel="SOC (%)", ylabel="Horas",
                                 colors=colors, figsize=(5.2, 2.8), save_name="barrido_vida")
        self.life_plot.widget.grid(row=1, column=0, sticky="nsew", padx=6)
        self.life_plot.get_toolbar().grid(row=2, column=0, sticky="w", padx=6, pady=(2, 4))
        ctk.CTkLabel(
            life_frame,
            text="Suma las horas estimadas al descargar entre puntos SOC. El marcador señala el último SOC medido; pocos puntos indican que se cubrió poco rango.",
            text_color=colors["muted"], justify="left", anchor="w", wraplength=540,
            font=ctk.CTkFont(size=9),
        ).grid(row=3, column=0, sticky="ew", padx=8, pady=(0, 5))

        # Table
        table_wrap = ctk.CTkFrame(self, fg_color=colors["panel"], corner_radius=8)
        table_wrap.grid(row=1, column=0, sticky="nsew", padx=10, pady=4)
        table_wrap.grid_columnconfigure(0, weight=1)
        table_wrap.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(table_wrap, text=STR["sweep_summary"], font=ctk.CTkFont(weight="bold"),
                     text_color=colors["accent"]).grid(row=0, column=0, sticky="w", padx=10, pady=(5, 2))
        is_ramp = result.mode == "ramp"
        headers = (STR["tbl_soc"], STR["tbl_voltage"],
                   "I medida (mA)" if is_ramp else STR["tbl_i_avg"])
        if not is_ramp:
            headers += (STR["tbl_i_active"], STR["tbl_i_sleep"])
        headers += (STR["tbl_segment_h"], STR["tbl_cum_h"], STR["tbl_anomaly"])
        header_frame = ctk.CTkScrollableFrame(table_wrap, fg_color="transparent", height=150)
        header_frame.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        for col in range(len(headers)):
            header_frame.grid_columnconfigure(col, weight=2 if col == len(headers) - 1 else 1)
        hfont = ctk.CTkFont(size=11, weight="bold")
        for col, text in enumerate(headers):
            ctk.CTkLabel(header_frame, text=text, text_color=colors["muted"],
                         font=hfont, anchor="w").grid(row=0, column=col, sticky="ew", padx=4, pady=2)
        for i, point in enumerate(result.points):
            row = i + 1
            values = (
                f"{point.soc_percent:.1f}",
                f"{point.voltage_mv}",
                fmt_num("avg_ma", point.i_avg_ma),
            )
            if not is_ramp:
                values += (fmt_num("avg_ma", point.i_active_ma),
                           fmt_num("avg_ma", point.i_sleep_ma))
            values += (
                fmt_num("life_h", point.segment_hours),
                fmt_num("life_h", point.cumulative_hours),
                ", ".join(point.anomalies) or "-",
            )
            for col, text in enumerate(values):
                color = colors["danger"] if col == len(headers) - 1 and point.anomalies else colors["text"]
                ctk.CTkLabel(header_frame, text=text, text_color=color, anchor="w",
                             font=ctk.CTkFont(size=11)).grid(row=row, column=col, sticky="ew",
                                                             padx=4, pady=1)

        # Summary + actions
        bottom = ctk.CTkFrame(self, fg_color="transparent")
        bottom.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 10))
        bottom.grid_columnconfigure(0, weight=1)
        lines = [
            f"{STR['sweep_life_h']}: {fmt_num('life_h', result.life_hours)}   "
            f"{STR['sweep_life_d']}: {fmt_num('life_d', result.life_days)}",
            f"{STR['sweep_simple_h']}: {fmt_num('life_h', result.simple_life_hours)}   "
            f"{STR['sweep_diff']}: {result.difference_percent:+.2f} %",
            f"{STR['tbl_eff_mah']}: {fmt_num('eff_mah', result.effective_capacity_mah)}   "
            f"I_ref: {fmt_num('avg_ma', result.i_ref_ma)} mA",
            ("I prom = promedio temporal observado en la rampa."
             if result.mode == "ramp" else
             (f"I prom ponderada con {result.config.active_capture_s:g} s activa + "
              f"{result.config.real_sleep_period_s:g} s sleep.")),
        ]
        if result.anomalies:
            seen = []
            for anomaly in result.anomalies:
                text = (f"{anomaly.voltage_mv / 1000.0:.3f} V · {anomaly.kind}"
                        + (f" · {anomaly.detail}" if anomaly.detail else ""))
                if text not in seen:
                    seen.append(text)
            lines.append(f"{STR['sweep_anomaly_list']}: " + " | ".join(seen[:6]))
        if result.warnings:
            lines.append(f"{STR['warnings']}: " + " | ".join(result.warnings[:4]))
        ctk.CTkLabel(bottom, text="\n".join(lines), justify="left", anchor="w",
                     text_color=colors["text"], font=ctk.CTkFont(size=11)).grid(
            row=0, column=0, sticky="w")

        actions = ctk.CTkFrame(bottom, fg_color="transparent")
        actions.grid(row=0, column=1, sticky="e")
        ctk.CTkButton(actions, text=STR["save_json"], height=26, command=self._save_json,
                      **_primary_btn(colors)).grid(row=0, column=0, padx=3)
        ctk.CTkButton(actions, text=STR["save_csv"], height=26, command=self._save_csv,
                      **_primary_btn(colors)).grid(row=0, column=1, padx=3)
        col = 2
        if result.trace:
            ctk.CTkButton(actions, text=STR["save_curve_csv"], height=26,
                          command=self._save_curve_csv,
                          **_primary_btn(colors)).grid(row=0, column=col, padx=3)
            col += 1
        ctk.CTkButton(actions, text=STR["optimize"], height=26, command=self._send,
                      **_primary_btn(colors)).grid(row=0, column=col, padx=3)
        ctk.CTkButton(actions, text=STR["cancel"], height=26, command=self.close,
                      **_primary_btn(colors)).grid(row=0, column=col + 1, padx=3)

        self._draw_plots()
        _center_over(self, master, 1180, 760)
        try:
            self.lift()
        except Exception:
            pass

    def _draw_plots(self):
        result = self.result
        points = list(result.points)
        xs = [p.voltage_mv / 1000.0 for p in points]
        ys = [p.i_avg_ma for p in points]
        self.iv_plot.clear()
        if result.trace:
            step = max(1, len(result.trace) // 4000)
            sampled = result.trace[::step]
            tx = [r[1] / 1000.0 for r in sampled]
            ty = [r[2] for r in sampled]
            self.iv_plot.plot_line(tx, ty, color=self.colors["muted"], linewidth=0.9,
                                   label=STR["sweep_curve_label"])
        if xs:
            self.iv_plot.plot_line(xs, ys, color=self.colors["accent"], linewidth=1.4,
                                   label="I medida por tramo" if result.mode == "ramp" else "I promedio ponderada")
            if result.mode != "ramp":
                self.iv_plot.plot_line(
                    xs, [p.i_active_ma for p in points], color=self.colors["accent2"],
                    linewidth=1.1, label="I activa",
                )
                self.iv_plot.plot_line(
                    xs, [p.i_sleep_ma for p in points], color=self.colors["warn"],
                    linewidth=1.1, label="I sleep",
                )
            if result.anomalies and result.mode != "ramp":
                ax, ay = [], []
                for anomaly in result.anomalies:
                    nearest = min(points, key=lambda p: abs(p.voltage_mv - anomaly.voltage_mv))
                    ax.append(anomaly.voltage_mv / 1000.0)
                    ay.append(nearest.i_sleep_ma if anomaly.kind == "sleep_level"
                              else nearest.i_active_ma)
                self.iv_plot.plot_points(ax, ay, color=self.colors["danger"], size=38,
                                         label="Alerta detectada")
            legend = self.iv_plot.ax.legend(
                loc="best", fontsize=7, facecolor=self.colors["panel"],
                edgecolor=self.colors["grid"], labelcolor=self.colors["plot_fg"],
            )
            legend.get_frame().set_alpha(0.9)
        self.iv_plot.draw()

        self.life_plot.clear()
        if points:
            socs = [p.soc_percent for p in points]
            hours = [p.cumulative_hours for p in points]
            self.life_plot.plot_line(socs, hours, color=self.colors["accent2"], linewidth=1.4,
                                     label="Vida acumulada estimada")
            self.life_plot.plot_points([socs[-1]], [hours[-1]],
                                       color=self.colors["accent"], size=26,
                                       label="Último SOC medido")
            legend = self.life_plot.ax.legend(
                loc="best", fontsize=7, facecolor=self.colors["panel"],
                edgecolor=self.colors["grid"], labelcolor=self.colors["plot_fg"],
            )
            legend.get_frame().set_alpha(0.9)
        self.life_plot.draw()

    def _save_json(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".json", filetypes=[("JSON", "*.json")],
            initialfile="barrido_descarga.json")
        if not path:
            return
        try:
            save_sweep(path, self.result)
        except Exception as e:
            messagebox.showerror(STR["save_json"], str(e))

    def _save_csv(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".csv", filetypes=[("CSV", "*.csv")],
            initialfile="barrido_descarga.csv")
        if not path:
            return
        try:
            export_sweep_csv(path, self.result)
            if self.result.trace:
                p = Path(path)
                curve_path = p.with_name(f"{p.stem}_curva{p.suffix}")
                export_ramp_trace_csv(curve_path, self.result)
                messagebox.showinfo(
                    STR["save_csv"],
                    f"Resumen guardado en:\n{p}\n\nCurva completa ({len(self.result.trace)} puntos) guardada en:\n{curve_path}",
                )
        except Exception as e:
            messagebox.showerror(STR["save_csv"], str(e))

    def _save_curve_csv(self):
        if not self.result.trace:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv", filetypes=[("CSV", "*.csv")],
            initialfile="barrido_descarga_curva.csv")
        if not path:
            return
        try:
            export_ramp_trace_csv(path, self.result)
        except Exception as e:
            messagebox.showerror(STR["save_curve_csv"], str(e))

    def _send(self):
        if self.on_send is not None:
            self.on_send(self.result)

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self.destroy()
        except Exception:
            pass


class BrownoutConfirmDialog(ctk.CTkToplevel):
    """Non-blocking confirmation with the exact brownout warning text."""

    def __init__(self, master, colors: dict, on_confirm=None, on_cancel=None, extra: str = ""):
        super().__init__(master)
        self.colors = colors
        self.on_confirm = on_confirm
        self.on_cancel = on_cancel
        self.confirmed = False
        self._closed = False
        self.title(STR["brownout_title"])
        self.configure(fg_color=colors["panel"])
        self.resizable(False, False)
        try:
            self.transient(master)
        except Exception:
            pass
        self.protocol("WM_DELETE_WINDOW", self.cancel)

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=18, pady=(16, 8))
        ctk.CTkLabel(body, text=STR["brownout_warning"], wraplength=500, justify="left",
                     anchor="w", text_color=colors["warn"],
                     font=ctk.CTkFont(size=12, weight="bold")).pack(fill="x", anchor="w")
        if extra:
            ctk.CTkLabel(body, text=extra, wraplength=500, justify="left", anchor="w",
                         text_color=colors["text"], font=ctk.CTkFont(size=11)).pack(
                fill="x", anchor="w", pady=(10, 0))
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=18, pady=(4, 14))
        ctk.CTkButton(btns, text=STR["cancel"], width=110, command=self.cancel,
                      **_primary_btn(colors)).pack(side="right", padx=5)
        ctk.CTkButton(btns, text=STR["brownout_continue"], width=110, command=self.confirm,
                      **_primary_btn(colors)).pack(side="right")

        self.update_idletasks()
        _center_over(self, master, 560, 210)
        try:
            self.lift()
        except Exception:
            pass

    def confirm(self):
        if self._closed:
            return
        self.confirmed = True
        self._closed = True
        try:
            self.destroy()
        except Exception:
            pass
        if self.on_confirm is not None:
            self.on_confirm()

    def cancel(self):
        if self._closed:
            return
        self.confirmed = False
        self._closed = True
        try:
            self.destroy()
        except Exception:
            pass
        if self.on_cancel is not None:
            self.on_cancel()
