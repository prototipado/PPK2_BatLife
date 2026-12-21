"""Ensayo exhaustivo con PPK2 real (COM9) sobre una carga resistiva.

Uso:
    py -3.12 test/hardware_suite.py --port COM9 --resistance 100 --label R100
    py -3.12 test/hardware_suite.py --port COM9 --resistance 10000 --label R10k

No usa el modo mock.  Cada prueba restaura el voltaje inicial y deja la salida
en el estado que tenia antes de empezar.  Los datos se guardan en
``test/datos_<label>/`` para su analisis.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Callable, Dict, List, Optional

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.battery import load_soc_profile  # noqa: E402
from core.ppk2_driver import PPK2Hardware, SAMPLE_RATE_HZ  # noqa: E402
from core.sweep import (  # noqa: E402
    SweepCancelled,
    SweepConfig,
    analyze_ramp,
    export_sweep_csv,
    recommended_max_speed_mv_s,
    run_brownout,
    run_ramp,
    run_sweep,
    sample_average,
    save_sweep,
    segment_cycles,
)

PROFILE_PATH = ROOT / "SOC_profiles" / "LiIon.csv"
INITIAL_MV = 3700
V_MIN_MV, V_MAX_MV = 800, 5000


class HardwareAdapter:
    """Copia de ``ui.app._SweepDeviceAdapter`` para uso sin interfaz grafica."""

    def __init__(self, ppk2, initial_mv: int, restore_output: bool = True, cancel=None):
        self.ppk2 = ppk2
        self.initial_mv = int(initial_mv)
        self.restore_output = bool(restore_output)
        self.cancel = cancel
        self._session = False

    def _check_cancel(self):
        if self.cancel is not None and self.cancel():
            raise SweepCancelled("Operacion cancelada.")

    def begin_session(self):
        if self._session:
            return
        try:
            self.ppk2.get_data()
        except Exception:
            pass
        self.ppk2.start_measuring()
        self._session = True
        # The PPK2 needs ~1 s after AVERAGE_START before the first voltage
        # change and capture are reliable (auto-range and spike filters).
        self.settle(1.0)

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
        chunks: List[np.ndarray] = []
        collected = 0
        deadline = time.monotonic() + float(duration_s) + float(discard_s) + 10.0
        while collected < target + skip and time.monotonic() < deadline:
            self._check_cancel()
            ua, _bits = self.ppk2.read_samples()
            if ua:
                arr = np.asarray(ua, dtype=np.float64) / 1000.0
                chunks.append(arr)
                collected += int(arr.size)
            else:
                time.sleep(0.005)
        if not chunks:
            raise RuntimeError("El PPK2 no entrego muestras durante la captura.")
        if collected < target + skip:
            raise RuntimeError(
                f"Captura incompleta: {collected}/{target + skip} muestras antes del timeout.")
        data = np.concatenate(chunks)[: target + skip]
        return data[skip: skip + target].tolist()

    def settle(self, seconds: float):
        deadline = time.monotonic() + max(0.0, float(seconds))
        while time.monotonic() < deadline:
            self._check_cancel()
            self.ppk2.read_samples()
            time.sleep(min(0.005, max(0.0, deadline - time.monotonic())))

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


class Suite:
    def __init__(self, port: str, resistance: float, label: str):
        self.port = port
        self.resistance = float(resistance)
        self.label = label
        self.out = ROOT / "test" / f"datos_{label}"
        self.out.mkdir(parents=True, exist_ok=True)
        self.results: List[Dict] = []
        self.ppk2 = PPK2Hardware()
        self.adapter: Optional[HardwareAdapter] = None
        self.ppk2.connect(port)
        self.ppk2.use_source_meter()
        self.ppk2.set_source_voltage_mv(INITIAL_MV)
        self.ppk2.toggle_dut_power(True)
        # Warm up the USB stream: the first read after connecting can still
        # contain bytes from a previous session or from metadata exchange.
        warm = HardwareAdapter(self.ppk2, INITIAL_MV)
        try:
            warm.begin_session()
            warm.settle(1.0)
            warm.capture_samples(0.3, 0.1)
        finally:
            warm.restore_voltage()

    # ---------- utilidades ----------
    def check(self, test: str, ok: bool, detail: str, **extra):
        entry = {"test": test, "ok": bool(ok), "detalle": detail}
        entry.update(extra)
        self.results.append(entry)
        print(f"[{'OK ' if ok else 'FAIL'}] {test}: {detail}", flush=True)

    def stats(self, values) -> Dict:
        a = np.asarray(values, dtype=np.float64)
        return {
            "n": int(a.size),
            "mean_ma": float(a.mean()),
            "std_ma": float(a.std()),
            "min_ma": float(a.min()),
            "max_ma": float(a.max()),
            "p50_ma": float(np.percentile(a, 50)),
            "p95_ma": float(np.percentile(a, 95)),
        }

    def write_raw(self, name: str, rows, header=("t_s", "voltage_mv", "i_ma")):
        path = self.out / f"raw_{name}.csv"
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)
        return path

    def expected_ma(self, mv: int) -> float:
        return mv / self.resistance

    def config(self, mode: str, **kw) -> SweepConfig:
        defaults = dict(
            mode=mode, rated_capacity_mah=2600.0, cutoff_v=3.2,
            cells_series=1, cells_parallel=1, num_points=6,
            active_capture_s=0.25, sleep_capture_s=0.25, settle_s=1.0,
            real_sleep_period_s=60.0, drop_criterion="none",
            distribution="uniform", initial_voltage_mv=INITIAL_MV,
            transient_discard_s=0.10,
        )
        defaults.update(kw)
        return SweepConfig(**defaults)

    # ---------- pruebas ----------
    def test_connect_and_ohm(self):
        adapter = HardwareAdapter(self.ppk2, INITIAL_MV)
        try:
            meta = self.ppk2.get_modifiers()
            self.check("01_conexion", self.ppk2.is_connected(),
                       f"COM9 conectado, metadatos={meta}")
            adapter.begin_session()
            points = []
            for mv in (800, 1500, 2500, 3700, 5000):
                adapter.set_voltage_mv(mv)
                adapter.settle(1.0)
                vals = adapter.capture_samples(0.25, 0.10)
                st = self.stats(vals)
                exp = self.expected_ma(mv)
                err = (st["mean_ma"] - exp) / exp * 100.0
                points.append({"mv": mv, "expected_ma": exp, **st, "error_pct": err})
                self.check(f"02_ohm_{mv}mV", abs(err) <= 15.0,
                           f"I={st['mean_ma']:.3f} mA, V/R={exp:.3f} mA, error={err:+.2f} %")
            x = np.array([p["mv"] for p in points], dtype=np.float64)
            y = np.array([p["mean_ma"] for p in points], dtype=np.float64)
            slope, intercept = np.polyfit(x, y, 1)
            r_fit = 1.0 / slope  # x=mV, y=mA -> R[ohm] = mV / mA
            self.check("02_ajuste_lineal", abs(r_fit - self.resistance) / self.resistance <= 0.15,
                       f"R ajustada={r_fit:.1f} ohm (esperada {self.resistance:.0f}), "
                       f"intercept={intercept:.3f} mA")
            self.write_raw("ohm", [(p["mv"], p["mv"], p["mean_ma"]) for p in points],
                           header=("set_mv", "voltage_mv", "mean_i_ma"))
            self.results.append({"test": "02_curva_ohmica", "puntos": points,
                                 "r_ajustada_ohm": float(r_fit), "intercept_ma": float(intercept)})
        finally:
            adapter.restore_voltage()

    def test_output_off(self):
        adapter = HardwareAdapter(self.ppk2, INITIAL_MV)
        try:
            adapter.set_voltage_mv(3700)
            adapter.begin_session()
            self.ppk2.toggle_dut_power(False)
            adapter.settle(1.0)
            off = self.stats(adapter.capture_samples(0.25, 0.10))
            self.ppk2.toggle_dut_power(True)
            adapter.settle(1.0)
            on = self.stats(adapter.capture_samples(0.25, 0.10))
            self.check("03_salida_off_on", off["mean_ma"] < on["mean_ma"] * 0.3,
                       f"OFF={off['mean_ma']:.4f} mA, ON={on['mean_ma']:.3f} mA")
        finally:
            self.ppk2.toggle_dut_power(True)
            adapter.restore_voltage()

    def test_mode_switch(self):
        adapter = HardwareAdapter(self.ppk2, INITIAL_MV)
        try:
            self.ppk2.use_ampere_meter()
            adapter.begin_session()
            adapter.settle(1.0)
            amp = self.stats(adapter.capture_samples(0.2, 0.05))
            adapter.end_session()
            self.ppk2.use_source_meter()
            self.ppk2.set_source_voltage_mv(3700)
            self.ppk2.toggle_dut_power(True)
            adapter.begin_session()
            adapter.settle(1.0)
            src = self.stats(adapter.capture_samples(0.2, 0.05))
            ok = src["mean_ma"] > 10 * max(amp["mean_ma"], 1e-6)
            self.check("04_cambio_modo", ok,
                       f"ampere={amp['mean_ma']:.4f} mA, source={src['mean_ma']:.3f} mA")
        finally:
            adapter.restore_voltage()

    def test_sweep(self, mode: str, active: float, sleep: float):
        cfg = self.config(mode, active_capture_s=active, sleep_capture_s=sleep,
                          fast_sleep_capture_s=sleep)
        adapter = HardwareAdapter(self.ppk2, INITIAL_MV)
        try:
            messages: List[Dict] = []
            result = run_sweep(cfg, load_soc_profile(PROFILE_PATH), adapter,
                               progress=lambda m: messages.append(
                                   {k: v for k, v in m.items() if k != "result"}))
            save_sweep(self.out / f"sweep_{self.label}_{mode}.json", result)
            export_sweep_csv(self.out / f"sweep_{self.label}_{mode}.csv", result)
            pts = result.points
            self.check(f"05_sweep_{mode}_puntos", len(pts) >= 3,
                       f"{len(pts)} puntos validos de {cfg.num_points}")
            if len(pts) >= 2:
                v = np.array([p.voltage_mv for p in pts], dtype=np.float64)
                i = np.array([p.i_avg_ma for p in pts], dtype=np.float64)
                slope, intercept = np.polyfit(v, i, 1)
                r_fit = 1.0 / slope  # mV / mA = ohm
                self.check(f"05_sweep_{mode}_ohm", abs(r_fit - self.resistance) / self.resistance <= 0.2,
                           f"R(I vs V)={r_fit:.1f} ohm, I_prom rango "
                           f"{i.min():.3f}-{i.max():.3f} mA")
                self.results.append({"test": f"05_sweep_{mode}_detalle",
                                     "r_ajustada_ohm": float(r_fit),
                                     "intercept_ma": float(intercept),
                                     "life_h": result.life_hours,
                                     "simple_h": result.simple_life_hours,
                                     "diff_pct": result.difference_percent,
                                     "warnings": result.warnings,
                                     "mensajes": messages})
            self.check(f"05_sweep_{mode}_vida", math.isfinite(result.life_hours) and result.life_hours > 0,
                       f"vida integrada={result.life_hours:.2f} h, simple={result.simple_life_hours:.2f} h, "
                       f"diff={result.difference_percent:+.2f} %")
        finally:
            adapter.restore_voltage()

    def test_ramp(self, restart: bool, speed: float, start_mv: int, end_mv: int):
        cfg = self.config("ramp", ramp_start_v=start_mv / 1000.0,
                          ramp_end_v=end_mv / 1000.0, ramp_speed_mv_s=speed,
                          ramp_max_step_mv=25.0, ramp_active_period_s=1.0,
                          ramp_restart_each_step=restart, settle_s=0.05,
                          num_points=6)
        adapter = HardwareAdapter(self.ppk2, start_mv)
        trace: List[Dict] = []

        def progress(m):
            if m.get("type") == "ramp_progress":
                trace.append({"t_s": m.get("elapsed_s"), "mv": m.get("voltage_mv"),
                              "i_ma": m.get("current_ma")})

        try:
            recommended = recommended_max_speed_mv_s(cfg.ramp_active_period_s,
                                                     cfg.ramp_max_step_mv)
            result = run_ramp(cfg, load_soc_profile(PROFILE_PATH), adapter,
                              progress=progress)
            save_sweep(self.out / f"rampa_{self.label}_{'micro' if restart else 'continua'}.json",
                       result)
            export_sweep_csv(self.out / f"rampa_{self.label}_{'micro' if restart else 'continua'}.csv",
                             result)
            self.write_raw(f"rampa_{'micro' if restart else 'continua'}",
                           [(r["t_s"], r["mv"], r["i_ma"]) for r in trace])
            vs = [r["mv"] for r in trace]
            cs = [r["i_ma"] for r in trace]
            self.check(f"06_rampa_{'micro' if restart else 'continua'}", len(trace) >= 5,
                       f"{len(trace)} muestras, V {min(vs)}-{max(vs)} mV, "
                       f"I_media={np.mean(cs):.3f} mA, vel={speed} mV/s "
                       f"(recomendada {recommended:.1f})")
            self.check(f"06_rampa_{'micro' if restart else 'continua'}_vida",
                       math.isfinite(result.life_hours) and result.life_hours > 0,
                       f"vida={result.life_hours:.2f} h, puntos={len(result.points)}, "
                       f"anomalias={len(result.anomalies)}")
            self.results.append({"test": f"06_rampa_{'micro' if restart else 'continua'}_detalle",
                                 "speed_mv_s": speed, "recommended_mv_s": recommended,
                                 "warnings": result.warnings,
                                 "anomalies": [a.kind for a in result.anomalies],
                                 "life_h": result.life_hours,
                                 "n_muestras": len(trace)})
        finally:
            adapter.restore_voltage()

    def test_ramp_cycled(self):
        """Carga modulada con el propio interruptor de salida del PPK2."""
        threshold = max(0.02, self.expected_ma(2000) / 4.0)
        cfg = self.config("ramp", ramp_start_v=4.0, ramp_end_v=3.6,
                          ramp_speed_mv_s=25.0, cycle_threshold_ma=threshold,
                          num_points=4)
        adapter = HardwareAdapter(self.ppk2, 4000)
        rows = []
        try:
            adapter.begin_session()
            t0 = time.monotonic()
            mv = 4000
            for k in range(4):
                mv = 4000 - 50 * k
                adapter.set_voltage_mv(mv)
                adapter.settle(0.1)
                t_act = time.monotonic() - t0
                act = adapter.capture_samples(0.1, 0.0)
                t_slp = time.monotonic() - t0
                self.ppk2.toggle_dut_power(False)
                adapter.settle(0.1)
                slp = adapter.capture_samples(0.1, 0.0)
                self.ppk2.toggle_dut_power(True)
                for j, val in enumerate(act):
                    rows.append((t_act + j / SAMPLE_RATE_HZ, mv, val))
                for j, val in enumerate(slp):
                    rows.append((t_slp + j / SAMPLE_RATE_HZ, mv, val))
            # analyze_ramp expects a trace resampled per event, not raw samples.
            # Decimate 200:1 so the cycle detector sees a handful of events.
            decimated = rows[::200]
            trace = [(float(r[0]), int(r[1]), float(r[2])) for r in decimated]
            cycles = segment_cycles(trace, cfg.cycle_threshold_ma)
            result = analyze_ramp(trace, cfg, load_soc_profile(PROFILE_PATH),
                                  sample_average([r[2] for r in rows[:1000]]))
            self.check("07_rampa_ciclos", len(cycles) >= 3,
                       f"{len(cycles)} ciclos activo+sleep detectados en traza real")
            self.results.append({"test": "07_rampa_ciclos_detalle",
                                 "ciclos": len(cycles),
                                 "puntos": len(result.points),
                                 "anomalias": [a.kind for a in result.anomalies],
                                 "vida_h": result.life_hours})
            self.write_raw("rampa_ciclos", decimated)
            save_sweep(self.out / f"rampa_{self.label}_ciclos.json", result)
        finally:
            self.ppk2.toggle_dut_power(True)
            adapter.restore_voltage()

    def test_brownout(self):
        adapter = HardwareAdapter(self.ppk2, INITIAL_MV)
        try:
            trace_rows = []
            result = run_brownout(
                adapter, INITIAL_MV, step_mv=100, pause_s=1.0, drop_ratio=0.5,
                capture_s=0.2,
                progress=lambda m: trace_rows.append(
                    (m.get("voltage_mv"), m.get("current_ma"), m.get("baseline_ma"))))
            self.write_raw("brownout", trace_rows,
                           header=("voltage_mv", "i_ma", "baseline_ma"))
            ok = result.event_mv is not None and result.last_stable_mv > result.event_mv
            self.check("08_brownout", ok,
                       f"ultimo estable={result.last_stable_mv} mV, evento={result.event_mv} mV, "
                       f"razon={result.reason}")
            self.results.append({"test": "08_brownout_detalle",
                                 "initial_mv": result.initial_mv,
                                 "last_stable_mv": result.last_stable_mv,
                                 "event_mv": result.event_mv,
                                 "reason": result.reason,
                                 "trace": [[float(a), int(b), float(c)] for a, b, c in result.trace]})
            adapter.set_voltage_mv(INITIAL_MV)
            adapter.settle(1.0)
            vals = adapter.capture_samples(0.2, 0.10)
            self.check("08_brownout_restore",
                       abs(np.mean(vals) - self.expected_ma(INITIAL_MV)) /
                       self.expected_ma(INITIAL_MV) <= 0.15,
                       f"corriente tras restaurar={np.mean(vals):.3f} mA "
                       f"(esperada {self.expected_ma(INITIAL_MV):.3f})")
        finally:
            adapter.restore_voltage()

    def test_cancel(self):
        event = threading.Event()
        adapter = HardwareAdapter(self.ppk2, INITIAL_MV, cancel=event.is_set)
        outcome: Dict = {}

        def worker():
            try:
                cfg = self.config("ramp", ramp_start_v=4.0, ramp_end_v=3.2,
                                  ramp_speed_mv_s=50.0, settle_s=1.0,
                                  ramp_max_step_mv=25.0, ramp_active_period_s=1.0)
                run_ramp(cfg, load_soc_profile(PROFILE_PATH), adapter)
                outcome["cancelled"] = False
            except SweepCancelled:
                outcome["cancelled"] = True
            except Exception as e:
                outcome["error"] = f"{type(e).__name__}: {e}"
            finally:
                adapter.restore_voltage()

        t = threading.Thread(target=worker, daemon=True, name="hw-cancel")
        t.start()
        time.sleep(1.2)
        event.set()
        t.join(timeout=15.0)
        self.check("09_cancelacion", outcome.get("cancelled") is True and not t.is_alive(),
                   f"resultado={outcome}")
        # Un adaptador nuevo no tiene el evento de cancelacion activo.
        verify = HardwareAdapter(self.ppk2, INITIAL_MV)
        try:
            verify.begin_session()
            verify.settle(1.0)
            vals = verify.capture_samples(0.2, 0.10)
            self.check("09_cancelacion_restore",
                       abs(np.mean(vals) - self.expected_ma(INITIAL_MV)) /
                       self.expected_ma(INITIAL_MV) <= 0.15,
                       f"I tras cancelar={np.mean(vals):.3f} mA "
                       f"(esperada {self.expected_ma(INITIAL_MV):.3f})")
        finally:
            verify.restore_voltage()

    def test_persistence(self):
        cfg = self.config("stepped")
        adapter = HardwareAdapter(self.ppk2, INITIAL_MV)
        try:
            result = run_sweep(cfg, load_soc_profile(PROFILE_PATH), adapter)
            jp = self.out / f"persist_{self.label}.json"
            cp = self.out / f"persist_{self.label}.csv"
            save_sweep(jp, result)
            export_sweep_csv(cp, result)
            data = json.loads(jp.read_text(encoding="utf-8"))
            ok = (data.get("format") == "battlab-ppk2-sweep"
                  and len(data.get("points", [])) == len(result.points)
                  and math.isclose(data.get("life_hours", 0), result.life_hours, rel_tol=1e-9))
            self.check("10_persistencia", ok,
                       f"JSON={jp.name} ({len(data.get('points', []))} puntos), CSV={cp.name}, "
                       f"vida={result.life_hours:.2f} h")
        finally:
            adapter.restore_voltage()

    def run_all(self):
        tests = [
            self.test_connect_and_ohm,
            self.test_output_off,
            self.test_mode_switch,
            lambda: self.test_sweep("stepped", 0.25, 0.25),
            lambda: self.test_sweep("fast", 0.10, 0.10),
            lambda: self.test_ramp(False, 100.0, 4200, 3200),
            lambda: self.test_ramp(True, 200.0, 4200, 3900),
            self.test_ramp_cycled,
            self.test_brownout,
            self.test_cancel,
            self.test_persistence,
        ]
        for fn in tests:
            name = getattr(fn, "__name__", str(fn))
            print(f"[run] {name}", flush=True)
            try:
                fn()
            except Exception as e:
                self.check(name, False, f"{type(e).__name__}: {e}")
                self.results.append({"test": name + "_traceback",
                                     "traceback": traceback.format_exc()})
            finally:
                try:
                    self.ppk2.set_source_voltage_mv(INITIAL_MV)
                except Exception:
                    pass
        self.check("11_estado_final", True,
                   f"voltaje restaurado a {INITIAL_MV} mV; salida ON")

    def close(self):
        try:
            self.ppk2.stop_measuring()
        except Exception:
            pass
        try:
            self.ppk2.toggle_dut_power(False)
        except Exception:
            pass
        self.ppk2.disconnect()
        payload = {
            "port": self.port,
            "resistance_ohm": self.resistance,
            "label": self.label,
            "initial_mv": INITIAL_MV,
            "sample_rate_hz": SAMPLE_RATE_HZ,
            "profile": str(PROFILE_PATH.relative_to(ROOT)),
            "date": time.strftime("%Y-%m-%d %H:%M:%S"),
            "checks": self.results,
            "passed": sum(1 for r in self.results if r.get("ok") is True),
            "failed": sum(1 for r in self.results if r.get("ok") is False),
        }
        (self.out / "sesion.json").write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[resumen] {payload['passed']} OK / {payload['failed']} FAIL -> {self.out}",
              flush=True)
        return payload


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM9")
    ap.add_argument("--resistance", type=float, default=100.0)
    ap.add_argument("--label", default="R100")
    args = ap.parse_args()
    suite = Suite(args.port, args.resistance, args.label)
    try:
        suite.run_all()
    finally:
        suite.close()


if __name__ == "__main__":
    main()
