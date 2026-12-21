"""Matplotlib embedding helpers styled for dark/light themes."""
from __future__ import annotations

import weakref
from typing import Callable, Optional, Tuple

import numpy as np
import customtkinter as ctk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.colors import to_hex
from matplotlib.figure import Figure
from matplotlib.widgets import RectangleSelector

from .theme import COLORS, STR


def apply_mpl_theme(fig: Figure, ax, colors: dict = COLORS):
    fig.patch.set_facecolor(colors["plot_bg"])
    ax.set_facecolor(colors["plot_bg"])
    ax.tick_params(colors=colors["plot_fg"], labelsize=8)
    for spine in ax.spines.values():
        spine.set_color(colors["grid"])
    ax.xaxis.label.set_color(colors["plot_fg"])
    ax.yaxis.label.set_color(colors["plot_fg"])
    ax.title.set_color(colors["plot_fg"])
    ax.grid(True, color=colors["grid"], linewidth=0.6, alpha=0.6)


def current_unit_and_scale(values_ma) -> Tuple[str, float]:
    """Auto-scale current units: uA when the peak is below 1 mA, else mA."""
    arr = np.asarray(values_ma, dtype=np.float64)
    peak = float(np.nanmax(np.abs(arr))) if arr.size else 0.0
    if peak < 1.0:
        return "µA", 1000.0
    return "mA", 1.0


def time_unit_and_scale(x_max_s: float) -> Tuple[str, float]:
    """Auto-scale time units: ms for very short captures, else s."""
    if 0.0 < float(x_max_s) < 0.2:
        return "ms", 1000.0
    return "s", 1.0


def _pad_range(lo: float, hi: float, frac: float = 0.02) -> Tuple[float, float]:
    lo = float(lo)
    hi = float(hi)
    if hi < lo:
        lo, hi = hi, lo
    if hi <= lo:
        pad = abs(lo) * 0.05 if lo != 0 else 1.0
        return lo - pad, hi + pad
    span = hi - lo
    return lo - span * frac, hi + span * frac


