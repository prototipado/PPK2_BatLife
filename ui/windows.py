"""Non-modal top-level windows: profile comparison and About dialog."""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

import customtkinter as ctk

from core.formatting import DASH, FIELD_FORMATS, fmt_num, parse_num

from .theme import STR


def _center_over(win, master, width: int, height: int, min_top: int = 0):
    try:
        master.update_idletasks()
        mx, my = master.winfo_rootx(), master.winfo_rooty()
        mw, mh = master.winfo_width(), master.winfo_height()
        sw, sh = master.winfo_screenwidth(), master.winfo_screenheight()
        x = mx + max(0, (mw - width) // 2)
        y = my + max(0, (mh - height) // 2)
        x = max(0, min(x, max(0, sw - width)))
        y = max(min_top, min(y, max(min_top, sh - height - 60)))
    except Exception:
        x, y = 80, 80
    win.geometry(f"{int(width)}x{int(height)}+{int(x)}+{int(y)}")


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
    )
    LIFE_KEYS = ("life_h", "life_d")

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
        self.minsize(760, 420)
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
        _center_over(self, master, 840, 470)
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
            a_ok = a is not None and a > 0
            b_ok = b is not None and b > 0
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
        ctk.CTkLabel(body, text=f"BattLab PPK2  ·  v{version}",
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
