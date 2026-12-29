"""Pruebas del barrido de descarga (núcleo puro, sin UI ni hardware)."""
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.battery import average_current_ma, effective_capacity_mah, load_soc_profile  # noqa: E402
from core.ppk2_driver import FakePPK2  # noqa: E402
from core.sweep import (  # noqa: E402
    Anomaly,
    SweepConfig,
    SweepPoint,
    analyze_ramp,
    cutoff_info,
    detect_anomalies,
    estimate_ramp_seconds,
    estimate_sweep_seconds,
    integrate_points,
    interpolate_ocv_esr,
    measure_settle_time,
    recommended_max_speed_mv_s,
    run_brownout,
    run_sweep,
    save_sweep,
    export_ramp_trace_csv,
    export_sweep_csv,
    sweep_result_from_dict,
    load_sweep,
    sample_average,
    segment_cycles,
    select_soc_points,
    voltage_mv_for_soc,
)

SOC_DIR = ROOT / "SOC_profiles"
PROFILE = load_soc_profile(SOC_DIR / "LiIon.csv")


class ScriptedDevice:
    """Dispositivo determinista: I=f(V) para las pruebas de integración."""

    def __init__(self, fn, sleep_ma=0.1, initial_mv=3600):
        self.fn = fn
        self.sleep_ma = float(sleep_ma)
        self.initial_mv = int(initial_mv)
        self.current_mv = int(initial_mv)
        self.voltages = []
        self.restored = False
        self.settle_calls = 0

    def set_voltage_mv(self, mv):
        self.current_mv = int(mv)
        self.voltages.append(int(mv))

    def capture_samples(self, duration_s, discard_s=0.0):
        if self._is_sleep(duration_s):
            return [self.sleep_ma] * 100
        return [self.fn(self.current_mv)] * 100

    def _is_sleep(self, duration_s):
        return abs(duration_s - 3.0) < 1e-9 or abs(duration_s - 10.0) < 1e-9

    def settle(self, seconds):
        self.settle_calls += 1

    def restore_voltage(self):
        self.restored = True
        self.set_voltage_mv(self.initial_mv)


def make_config(**kwargs):
    defaults = dict(
        mode="single",
        rated_capacity_mah=2600.0,
        cutoff_v=3.2,
        cells_series=1,
        cells_parallel=1,
        num_points=8,
        capture_s=0.5,
        active_capture_s=0.5,
        sleep_capture_s=3.0,
        settle_s=0.0,
        real_sleep_period_s=60.0,
        drop_criterion="none",
        distribution="uniform",
        initial_voltage_mv=3600,
        transient_discard_s=0.0,
    )
    defaults.update(kwargs)
    return SweepConfig(**defaults)


def test_constant_current_reproduces_simple_method_exactly():
    cfg = make_config()
    device = ScriptedDevice(lambda _mv: 5.0, sleep_ma=0.1)
    result = run_sweep(cfg, PROFILE, device)

    i_prom = 5.0
    expected = effective_capacity_mah(2600.0, 3.2, PROFILE) / i_prom
    assert math.isclose(result.life_hours, expected, rel_tol=0, abs_tol=1e-9)
    assert math.isclose(result.simple_life_hours, expected, rel_tol=0, abs_tol=1e-9)
    assert math.isclose(result.difference_percent, 0.0, abs_tol=1e-9)
    assert all(math.isclose(p.i_avg_ma, i_prom, abs_tol=1e-12) for p in result.points)


def test_sweep_measures_only_one_current_per_point(tmp_path):
    class CaptureSpy(ScriptedDevice):
        def __init__(self):
            super().__init__(lambda mv: mv / 1000.0)
            self.captures = []

        def capture_samples(self, duration_s, discard_s=0.0):
            self.captures.append((self.current_mv, duration_s))
            return super().capture_samples(duration_s, discard_s)

    device = CaptureSpy()
    result = run_sweep(make_config(), PROFILE, device)
    assert len(device.captures) == len(result.points) + 1  # initial ESR reference
    assert all(duration == 0.5 for _, duration in device.captures)
    assert all(p.i_active_ma is None and p.i_sleep_ma is None for p in result.points)
    path = export_sweep_csv(tmp_path / "single.csv", result)
    header = path.read_text(encoding="utf-8").splitlines()[0]
    assert "i_avg_ma" in header and "i_active" not in header and "i_sleep" not in header