class MplPlot:
    """A matplotlib plot embedded in a tkinter frame.

    The native NavigationToolbar2Tk widget is created but never shown; a
    custom customtkinter toolbar (Inicio / Zoom / Pan / Guardar PNG) replaces
    it visually and calls the native toolbar methods.
    """

    _instances = weakref.WeakSet()

    def __init__(self, master, title: str = "", xlabel: str = "", ylabel: str = "",
                 colors: dict = COLORS, figsize=(6, 3.2), dpi=100,
                 show_toolbar: bool = True, save_name: str = "grafico"):
        self.colors = colors
        self._save_name = save_name
        self.fig = Figure(figsize=figsize, dpi=dpi)
        self.ax = self.fig.add_subplot(111)
        self._secondary_axes = []
        self.title = title
        self.xlabel = xlabel
        self.ylabel = ylabel
        self._apply_style()
        self.canvas = FigureCanvasTkAgg(self.fig, master=master)
        self.widget = self.canvas.get_tk_widget()
        # Hidden native toolbar: provides home()/zoom()/pan()/save_figure().
        self.toolbar = NavigationToolbar2Tk(self.canvas, master, pack_toolbar=False)
        self.toolbar.update()
        self._tb_frame = None
        self._tb_buttons = {}
        if show_toolbar:
            self._build_ctk_toolbar(master)
        self._selector: Optional[RectangleSelector] = None
        self._on_select: Optional[Callable[[float, float, float, float], None]] = None
        self._sel_text = None
        self._instances.add(self)

    @classmethod
    def apply_theme_to_all(cls, old_colors: dict, new_colors: dict):
        """Retint live plots without discarding their data."""
        color_map = {old_colors[key]: new_colors[key]
                     for key in old_colors.keys() & new_colors.keys()
                     if old_colors[key] != new_colors[key]}
        for plot in list(cls._instances):
            try:
                if not plot.widget.winfo_exists():
                    cls._instances.discard(plot)
                    continue
            except Exception:
                cls._instances.discard(plot)
                continue
            plot._apply_theme(old_colors, new_colors, color_map)

    def _apply_theme(self, old_colors: dict, new_colors: dict, color_map: dict):
        self.colors = new_colors

        def map_color(value, fallback=None):
            try:
                value = to_hex(value, keep_alpha=False)
            except (TypeError, ValueError):
                value = str(value).lower()
            return color_map.get(value, fallback)

        self.fig.patch.set_facecolor(new_colors["plot_bg"])
        for ax in self.fig.axes:
            ax.set_facecolor(new_colors["plot_bg"])
            for spine in ax.spines.values():
                spine.set_color(map_color(spine.get_edgecolor(), new_colors["grid"]))
            ax.tick_params(axis="both", colors=new_colors["plot_fg"], labelsize=8)
            for axis in (ax.xaxis, ax.yaxis):
                axis.label.set_color(map_color(axis.label.get_color(), new_colors["plot_fg"]))
            ax.title.set_color(map_color(ax.title.get_color(), new_colors["plot_fg"]))
            ax.grid(True, color=new_colors["grid"], linewidth=0.6, alpha=0.6)
            for line in ax.lines:
                replacement = map_color(line.get_color())
                if replacement:
                    line.set_color(replacement)
            for collection in ax.collections:
                faces = collection.get_facecolors()
                if len(faces):
                    collection.set_facecolors([
                        map_color(face, to_hex(face, keep_alpha=True)) for face in faces
                    ])
                edges = collection.get_edgecolors()
                if len(edges):
                    collection.set_edgecolors([
                        map_color(edge, to_hex(edge, keep_alpha=True)) for edge in edges
                    ])
            for text in ax.texts:
                replacement = map_color(text.get_color())
                if replacement:
                    text.set_color(replacement)
            legend = ax.get_legend()
            if legend is not None:
                legend.get_frame().set_facecolor(new_colors["panel"])
                legend.get_frame().set_edgecolor(new_colors["grid"])
                for text in legend.get_texts():
                    text.set_color(new_colors["plot_fg"])
                handles = getattr(legend, "legend_handles", getattr(legend, "legendHandles", []))
                for handle in handles:
                    getter = getattr(handle, "get_color", None)
                    setter = getattr(handle, "set_color", None)
                    if callable(getter) and callable(setter):
                        replacement = map_color(getter())
                        if replacement:
                            setter(replacement)
        try:
            self.widget.configure(bg=new_colors["plot_bg"])
        except Exception:
            pass
        self.draw()

    # ---------------- custom toolbar ----------------
    def _build_ctk_toolbar(self, master):
        c = self.colors
        bar = ctk.CTkFrame(master, fg_color=c["toolbar_bg"], corner_radius=5)
        self._tb_frame = bar
        font = ctk.CTkFont(size=11)

        def mk(text, cmd, width):
            return ctk.CTkButton(
                bar, text=text, width=width, height=22, corner_radius=4, border_width=0,
                font=font, fg_color=c["toolbar_bg"], hover_color=c["toolbar_hover"],
                text_color=c["toolbar_fg"], command=cmd,
            )

        self._tb_home_btn = mk(STR["tb_home"], self._tb_home, 46)
        self._tb_zoom_btn = mk(STR["tb_zoom"], self._tb_zoom, 42)
        self._tb_pan_btn = mk(STR["tb_pan"], self._tb_pan, 38)
        self._tb_save_btn = mk(STR["tb_save"], self._tb_save, 84)
        for b in (self._tb_home_btn, self._tb_zoom_btn, self._tb_pan_btn, self._tb_save_btn):
            b.pack(side="left", padx=1, pady=2)
        self._sync_toolbar_buttons()

    def _sync_toolbar_buttons(self):
        if not self._tb_buttons and not hasattr(self, "_tb_zoom_btn"):
            return
        c = self.colors
        try:
            mode = str(getattr(self.toolbar, "mode", ""))
        except Exception:
            mode = ""
        for btn, active in ((self._tb_zoom_btn, mode == "zoom rect"),
                            (self._tb_pan_btn, mode == "pan/zoom")):
            if active:
                btn.configure(fg_color=c["toolbar_active_bg"], hover_color=c["toolbar_active_bg"],
                              text_color=c["toolbar_active_fg"])
            else:
                btn.configure(fg_color=c["toolbar_bg"], hover_color=c["toolbar_hover"],
                              text_color=c["toolbar_fg"])

    def _tb_home(self):
        try:
            mode = str(getattr(self.toolbar, "mode", ""))
            if mode == "zoom rect":
                self.toolbar.zoom()
            elif mode == "pan/zoom":
                self.toolbar.pan()
            self.toolbar.home()
        except Exception:
            pass
        self._sync_toolbar_buttons()
        self.canvas.draw_idle()

    def _tb_zoom(self):
        try:
            self.toolbar.zoom()
        except Exception:
            pass
        self._sync_toolbar_buttons()

    def _tb_pan(self):
        try:
            self.toolbar.pan()
        except Exception:
            pass
        self._sync_toolbar_buttons()

    def _tb_save(self):
        from tkinter import filedialog, messagebox
        try:
            path = filedialog.asksaveasfilename(
                parent=self.widget.winfo_toplevel(),
                title="Guardar gráfico PNG",
                defaultextension=".png",
                filetypes=[("PNG", "*.png")],
                initialfile=f"{self._save_name}.png",
            )
            if not path:
                return
            self.fig.savefig(path, dpi=150, facecolor=self.fig.get_facecolor())
        except Exception as e:
            try:
                messagebox.showerror("Guardar PNG", str(e))
            except Exception:
                pass

    def _apply_style(self):
        apply_mpl_theme(self.fig, self.ax, self.colors)
        self.ax.set_title(self.title, fontsize=9)
        self.ax.set_xlabel(self.xlabel, fontsize=8)
        self.ax.set_ylabel(self.ylabel, fontsize=8)
        self.fig.tight_layout(pad=1.2)

    def clear(self):
        self._sel_text = None
        for secondary in self._secondary_axes:
            try:
                secondary.remove()
            except Exception:
                pass
        self._secondary_axes.clear()
        self.ax.cla()
        self._apply_style()

    def plot_line(self, x, y, color=None, linewidth=0.8, label=None):
        color = color or self.colors["accent"]
        self.ax.plot(x, y, color=color, linewidth=linewidth, label=label)

    def plot_points(self, x, y, color=None, marker="o", size=26, label=None):
        """Scatter one or many points (used for sweep anomalies)."""
        color = color or self.colors["danger"]
        self.ax.scatter(x, y, s=size, color=color, marker=marker,
                        label=label, zorder=5)

    def plot_secondary_line(self, x, y, ylabel: str, color=None, linewidth=1.0,
                            linestyle="--", marker="o", label=None):
        """Plot values against a second Y scale while sharing the X axis."""
        color = color or self.colors["accent2"]
        ax = self.ax.twinx()
        self._secondary_axes.append(ax)
        ax.set_facecolor("none")
        ax.set_ylabel(ylabel, color=color, fontsize=8)
        ax.tick_params(axis="y", colors=color, labelsize=8)
        ax.spines["right"].set_color(color)
        ax.grid(False)
        ax.plot(x, y, color=color, linewidth=linewidth, linestyle=linestyle,
                marker=marker, markersize=3.5, label=label, zorder=4)
        return ax

    def plot_marker(self, x, y, color=None, marker="o", size=30):
        color = color or self.colors["danger"]
        self.ax.scatter([x], [y], color=color, s=size, zorder=5)

    def set_ylim(self, ymin, ymax):
        self.ax.set_ylim(ymin, ymax)

    def autoscale(self):
        self.ax.relim()
        self.ax.autoscale_view()

    # ---------------- current plots ----------------
    def _apply_axes_units_and_limits(self, x_max_s: float, y_min_ma: float,
                                     y_max_ma: float, pad_frac: float = 0.02):
        """Apply auto units and a view with 2% margins and endpoint ticks."""
        x_max_s = max(float(x_max_s), 1e-9)
        tunit, xs = time_unit_and_scale(x_max_s)
        cunit, ys = current_unit_and_scale([y_min_ma, y_max_ma])
        xlo, xhi = _pad_range(0.0, x_max_s, pad_frac)
        ylo, yhi = _pad_range(y_min_ma, y_max_ma, pad_frac)
        ax = self.ax
        ax.set_xlim(xlo * xs, xhi * xs)
        ax.set_ylim(ylo * ys, yhi * ys)
        ax.set_xlabel(f"Tiempo ({tunit})", fontsize=8)
        ax.set_ylabel(f"Corriente ({cunit})", fontsize=8)
        ax.set_autoscalex_on(False)
        ax.set_autoscaley_on(False)
        n_ticks = 6 if x_max_s >= 1.0 else 5
        ticks_disp = np.linspace(0.0, x_max_s, n_ticks) * xs
        step_disp = (x_max_s / (n_ticks - 1)) * xs if x_max_s > 0 else 1.0
        decimals = 1 if step_disp >= 0.1 else 2
        ax.set_xticks(ticks_disp)
        ax.set_xticklabels([f"{v:.{decimals}f}" for v in ticks_disp])
        return xs, ys, tunit, cunit

    def plot_current_band(self, x_s, ymin_ma, ymax_ma, yavg_ma, color=None,
                          label=None, alpha: float = 0.28, x_max_s: float = 0.0):
        """Min/max translucent band with a moving-average line on top."""
        color = color or self.colors["accent"]
        x = np.asarray(x_s, dtype=np.float64)
        lo = np.asarray(ymin_ma, dtype=np.float64)
        hi = np.asarray(ymax_ma, dtype=np.float64)
        mid = np.asarray(yavg_ma, dtype=np.float64)
        if x.size == 0:
            return
        x_max = max(float(x[-1]), float(x_max_s))
        y_min = float(np.min(lo))
        y_max = float(np.max(hi))
        _, xs = time_unit_and_scale(x_max)
        _, ys = current_unit_and_scale([y_min, y_max])
        self.ax.fill_between(x * xs, lo * ys, hi * ys, color=color,
                             alpha=alpha, linewidth=0.0, zorder=2)
        self.ax.plot(x * xs, mid * ys, color=color, linewidth=1.1, zorder=3, label=label)
        self._apply_axes_units_and_limits(x_max, y_min, y_max)

    def plot_current_line(self, x_s, y_ma, color=None, linewidth: float = 0.9):
        """Single-line current plot (live preview) with auto units."""
        color = color or self.colors["accent"]
        x = np.asarray(x_s, dtype=np.float64)
        y = np.asarray(y_ma, dtype=np.float64)
        if x.size == 0:
            return
        x_max = float(x[-1])
        y_min = float(np.min(y))
        y_max = float(np.max(y))
        _, xs = time_unit_and_scale(x_max)
        _, ys = current_unit_and_scale([y_min, y_max])
        self.ax.plot(x * xs, y * ys, color=color, linewidth=linewidth, zorder=3)
        self._apply_axes_units_and_limits(x_max, y_min, y_max)

    # ---------------- selection info ----------------
    def show_selection_info(self, text: str):
        self.clear_selection_info(redraw=False)
        self._sel_text = self.ax.text(
            0.012, 0.965, text, transform=self.ax.transAxes, ha="left", va="top",
            fontsize=8, color=self.colors["text"], zorder=20,
            bbox=dict(boxstyle="round,pad=0.35", facecolor=self.colors["panel_alt"],
                      edgecolor=self.colors["border"], alpha=0.96, linewidth=0.8),
        )
        self.canvas.draw_idle()

    def clear_selection_info(self, redraw: bool = True):
        if self._sel_text is not None:
            try:
                self._sel_text.remove()
            except Exception:
                pass
            self._sel_text = None
            if redraw:
                self.canvas.draw_idle()

    def clear_range_selection(self, redraw: bool = True):
        """Hide the selection rectangle and its info label without touching the view."""
        if self._selector is not None:
            try:
                self._selector.set_visible(False)
            except Exception:
                pass
        self.clear_selection_info(redraw=False)
        if redraw:
            try:
                self.canvas.draw_idle()
            except Exception:
                pass

    def draw(self):
        try:
            self.fig.tight_layout(pad=1.2)
        except Exception:
            pass
        self.canvas.draw_idle()

    def enable_range_selector(self, callback: Callable[[float, float, float, float], None]):
        """Callback receives (x1, y1, x2, y2) in data coords."""
        self._on_select = callback

        def onselect(eclick, erelease):
            if eclick.xdata is None or erelease.xdata is None:
                return
            if self._on_select:
                self._on_select(float(eclick.xdata), float(eclick.ydata or 0),
                                float(erelease.xdata), float(erelease.ydata or 0))

        if self._selector is not None:
            try:
                self._selector.disconnect_events()
            except Exception:
                pass
        self._selector = RectangleSelector(
            self.ax,
            onselect,
            useblit=True,
            button=[1],
            minspanx=5,
            minspany=5,
            spancoords='pixels',
            interactive=True,
            drag_from_anywhere=True,
            props=dict(facecolor=self.colors["accent"], edgecolor=self.colors["accent"], alpha=0.2, fill=True),
        )
        self._selector.set_active(True)

    def disable_range_selector(self):
        if self._selector is not None:
            self._selector.set_active(False)

    def get_toolbar(self):
        return self._tb_frame
