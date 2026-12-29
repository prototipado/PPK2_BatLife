"""Local gain editor and single-range reference measurement."""
import threading
import time

import customtkinter as ctk
from tkinter import messagebox

from core.calibration import DEFAULT_GAINS, proposed_gain, validate_gains


class CalibrationWindow(ctk.CTkToplevel):
    def __init__(self, app, gains, on_apply):
        super().__init__(app)
        self.app = app
        self.on_apply = on_apply
        self.tr = lambda es, en: en if app.lang == "en" else es
        self.busy = False
        self.cancel = threading.Event()
        self.result = None
        self.title(self.tr("Calibración de ganancias", "Gain calibration"))
        self.geometry("570x650")
        self.minsize(530, 610)
        self.transient(app)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.values = [ctk.DoubleVar(value=g) for g in gains]
        self.entries = []
        body = ctk.CTkFrame(self)
        body.pack(fill="both", expand=True, padx=12, pady=12)
        body.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(body, text=self.tr("Ganancias del PPK2",
                                        "PPK2 gains"),
                     font=ctk.CTkFont(weight="bold")).grid(row=0, column=0, columnspan=3, pady=6)
        for i, label in enumerate(("R1 · 0.1–50 µA", "R2 · 50–500 µA",
                                   "R3 · 0.5–5 mA", "R4 · 5–50 mA", "R5 · 50 mA–1 A")):
            ctk.CTkLabel(body, text=label, width=108, anchor="w").grid(row=i+1, column=0, padx=6)
            ctk.CTkSlider(body, from_=0.5, to=1.5, number_of_steps=100,
                          variable=self.values[i]).grid(row=i+1, column=1, sticky="ew", padx=8, pady=7)
            entry = ctk.CTkEntry(body, width=74)
            entry.insert(0, f"{gains[i]:.4f}")
            entry.grid(row=i+1, column=2, padx=6)
            self.entries.append(entry)
            self.values[i].trace_add("write", lambda *_, n=i: self._sync_entry(n))
            entry.bind("<Return>", lambda _, n=i: self._read_entry(n))
            entry.bind("<FocusOut>", lambda _, n=i: self._read_entry(n))

        ctk.CTkLabel(body, text=self.tr(
            "Referencia resistiva · medir un rango por vez",
            "Resistive reference · measure one range at a time"),
            font=ctk.CTkFont(weight="bold")).grid(row=6, column=0, columnspan=3, pady=(12, 4))
        ctk.CTkLabel(body, text=self.tr("R real (Ω)", "Actual R (Ω)")).grid(row=7, column=0)
        self.resistance = ctk.CTkEntry(body, placeholder_text="100000")
        self.resistance.grid(row=7, column=1, sticky="ew", padx=8, pady=4)
        ctk.CTkLabel(body, text=self.tr("V en R (V)", "V across R (V)")).grid(row=8, column=0)
        self.voltage = ctk.CTkEntry(body, placeholder_text="3.7")
        self.voltage.grid(row=8, column=1, sticky="ew", padx=8, pady=4)
        self.note = ctk.CTkLabel(body, text=self.tr(
            "Usá una carga estable e ingresá la tensión medida en sus bornes. La persistencia tras apagar depende del firmware. Leé la configuración al reconectar.",
            "Use a stable load and enter the voltage measured across it. Persistence after power off depends on firmware. Read configuration after reconnecting."),
            wraplength=435, justify="left")
        self.note.grid(row=9, column=0, columnspan=3, padx=8, pady=6)
        self.measure = ctk.CTkButton(body, text=self.tr("Medir y proponer factor", "Measure and propose gain"),
                                     command=self.start_measure)
        self.measure.grid(row=10, column=0, columnspan=3, pady=4)
        self.status = ctk.CTkLabel(
            body, text=self.tr("Todavía no hay una medición.", "No measurement yet."),
            wraplength=475, justify="left", anchor="w", fg_color=("gray88", "gray20"),
            corner_radius=6)
        self.status.grid(row=11, column=0, columnspan=3, sticky="ew", padx=8, pady=6)
        buttons = ctk.CTkFrame(body, fg_color="transparent")
        buttons.grid(row=12, column=0, columnspan=3, pady=8)
        for label, command in ((self.tr("Restablecer", "Reset"), self.reset),
                               (self.tr("Leer configuración", "Read configuration"), self.read_config),
                               (self.tr("Enviar al PPK2", "Send to PPK2"), self.save),
                               (self.tr("Cerrar", "Close"), self.close)):
            ctk.CTkButton(buttons, text=label, width=110, command=command).pack(side="left", padx=3)
        self.grab_set()
        self.focus()

    def _sync_entry(self, n):
        self.entries[n].delete(0, "end")
        self.entries[n].insert(0, f"{self.values[n].get():.4f}")

    def _read_entry(self, n):
        try:
            value = float(self.entries[n].get().replace(",", "."))
            if not 0.5 <= value <= 1.5:
                raise ValueError()
            self.values[n].set(value)
        except ValueError:
            self._sync_entry(n)

    def reset(self):
        if not self.busy:
            for var, gain in zip(self.values, DEFAULT_GAINS):
                var.set(gain)

    def save(self):
        if self.busy:
            return
        try:
            gains = validate_gains(float(e.get().replace(",", ".")) for e in self.entries)
            self.on_apply(gains)
        except (ValueError, OSError, RuntimeError) as exc:
            messagebox.showerror(self.title(), str(exc), parent=self)
            return
        self.status.configure(text=self.tr("Enviado. Leé la configuración para verificar.",
                                           "Sent. Read configuration to verify."))

    def read_config(self):
        if self.busy:
            return
        try:
            gains = self.app.ppk2.read_user_gains()
            for var, gain in zip(self.values, gains):
                var.set(gain)
            self.status.configure(text=self.tr("Configuración leída del PPK2.",
                                               "Configuration read from PPK2."))
        except RuntimeError as exc:
            self.status.configure(text=str(exc))

    def start_measure(self):
        if self.busy:
            return
        if self.app._busy or self.app.sweep_busy or not self.app.ppk2.is_connected():
            messagebox.showinfo(self.title(), self.tr("Conectá el PPK2 y detené otras mediciones.",
                                                       "Connect the PPK2 and stop other measurements."), parent=self)
            return
        if self.app.mode_var.get() == "source" and not self.app._dut_output_on:
            self.status.configure(text=self.tr(
                "La salida DUT está apagada. Cerrá esta ventana, activala en la GUI y volvé a medir.",
                "DUT output is off. Close this window, enable output in the main GUI, and measure again."))
            return
        try:
            r = float(self.resistance.get().replace(",", "."))
            v = float(self.voltage.get().replace(",", "."))
            import math
            if not all(math.isfinite(x) and x > 0 for x in (r, v)):
                raise ValueError()
        except ValueError:
            self.status.configure(text=self.tr("Ingresá R y V positivos.", "Enter positive R and V."))
            return
        self.busy = True
        self.cancel.clear()
        self.result = None
        self.measure.configure(state="disabled")
        self.status.configure(text=self.tr("Midiendo…", "Measuring…"))
        device = self.app.ppk2

        def worker():
            stats, error = None, None
            started = False
            try:
                device.start_measuring()
                started = True
                # Drain initial samples before collecting range statistics.
                until = time.monotonic() + 0.3
                while time.monotonic() < until and not self.cancel.is_set():
                    device.read_samples()
                device.calibration.begin()
                until = time.monotonic() + 2.0
                while time.monotonic() < until and not self.cancel.is_set():
                    device.read_samples()
                stats = device.calibration.end()
            except Exception as exc:
                error = str(exc)
            finally:
                device.calibration.end()
                if started:
                    try:
                        device.stop_measuring()
                    except Exception as exc:
                        error = str(exc)
                self.result = (stats, error, v, r)

        threading.Thread(target=worker, daemon=True).start()
        self.after(100, self.poll_measure)

    def poll_measure(self):
        if self.result is None:
            self.after(100, self.poll_measure)
            return
        self.busy = False
        self.measure.configure(state="normal")
        stats, error, v, r = self.result
        if self.cancel.is_set():
            self.close()
            return
        if error or not stats or sum(s[0] for s in stats) < 100:
            self.status.configure(text=error or self.tr(
                "Sin muestras suficientes. Revisá la conexión y que la salida esté activa.",
                "Insufficient samples. Check the connection and that output is enabled."))
            return
        total = sum(s[0] for s in stats)
        n = max(range(5), key=lambda i: stats[i][0])
        count, summed = stats[n]
        mean_ua = summed / count * 1e6
        expected_ua = v / r * 1e6
        details = self.tr(
            f"Rango R{n+1} · {count}/{total} muestras\n"
            f"Leída: {mean_ua:.3f} µA · Referencia: {expected_ua:.3f} µA",
            f"Range R{n+1} · {count}/{total} samples\n"
            f"Measured: {mean_ua:.3f} µA · Reference: {expected_ua:.3f} µA")
        if count / total < 0.99:
            self.status.configure(text=details + "\n" + self.tr(
                "Se mezclaron rangos. Elegí otra tensión o resistencia.",
                "Multiple ranges detected. Change voltage or resistance."))
            return
        try:
            gain = proposed_gain(v, r, mean_ua, self.app.ppk2.calibration.gains[n])
        except ValueError as exc:
            ratio = expected_ua / mean_ua if mean_ua > 0 else float("nan")
            self.status.configure(text=details + "\n" + self.tr(
                f"No se aplicó el factor ({ratio:.4g}). Revisá salida, R y tensión real.",
                f"Gain not applied ({ratio:.4g}). Check output, R and actual voltage."))
            return
        self.values[n].set(gain)
        self.status.configure(text=details + "\n" + self.tr(
            f"Factor propuesto: {gain:.4f}. Enviá al PPK2 para aplicarlo.",
            f"Proposed gain: {gain:.4f}. Send to PPK2 to apply it."))

    def close(self):
        if self.busy:
            self.cancel.set()
            return
        self.grab_release()
        self.destroy()