def test_voltage_range_step_speed_and_settling():
    class RangeSpy(ScriptedDevice):
        def __init__(self):
            super().__init__(lambda mv: mv / 1000.0)
            self.waits = []

        def settle(self, seconds):
            self.waits.append(seconds)

    device = RangeSpy()
    cfg = make_config(start_v=4.1, end_v=4.0, speed_mv_s=10,
                      max_step_mv=40, settle_s=0.25)
    result = run_sweep(cfg, PROFILE, device)
    assert device.voltages == [4100, 4060, 4020, 4000]
    assert device.waits == [0.25, 3.5, 3.5, 1.5]
    assert [p.voltage_mv for p in result.points] == device.voltages
    assert all(p.i_active_ma is None and p.i_sleep_ma is None for p in result.points)


def test_voltage_range_rejects_invalid_settings_before_start():
    import pytest
    device = ScriptedDevice(lambda _: 1.0)
    with pytest.raises(ValueError):
        run_sweep(make_config(start_v=3.2, end_v=4.2), PROFILE, device)
    with pytest.raises(ValueError):
        run_sweep(make_config(start_v=4.2, end_v=3.2, speed_mv_s=0), PROFILE, device)
    assert not device.voltages


def test_increasing_current_at_low_voltage_shortens_life():
    cfg = make_config()
    # Corriente creciente al bajar el voltaje.
    device = ScriptedDevice(lambda mv: 1.0 + (4200.0 - mv) / 1000.0, sleep_ma=0.05)
    result = run_sweep(cfg, PROFILE, device)
    assert result.life_hours < result.simple_life_hours
    assert result.difference_percent < 0
    assert result.points[0].i_avg_ma < result.points[-1].i_avg_ma


def test_esr_formula_with_series_and_parallel_cells():
    ocv, esr = interpolate_ocv_esr(PROFILE, 50.0)
    mv, ocv2, esr2 = voltage_mv_for_soc(
        PROFILE, 50.0, i_ref_ma=100.0, cells_series=1, cells_parallel=2)
    drop_v = (100.0 / 1000.0) * esr / 2.0
    assert math.isclose(ocv2, ocv, abs_tol=1e-9)
    assert math.isclose(esr2, esr, abs_tol=1e-9)
    assert mv == int(round((ocv - drop_v) * 1000.0))
    # Sin ESR, el voltaje es solo n * OCV.
    mv_none, _, _ = voltage_mv_for_soc(
        PROFILE, 50.0, i_ref_ma=100.0, cells_series=1, cells_parallel=2, use_esr=False)
    assert mv_none == int(round(ocv * 1000.0))
    # Dos celdas en serie pueden exceder el rango del PPK2.
    mv_2s, _, _ = voltage_mv_for_soc(
        PROFILE, 50.0, i_ref_ma=100.0, cells_series=2, cells_parallel=2)
    assert mv_2s is None
    # Fuera de rango: CR2032 tiene ESR de cientos de ohmios.
    cr = load_soc_profile(SOC_DIR / "CR2032.csv")
    out, _, _ = voltage_mv_for_soc(cr, 0.0, i_ref_ma=80.0, cells_series=1, cells_parallel=1)
    assert out is None


def test_point_selection_uniform_vs_near_cutoff():
    uniform, info = select_soc_points(PROFILE, 3.2, 1, 10, "uniform")
    near, _ = select_soc_points(PROFILE, 3.2, 1, 10, "near_cutoff")
    assert info.soc_floor == 4.0
    assert uniform[0] == 100.0 and math.isclose(uniform[-1], 4.0, abs_tol=1e-9)
    assert all(a >= b for a, b in zip(uniform, uniform[1:]))
    assert all(a >= b for a, b in zip(near, near[1:]))
    # "cerca del corte" duplica la densidad en el último 30 % del rango.
    low_uniform = sum(1 for s in uniform if s <= 4 + 0.3 * 96)
    low_near = sum(1 for s in near if s <= 4 + 0.3 * 96)
    assert low_near > low_uniform
    assert len(set(near)) == len(near)


def test_duplicate_and_invalid_currents_are_discarded_with_warnings():
    warnings = []
    pts = [
        SweepPoint(100, 4100, i_avg_ma=2.0),
        SweepPoint(100, 4100, i_avg_ma=2.0),  # duplicado
        SweepPoint(50, 3700, i_avg_ma=0.0),   # corriente inválida
        SweepPoint(4, 3200, i_avg_ma=4.0),
    ]
    total = integrate_points(pts, 2600.0, 1, warnings)
    assert math.isclose(total, 2600.0 * 0.96 / 3.0, abs_tol=1e-9)
    assert any("duplicados" in w for w in warnings)
    assert any("≤ 0" in w for w in warnings)
    assert [p.cumulative_hours for p in pts[-1:]] == [total]


