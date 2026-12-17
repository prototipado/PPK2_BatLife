"""Non-modal top-level windows: profile comparison and About dialog."""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple
from tkinter import filedialog, messagebox

import customtkinter as ctk

from core.formatting import DASH, FIELD_FORMATS, fmt_num, parse_num
from core.sweep import SweepResult, export_sweep_csv, save_sweep

from .plots import MplPlot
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


class HelpWindow(ctk.CTkToplevel):
    """In-app guide to the measurement workflow, sweep modes and equations."""

    def __init__(self, master, colors: dict):
        super().__init__(master)
        self.colors = colors
        self._closed = False
        self.title("Ayuda de BattLab PPK2")
        self.configure(fg_color=colors["bg"])
        self.resizable(True, True)
        self.minsize(900, 620)
        try:
            self.transient(master)
        except Exception:
            pass
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(self, text="Ayuda de BattLab PPK2",
                     font=ctk.CTkFont(size=19, weight="bold"),
                     text_color=colors["accent"]).grid(
            row=0, column=0, sticky="w", padx=18, pady=(12, 4))
        self.tabs = ctk.CTkTabview(self, fg_color=colors["panel"])
        self.tabs.grid(row=1, column=0, sticky="nsew", padx=12, pady=6)
        for name in ("Secciones", "Barrido", "Fórmulas", "Efectos de opciones"):
            self.tabs.add(name)
        self._build_sections_tab(self.tabs.tab("Secciones"))
        self._build_sweep_tab(self.tabs.tab("Barrido"))
        self._build_formulas_tab(self.tabs.tab("Fórmulas"))
        self._build_effects_tab(self.tabs.tab("Efectos de opciones"))

        ctk.CTkButton(self, text="Cerrar", width=100, height=28,
                      command=self.close, **_primary_btn(colors)).grid(
            row=2, column=0, sticky="e", padx=16, pady=(2, 12))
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
        frame.pack(fill="x", padx=4, pady=4)
        ctk.CTkLabel(frame, text=title, text_color=self.colors["accent"],
                     font=ctk.CTkFont(size=13, weight="bold"), anchor="w").pack(
            fill="x", padx=10, pady=(8, 2))
        ctk.CTkLabel(frame, text=body, text_color=self.colors["text"],
                     font=ctk.CTkFont(size=11), justify="left", anchor="w",
                     wraplength=1000).pack(fill="x", padx=10, pady=(0, 9))

    def _build_sections_tab(self, parent):
        page = self._scroll_page(parent)
        self._block(page, "Barra superior y conexión",
                    "El indicador muestra si el PPK2 está conectado. Refrescar busca puertos; Conectar abre el puerto seleccionado. Source hace que el PPK2 alimente el DUT y mida su consumo; Ampere se usa para medir una fuente externa. El terminal TX/RX muestra comandos y datos seriales para diagnosticar la comunicación.")
        self._block(page, "Batería y perfil SOC/OCV",
                    "Selecciona el perfil CSV de la química que quieres representar. Capacidad nominal, número de celdas en serie/paralelo y voltaje de corte definen la capacidad disponible y el rango de trabajo. La curva SOC/OCV muestra el voltaje de circuito abierto del perfil; durante un barrido también puede mostrar el voltaje programado en el PPK2.")
        self._block(page, "Salida y capturas",
                    "Configura el voltaje y enciende la salida antes de medir. Captura activa registra el consumo en el estado activo del DUT; Captura sleep registra su estado de bajo consumo. Las gráficas muestran corriente contra tiempo y las estadísticas resumen promedio, mínimo y máximo. Aísla UART, USB o debugger si ofrecen un camino alternativo a tierra que evite el medidor.")
        self._block(page, "Optimizado y resultados",
                    "Optimizado permite cambiar corrientes y duraciones hipotéticas y recalcular una vida estimada. Los gráficos SOC/OCV y de consumo ayudan a comparar escenarios; el resultado es un cálculo basado en las mediciones y el perfil seleccionados, no una descarga física de una batería real.")
        self._block(page, "Ventana de resultado del barrido",
                    "I promedio, activa y sleep vs V compara las corrientes por nivel de voltaje. La vida acumulada vs SOC suma las horas estimadas al recorrer el perfil. La tabla contiene los valores usados en cada tramo; los puntos rojos señalan alertas del detector y no son muestras adicionales. Si la curva cubre poco SOC, habrá pocos puntos y la vida integrada representará solo ese intervalo.")

    def _build_sweep_tab(self, parent):
        page = self._scroll_page(parent)
        self._block(page, "Escalonado",
                    "Fija un voltaje en cada punto SOC, espera la estabilización y captura corriente activa y sleep. Es el modo más fácil de interpretar y comparar; tarda más porque mide cada punto por separado.")
        self._block(page, "Rápido",
                    "Usa capturas sleep más cortas para reducir el tiempo. La corriente promedio se pondera con el período de reposo real configurado; el cálculo no espera todo ese reposo. Puede perder eventos poco frecuentes.")
        self._block(page, "Rampa comprimida",
                    "Cambia el voltaje continuamente entre inicio y fin. La velocidad controla cuánto tarda el recorrido; no se detiene para estabilizar cada nivel. Agrupa las muestras observadas por SOC y calcula I promedio a partir de la corriente medida durante la rampa. Usa una velocidad baja si quieres más observaciones en cada zona.")
        self._block(page, "Puntos, distribución y tiempos de captura",
                    "Puntos define la resolución SOC de la curva; más puntos dan más detalle y aumentan el tiempo de Escalonado/Rápido. Uniforme reparte los puntos en SOC; Cerca del corte concentra resolución cerca del voltaje de corte. Duración activa y Captura sleep son los tiempos efectivamente medidos. Reposo real es el tiempo que representa el DUT para la ponderación de Escalonado/Rápido.")
        self._block(page, "Estabilización y caída por ESR",
                    "Espera fija pausa después de cambiar el voltaje. La estabilización automática mide variaciones y espera hasta cumplir la tolerancia o el máximo configurado. Criterio de caída por ESR elige corriente pico, promedio o ninguna para estimar la caída interna del perfil.")
        self._block(page, "Opciones de rampa",
                    "V inicio y V fin delimitan el recorrido. Velocidad se expresa en mV/s: 1 mV/s cambia 1 mV por segundo. Paso máx. no es el incremento real de tensión; es una referencia para la velocidad recomendada y el tamaño de lectura. Período evento activo se usa junto con ese paso para emitir el aviso de velocidad. Micro-pasos con stop/restart reinicia la medición al cambiar tensión y puede ayudar con ciertos dispositivos, pero aumenta la duración.")
        self._block(page, "Brownout y seguridad",
                    "Brownout reduce el voltaje por pasos para localizar una caída o reinicio del DUT. Paso determina cuánto baja cada vez; Pausa indica cuánto espera antes de comprobar; Caída relativa define la reducción de corriente que se toma como señal. Puede reiniciar el DUT o afectar escrituras: guarda el trabajo y úsalo solo si puedes tolerar el reinicio.")

    def _build_formulas_tab(self, parent):
        page = self._scroll_page(parent)
        self._block(page, "Corriente promedio para dos estados",
                    "Escalonado y Rápido ponderan las mediciones por duración: I_prom = (I_activa × t_activa + I_sleep × t_sleep) / (t_activa + t_sleep). Las duraciones deben representar el uso real del DUT. Rampa usa el promedio temporal de las muestras observadas en cada tramo de SOC.")
        self._block(page, "Voltaje bajo carga y ESR",
                    "Para una celda, V_carga ≈ OCV(SOC) − I_ref × ESR. I_ref se convierte de mA a A; para un pack se aplican celdas en serie y paralelo: V_pack ≈ N_serie × [OCV − (I_ref/1000) × ESR/N_paralelo]. Si eliges criterio Ninguno, no se aplica esta corrección.")
        self._block(page, "Capacidad efectiva",
                    "El perfil determina el SOC aproximado al que la OCV cruza el corte. La implementación conserva la regla discreta del perfil: C_efectiva ≈ C_nominal × (1 − SOC_corte/100) × N_paralelo. Es una aproximación basada en los puntos del CSV; la capacidad real depende de la celda, temperatura y carga.")
        self._block(page, "Vida simple e integrada",
                    "Método simple: t_horas = C_efectiva(mAh) / I_prom(mA). El barrido integrado suma intervalos: ΔQ_i = C_nominal × N_paralelo × ΔSOC/100; Δt_i = ΔQ_i/I_media; T = ΣΔt_i. I_media del intervalo es el promedio de la corriente en sus dos extremos. Días = horas/24.")
        self._block(page, "Qué representan las anomalías",
                    "Las alertas se infieren de la traza de corriente: cambios de duración, nivel sleep, picos o interrupciones compatibles con reinicios. Son indicios estadísticos para revisar, no una confirmación de que el DUT se haya reiniciado.")

    def _build_effects_tab(self, parent):
        parent.grid_columnconfigure((0, 1), weight=1, uniform="help-effects")
        parent.grid_rowconfigure(1, weight=1)
        controls = ctk.CTkFrame(parent, fg_color="transparent")
        controls.grid(row=0, column=0, columnspan=2, sticky="ew", padx=10, pady=6)
        controls.grid_columnconfigure((0, 1), weight=1)

        self.speed_label = ctk.CTkLabel(controls, text="Velocidad: 5 mV/s",
                                        text_color=self.colors["text"])
        self.speed_label.grid(row=0, column=0, sticky="w", padx=8)
        self.speed_slider = ctk.CTkSlider(
            controls, from_=1, to=25, number_of_steps=24,
            progress_color=self.colors["accent"])
        self.speed_slider.set(5)
        self.speed_slider.grid(row=1, column=0, sticky="ew", padx=8, pady=(1, 8))

        self.sleep_label = ctk.CTkLabel(controls, text="Reposo representado: 60 s",
                                        text_color=self.colors["text"])
        self.sleep_label.grid(row=0, column=1, sticky="w", padx=8)
        self.sleep_slider = ctk.CTkSlider(
            controls, from_=0, to=120, number_of_steps=24,
            progress_color=self.colors["accent2"])
        self.sleep_slider.set(60)
        self.sleep_slider.grid(row=1, column=1, sticky="ew", padx=8, pady=(1, 8))

        ramp_frame = ctk.CTkFrame(parent, fg_color=self.colors["panel_alt"], corner_radius=7)
        ramp_frame.grid(row=1, column=0, sticky="nsew", padx=(8, 4), pady=4)
        avg_frame = ctk.CTkFrame(parent, fg_color=self.colors["panel_alt"], corner_radius=7)
        avg_frame.grid(row=1, column=1, sticky="nsew", padx=(4, 8), pady=4)
        self.ramp_effect_plot = MplPlot(
            ramp_frame, title="Duración de una rampa de 1 V", xlabel="Velocidad (mV/s)",
            ylabel="Tiempo (min)", colors=self.colors, figsize=(5.0, 3.6),
            show_toolbar=False, save_name="ayuda_velocidad_rampa")
        self.ramp_effect_plot.widget.pack(fill="both", expand=True, padx=6, pady=6)
        self.average_effect_plot = MplPlot(
            avg_frame, title="Efecto del reposo en I promedio", xlabel="Reposo real (s)",
            ylabel="I promedio (mA)", colors=self.colors, figsize=(5.0, 3.6),
            show_toolbar=False, save_name="ayuda_corriente_ponderada")
        self.average_effect_plot.widget.pack(fill="both", expand=True, padx=6, pady=6)
        self.speed_slider.configure(command=self._update_effects)
        self.sleep_slider.configure(command=self._update_effects)

        ctk.CTkLabel(
            parent,
            text=("Ejemplo didáctico, no una medición: carga activa = 42 mA, sleep = 0,5 mA, "
                  "actividad = 1 s y rampa = 1 V. En Escalonado, más puntos aumenta el detalle "
                  "y el tiempo de captura; el reposo real afecta I promedio aunque se mida durante "
                  "menos segundos. En Rampa, bajar la velocidad alarga el recorrido y da más "
                  "tiempo de observación por zona."),
            text_color=self.colors["muted"], wraplength=1050, justify="left", anchor="w",
            font=ctk.CTkFont(size=10),
        ).grid(row=2, column=0, columnspan=2, sticky="ew", padx=12, pady=(4, 10))
        self._update_effects()

    def _update_effects(self, _value=None):
        speed = max(1.0, float(self.speed_slider.get()))
        sleep_s = max(0.0, float(self.sleep_slider.get()))
        active_ma, sleep_ma, active_s = 42.0, 0.5, 1.0
        speeds = list(range(1, 26))
        ramp_min = [1000.0 / (value * 60.0) for value in speeds]
        selected_min = 1000.0 / speed / 60.0
        self.speed_label.configure(
            text=f"Velocidad: {speed:g} mV/s · 1 V tarda {selected_min:.1f} min")
        self.ramp_effect_plot.clear()
        self.ramp_effect_plot.plot_line(speeds, ramp_min, color=self.colors["accent"],
                                        linewidth=1.5, label="Duración estimada")
        self.ramp_effect_plot.plot_points([speed], [selected_min],
                                          color=self.colors["danger"], size=35,
                                          label="Selección")
        self.ramp_effect_plot.ax.legend(
            loc="best", fontsize=7, facecolor=self.colors["panel"],
            edgecolor=self.colors["grid"], labelcolor=self.colors["plot_fg"])
        self.ramp_effect_plot.draw()

        avg_ma = (active_ma * active_s + sleep_ma * sleep_s) / (active_s + sleep_s)
        sleep_values = list(range(0, 121, 5))
        currents = [(active_ma * active_s + sleep_ma * t) / (active_s + t)
                    for t in sleep_values]
        self.sleep_label.configure(
            text=f"Reposo representado: {sleep_s:g} s · I prom = {avg_ma:.2f} mA")
        self.average_effect_plot.clear()
        self.average_effect_plot.plot_line(
            sleep_values, currents, color=self.colors["accent2"], linewidth=1.5,
            label="I prom ponderada")
        self.average_effect_plot.plot_points([sleep_s], [avg_ma],
                                             color=self.colors["danger"], size=35,
                                             label="Selección")
        self.average_effect_plot.ax.legend(
            loc="best", fontsize=7, facecolor=self.colors["panel"],
            edgecolor=self.colors["grid"], labelcolor=self.colors["plot_fg"])
        self.average_effect_plot.draw()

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
        ctk.CTkLabel(iv_frame, text=STR["sweep_chart_iv"], font=ctk.CTkFont(weight="bold"),
                     text_color=colors["text"]).grid(row=0, column=0, sticky="w", padx=8, pady=3)
        self.iv_plot = MplPlot(iv_frame, title="", xlabel="V", ylabel="Corriente (mA)",
                               colors=colors, figsize=(5.2, 2.8), save_name="barrido_iv")
        self.iv_plot.widget.grid(row=1, column=0, sticky="nsew", padx=6)
        self.iv_plot.get_toolbar().grid(row=2, column=0, sticky="w", padx=6, pady=(2, 4))
        iv_note = (
            "I prom es la media temporal observada durante la rampa."
            if result.mode == "ramp" else
            "I prom pondera I activa y reposo con los tiempos configurados."
        )
        ctk.CTkLabel(
            iv_frame,
            text=iv_note + " Los puntos rojos son alertas detectadas, no muestras adicionales.",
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
        headers = (STR["tbl_soc"], STR["tbl_voltage"], STR["tbl_i_avg"],
                   STR["tbl_i_active"], STR["tbl_i_sleep"],
                   STR["tbl_segment_h"], STR["tbl_cum_h"], STR["tbl_anomaly"])
        header_frame = ctk.CTkScrollableFrame(table_wrap, fg_color="transparent", height=150)
        header_frame.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        header_frame.grid_columnconfigure((0, 1, 2, 3, 4, 5, 6), weight=1)
        header_frame.grid_columnconfigure(7, weight=2)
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
                fmt_num("avg_ma", point.i_active_ma),
                fmt_num("avg_ma", point.i_sleep_ma),
                fmt_num("life_h", point.segment_hours),
                fmt_num("life_h", point.cumulative_hours),
                ", ".join(point.anomalies) or "-",
            )
            for col, text in enumerate(values):
                color = colors["danger"] if col == 7 and point.anomalies else colors["text"]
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
        ctk.CTkButton(actions, text=STR["optimize"], height=26, command=self._send,
                      **_primary_btn(colors)).grid(row=0, column=2, padx=3)
        ctk.CTkButton(actions, text=STR["cancel"], height=26, command=self.close,
                      **_primary_btn(colors)).grid(row=0, column=3, padx=3)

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
        if xs:
            self.iv_plot.plot_line(xs, ys, color=self.colors["accent"], linewidth=1.4,
                                   label="I promedio ponderada")
            self.iv_plot.plot_line(
                xs, [p.i_active_ma for p in points], color=self.colors["accent2"],
                linewidth=1.1, label="I activa",
            )
            self.iv_plot.plot_line(
                xs, [p.i_sleep_ma for p in points], color=self.colors["warn"],
                linewidth=1.1, label="I sleep",
            )
            if result.anomalies:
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
        except Exception as e:
            messagebox.showerror(STR["save_csv"], str(e))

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