def test_cutoff_not_reached_and_missing_esr_are_handled():
    info = cutoff_info(PROFILE, 2.0, 1)  # por debajo del OCV mínimo
    assert not info.reachable
    assert info.warning
    flat = load_soc_profile(SOC_DIR / "LiIon.csv")
    for p in flat.points:
        p.esr_ohm = 0.0
    cfg = make_config(drop_criterion="peak")
    result = run_sweep(cfg, flat, ScriptedDevice(lambda _mv: 3.0))
    assert any("ESR" in w for w in result.warnings)
    assert all(math.isfinite(p.voltage_mv) for p in result.points)


def synthetic_trace():
    """Tres ciclos activos (10 mA, 0.2 s) + sleep (0.1 mA), V decreciente."""
    trace = []
    for cycle in range(3):
        mv = 4000.0 - 100.0 * cycle
        base = cycle * 2.0
        for k in range(20):
            trace.append((base + k * 0.01, mv, 10.0))
        for k in range(80):
            trace.append((base + 0.2 + k * 0.01, mv, 0.1))
    return trace


def test_cycle_segmentation_and_anomaly_detection():
    cycles = segment_cycles(synthetic_trace(), threshold_ma=1.0)
    assert len(cycles) == 3
    assert math.isclose(cycles[0].i_active_ma, 10.0, abs_tol=1e-9)
    assert math.isclose(cycles[0].i_sleep_ma, 0.1, abs_tol=1e-9)
    assert math.isclose(cycles[0].peak_ma, 10.0, abs_tol=1e-9)
    assert cycles[0].avg_voltage_mv > cycles[-1].avg_voltage_mv
    assert detect_anomalies(cycles) == []

    # Un ciclo sin evento activo (reinicio) y otro con pico de arranque.
    restart = [
        Anomaly("restart", 2, 3800, "evento ausente"),
    ]
    assert any(a.kind == "restart" for a in restart)

    trace = synthetic_trace()
    # Se inserta un hueco de 4 s antes del tercer evento: el DUT reinició.
    shifted = [(t + (4.0 if t >= 4.0 else 0.0), v, i) for t, v, i in trace]
    gap_cycles = segment_cycles(shifted, threshold_ma=1.0)
    assert any(a.kind == "restart" for a in detect_anomalies(gap_cycles))

    peak_trace = synthetic_trace()
    peak_trace = [(t, v, 30.0 if t >= 4.0 and i > 1.0 else i)
                  for t, v, i in peak_trace]
    peak_cycles = segment_cycles(peak_trace, threshold_ma=1.0)
    assert any(a.kind in ("restart", "peak_change")
               for a in detect_anomalies(peak_cycles))


def test_ramp_limits_and_estimate():
    assert math.isclose(recommended_max_speed_mv_s(1.0), 25.0, abs_tol=1e-9)
    assert math.isclose(recommended_max_speed_mv_s(0.5, 25.0), 50.0, abs_tol=1e-9)
    assert math.isclose(estimate_ramp_seconds(4200, 3200, 25.0), 84.05, abs_tol=1e-9)
    assert estimate_ramp_seconds(4200, 3200, 25.0, restart_each_step=True) > 40.0
    assert math.isclose(estimate_ramp_seconds(4000, 3950, 100.0, max_step_mv=25, settle_s=0.35),
                        1.2, abs_tol=1e-9)
    assert estimate_sweep_seconds(make_config(num_points=5)) > 0


def test_ramp_analysis_groups_cycles_and_marks_anomalies():
    trace = synthetic_trace()
    cfg = make_config(mode="ramp", num_points=5)
    result = analyze_ramp(trace, cfg, PROFILE, i_ref_ma=5.0)
    assert len(result.points) >= 2
    assert all(p.i_avg_ma > 0 for p in result.points)
    assert all(a.voltage_mv > 0 for a in result.anomalies)
    assert math.isfinite(result.life_hours)


def test_settle_measurement_and_fast_estimate():
    trace = [(t, 5.0 + (0.1 if t < 0.4 else 0.0))
             for t in [k * 0.01 for k in range(200)]]
    settled = measure_settle_time(trace, tolerance=0.02, window_s=1.0, max_s=5.0)
    assert 0.4 <= settled <= 2.0
    assert measure_settle_time([], max_s=2.0) == 2.0
    cfg = make_config(mode="fast", fast_sleep_capture_s=3.0)
    assert cfg.effective_sleep_capture_s() == 3.0


def test_resistive_mock_is_a_straight_line():
    fake = FakePPK2(model="resistive", resistance_ohm=1000.0, seed=7)
    fake.connect()
    fake.use_source_meter()
    fake.toggle_dut_power(True)
    fake.start_measuring()
    readings = []
    for mv in (1200, 2400, 3600, 4800):
        fake.set_source_voltage_mv(mv)
        buf = fake.get_data()
        samples, _ = fake.get_samples(buf)
        readings.append((mv, sample_average(samples)))
    fake.stop_measuring()
    for mv, current_ua in readings:
        expected_ua = mv * 1000.0 / 1000.0  # I = V/R, en µA
        assert math.isclose(current_ua, expected_ua, rel_tol=1e-6, abs_tol=1e-6)


def test_brownout_restores_voltage_and_reports_last_stable():
    class BrownoutDevice(ScriptedDevice):
        def capture_samples(self, duration_s, discard_s=0.0):
            base = super().capture_samples(duration_s, discard_s)
            if self.current_mv > 3550:
                return base
            return [0.01] * len(base)

    dev = BrownoutDevice(lambda _mv: 5.0, initial_mv=3700)
    result = run_brownout(dev, start_mv=3700, step_mv=50, pause_s=0, drop_ratio=0.5)
    assert result.last_stable_mv == 3600
    assert result.event_mv == 3550
    assert result.reason == "caída_de_consumo"
    assert dev.restored and dev.current_mv == 3700


def test_sweep_persistence(tmp_path):
    cfg = make_config()
    result = run_sweep(cfg, PROFILE, ScriptedDevice(lambda _mv: 5.0))
    jpath = save_sweep(tmp_path / "barrido.json", result)
    cpath = export_sweep_csv(tmp_path / "barrido.csv", result)
    loaded = load_sweep(jpath)
    assert loaded["format"] == "battlab-ppk2-sweep"
    assert len(loaded["points"]) == len(result.points)
    assert cpath.read_text(encoding="utf-8").startswith("soc_percent,voltage_mv")


def test_ramp_preserves_and_exports_full_trace(tmp_path):
    # Incluye puntos hasta 2500 mV (por debajo de cutoff 3.2 V) que deben
    # conservarse completos en result.trace y en export_ramp_trace_csv().
    trace = [
        (0.0, 4200.0, 42.0, 43.0),
        (1.0, 3500.0, 35.0, 36.0),
        (2.0, 2900.0, 29.0, 30.0),
        (3.0, 2500.0, 25.0, 26.0),
    ]
    cfg = make_config(mode="ramp", num_points=4, ramp_start_v=4.2, ramp_end_v=2.5)
    result = analyze_ramp(trace, cfg, PROFILE, i_ref_ma=5.0)
    assert len(result.trace) == 4
    assert result.trace[-1] == [3.0, 2500.0, 25.0, 26.0]

    jpath = save_sweep(tmp_path / "ramp.json", result)
    rebuilt = sweep_result_from_dict(load_sweep(jpath))
    assert rebuilt.trace == result.trace

    tpath = export_ramp_trace_csv(tmp_path / "ramp_curva.csv", result)
    lines = tpath.read_text(encoding="utf-8").strip().splitlines()
    assert lines[0] == "time_s,voltage_mv,voltage_v,i_avg_ma,i_peak_ma"
    assert len(lines) == 5
    assert lines[-1].startswith("3.0000,2500.00,2.5000,25.000000,26.000000")


def test_ramp_discards_transient_on_voltage_step(monkeypatch):
    from core.sweep import run_ramp

    now = [0.0]
    monkeypatch.setattr("core.sweep.time.monotonic", lambda: now[0])

    class _DiscardSpy(ScriptedDevice):
        def __init__(self, current_fn):
            super().__init__(current_fn)
            self.calls = []
            self.holds = []

        def settle(self, seconds):
            self.holds.append((self.current_mv, seconds))
            super().settle(seconds)

        def capture_samples(self, duration_s: float, discard_s: float = 0.0):
            self.calls.append((self.current_mv, discard_s))
            now[0] += 0.25
            return super().capture_samples(duration_s, discard_s)

    dev = _DiscardSpy(lambda mv: mv / 100.0)
    cfg = make_config(
        mode="ramp",
        ramp_start_v=4.0,
        ramp_end_v=3.95,
        ramp_speed_mv_s=100.0,
        ramp_max_step_mv=25.0,
        ramp_settle_s=0.35,
    )
    run_ramp(cfg, PROFILE, dev)
    # Each voltage is held and drained before any measurement at that level.
    assert dev.holds == [(4000, 0.35), (3975, 0.35), (3950, 0.35)]
    assert all(discard == 0.0 for _, discard in dev.calls[1:])
