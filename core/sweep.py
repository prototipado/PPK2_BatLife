"""Battery discharge sweep: SOC/OCV/ESR curve, integration and ramp analysis.

Pure logic module: no tkinter, no matplotlib, no hardware imports. The UI owns
threads and the PPK2 adapter; this module only does calculations and drives a
minimal ``SweepDevice`` interface.

Key design decisions (validated against the shipped code):

* ``effective_capacity_mah()`` in :mod:`core.battery` uses ``soc_at_cutoff()``,
  an integer count of profile rows below the cutoff.  The sweep uses that same
  integer as the lower SOC bound so that a constant ``I_prom(V)`` reproduces
  ``capacidad_efectiva / I_prom`` exactly (see tests).
* ESR is in ohms and current in mA: ``drop_v = I_mA / 1000 * ESR / n_parallel``.
  Missing/zero ESR is treated as 0 with a warning.
* ``I_prom`` always uses the existing time-weighted formula, with the *real*
  DUT sleep period supplied analytically (never waited for).
* ppk2-api 0.9.2 ``set_source_voltage()`` merely writes ``REGULATOR_SET``; it
  does not stop measuring.  Voltage changes during a capture are therefore
  supported; the caller discards the transient after each change.  A
  stop/restart micro-step mode is kept as a compatibility/safety option.
"""
from __future__ import annotations

import bisect
import csv
import json
import math
import time
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Protocol, Sequence, Tuple

from .battery import SocProfile, average_current_ma, effective_capacity_mah, load_soc_profile, soc_at_cutoff

MIN_VOLTAGE_MV = 800
MAX_VOLTAGE_MV = 5000
DEFAULT_SETTLE_S = 2.0
DEFAULT_MAX_STEP_MV = 25.0
DEFAULT_RAMP_SPEED_MV_S = 5.0


class SweepCancelled(RuntimeError):
    """Raised when the user cancels a sweep; callers must restore the output."""


class SweepDevice(Protocol):
    """Minimal device interface used by the sweep controller."""

    def set_voltage_mv(self, mv: int) -> None: ...

    def capture_samples(self, duration_s: float, discard_s: float = 0.0) -> Sequence[float]: ...

    def settle(self, seconds: float) -> None: ...

    def restore_voltage(self) -> None: ...


# ---------------------------------------------------------------------------
# Profile helpers
# ---------------------------------------------------------------------------

def load_sweep_profile(path: str | Path) -> Tuple[SocProfile, List[str]]:
    """Load a profile, tolerating a missing ESR column (uses ESR = 0).

    Returns (profile, warnings).  ``core.battery.load_soc_profile`` is used
    first so the normal three-column format behaves exactly as before.
    """
    warnings: List[str] = []
    profile = load_soc_profile(path)
    if profile.points:
        zeros = [p for p in profile.points if not math.isfinite(p.esr_ohm) or p.esr_ohm <= 0]
        if len(zeros) == len(profile.points):
            warnings.append("ESR faltante o cero en todo el perfil: se usa ESR = 0 Ω.")
        elif zeros:
            warnings.append(f"ESR faltante o cero en {len(zeros)} puntos: se usa ESR = 0 Ω.")
        return profile, warnings

    # Fallback for two-column CSVs: SOC,OCV only.
    path = Path(path)
    points = []
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        for _ in range(3):
            next(reader, None)
        for row in reader:
            if len(row) < 2:
                continue
            try:
                soc = int(float(row[0]))
                ocv = float(row[1])
            except (TypeError, ValueError):
                continue
            esr = 0.0
            if len(row) >= 3:
                try:
                    esr = float(row[2])
                except (TypeError, ValueError):
                    esr = 0.0
            from .battery import SocPoint
            points.append(SocPoint(soc_percent=soc, ocv_v=ocv, esr_ohm=esr))
    if not points:
        raise ValueError(f"El perfil {path.name} no tiene filas de datos válidas.")
    warnings.append("ESR faltante en el CSV: se usa ESR = 0 Ω.")
    return SocProfile(name=profile.name or path.stem, capacity_header=profile.capacity_header,
                      points=points, source_path=path), warnings


def _sorted_points(profile: SocProfile):
    return sorted(profile.points, key=lambda p: p.soc_percent)


def interpolate_ocv_esr(profile: SocProfile, soc_percent: float) -> Tuple[float, float]:
    """Linearly interpolate OCV and ESR at an arbitrary SOC percentage."""
    pts = _sorted_points(profile)
    if not pts:
        raise ValueError("El perfil SOC está vacío.")
    socs = [p.soc_percent for p in pts]
    if soc_percent <= socs[0]:
        return float(pts[0].ocv_v), float(pts[0].esr_ohm)
    if soc_percent >= socs[-1]:
        return float(pts[-1].ocv_v), float(pts[-1].esr_ohm)
    idx = bisect.bisect_right(socs, soc_percent)
    lo, hi = pts[idx - 1], pts[idx]
    span = float(hi.soc_percent - lo.soc_percent)
    frac = 0.0 if span <= 0 else (soc_percent - lo.soc_percent) / span
    ocv = float(lo.ocv_v) + frac * (float(hi.ocv_v) - float(lo.ocv_v))
    esr = float(lo.esr_ohm) + frac * (float(hi.esr_ohm) - float(lo.esr_ohm))
    return ocv, esr


@dataclass
class CutoffInfo:
    """SOC floor used for integration plus the interpolated crossing point."""

    soc_floor: float
    soc_interpolated: Optional[float]
    per_cell_cutoff_v: float
    reachable: bool
    warning: Optional[str] = None


def cutoff_info(profile: SocProfile, cutoff_v: float, cells_series: int = 1) -> CutoffInfo:
    """Resolve the DUT cutoff into a per-cell SOC floor.

    ``soc_floor`` uses ``soc_at_cutoff`` so integration matches the existing
    effective-capacity calculation.  ``soc_interpolated`` is informational.
    """
    cells_series = max(1, int(cells_series))
    per_cell = float(cutoff_v) / cells_series
    pts = _sorted_points(profile)
    soc_floor = float(soc_at_cutoff(profile, per_cell))

    crossing: Optional[float] = None
    warning: Optional[str] = None
    reachable = True
    for lo, hi in zip(pts, pts[1:]):
        v0, v1 = float(lo.ocv_v), float(hi.ocv_v)
        if (v0 - per_cell) * (v1 - per_cell) <= 0 and v0 != v1:
            crossing = float(lo.soc_percent) + (per_cell - v0) * (
                hi.soc_percent - lo.soc_percent) / (v1 - v0)
            break
    if pts and float(pts[0].ocv_v) >= per_cell:
        reachable = False
        warning = "El corte está por debajo del OCV mínimo del perfil: se usa el rango SOC 100→0 %."
        soc_floor = float(pts[0].soc_percent)
    elif pts and float(pts[-1].ocv_v) < per_cell:
        warning = "El corte está por encima del OCV máximo: no queda capacidad utilizable."
        soc_floor = float(pts[-1].soc_percent)
        reachable = False
    return CutoffInfo(soc_floor=soc_floor, soc_interpolated=crossing,
                      per_cell_cutoff_v=per_cell, reachable=reachable, warning=warning)


def _dedupe_desc(values: Sequence[float], tolerance: float = 1e-6) -> List[float]:
    out: List[float] = []
    for value in sorted((float(v) for v in values), reverse=True):
        if not out or abs(value - out[-1]) > tolerance:
            out.append(value)
    return out


def select_soc_points(
    profile: SocProfile,
    cutoff_v: float,
    cells_series: int = 1,
    num_points: int = 10,
    distribution: str = "uniform",
) -> Tuple[List[float], CutoffInfo]:
    """Choose SOC samples from 100 % down to the cutoff SOC.

    ``distribution='near_cutoff'`` puts about 60 % of the points in the lowest
    30 % of the remaining SOC range.
    """
    info = cutoff_info(profile, cutoff_v, cells_series)
    count = max(2, int(num_points))
    start = float(max(p.soc_percent for p in profile.points)) if profile.points else 100.0
    floor = min(info.soc_floor, start)
    if floor >= start - 1e-9:
        return [start], info

    span = start - floor
    if str(distribution).lower() in ("near_cutoff", "near-cutoff", "cerca_corte"):
        if count < 4:
            raw = [floor + span * k / (count - 1) for k in range(count)]
        else:
            n_low = max(2, int(round(count * 0.6)))
            n_high = count - n_low
            boundary = floor + 0.3 * span
            low = [floor + (boundary - floor) * k / (n_low - 1) for k in range(n_low)]
            high = [boundary + (start - boundary) * k / n_high for k in range(1, n_high + 1)]
            raw = low + high
    else:
        raw = [floor + span * k / (count - 1) for k in range(count)]
    return _dedupe_desc(raw), info


def voltage_mv_for_soc(
    profile: SocProfile,
    soc_percent: float,
    i_ref_ma: float,
    cells_series: int = 1,
    cells_parallel: int = 1,
    use_esr: bool = True,
    vmin_mv: int = MIN_VOLTAGE_MV,
    vmax_mv: int = MAX_VOLTAGE_MV,
) -> Tuple[Optional[int], float, float]:
    """Return (voltage_mV | None, OCV cell V, ESR ohm) for one SOC point.

    ``None`` means the requested voltage is outside the PPK2's 800-5000 mV
    range; the caller should skip the point and warn.
    """
    ocv, esr = interpolate_ocv_esr(profile, soc_percent)
    cells_parallel = max(1, int(cells_parallel))
    drop_v = (float(i_ref_ma) / 1000.0) * esr / cells_parallel if use_esr else 0.0
    mv = int(round(float(cells_series) * (ocv - drop_v) * 1000.0))
    if mv < vmin_mv or mv > vmax_mv:
        return None, ocv, esr
    return mv, ocv, esr


def soc_from_voltage(
    profile: SocProfile,
    voltage_mv: float,
    i_ref_ma: float,
    cells_series: int = 1,
    cells_parallel: int = 1,
    use_esr: bool = True,
) -> float:
    """Approximate SOC from a measured pack voltage (inverse of V_i formula).

    Scans a 0.25 % grid and returns the best match; OCV curves are monotonic
    enough for this to be stable on the shipped profiles.
    """
    pts = _sorted_points(profile)
    if not pts:
        return 0.0
    lo, hi = float(pts[0].soc_percent), float(pts[-1].soc_percent)
    best_soc, best_err = lo, float("inf")
    n = max(1, int((hi - lo) / 0.25))
    for k in range(n + 1):
        soc = lo + (hi - lo) * k / n
        mv, _ocv, _esr = voltage_mv_for_soc(
            profile, soc, i_ref_ma, cells_series, cells_parallel, use_esr,
            vmin_mv=-10**9, vmax_mv=10**9)
        err = abs(float(mv) - float(voltage_mv))
        if err < best_err:
            best_soc, best_err = soc, err
    return best_soc


# ---------------------------------------------------------------------------
# Configuration / results
# ---------------------------------------------------------------------------

@dataclass
class SweepConfig:
    """All sweep parameters.  Durations are seconds, currents mA, voltages V."""

    mode: str = "single"                  # legacy files may contain stepped/fast/ramp
    rated_capacity_mah: float = 2600.0
    cutoff_v: float = 3.2
    cells_series: int = 1
    cells_parallel: int = 1
    num_points: int = 10
    capture_s: float = 1.0
    start_v: Optional[float] = None
    end_v: Optional[float] = None
    speed_mv_s: float = 5.0
    max_step_mv: float = 25.0
    restart_each_step: bool = False
    active_capture_s: float = 1.0
    sleep_capture_s: float = 3.0
    settle_s: float = DEFAULT_SETTLE_S
    settle_auto: bool = False
    settle_max_s: float = 10.0
    settle_tolerance: float = 0.02
    settle_window_s: float = 1.0
    real_sleep_period_s: float = 60.0
    drop_criterion: str = "peak"          # peak | average | none
    distribution: str = "uniform"         # uniform | near_cutoff
    initial_voltage_mv: int = 3600
    transient_discard_s: float = 0.15
    vmin_mv: int = MIN_VOLTAGE_MV
    vmax_mv: int = MAX_VOLTAGE_MV
    fast_sleep_capture_s: float = 3.0
    # Ramp
    ramp_start_v: float = 4.2
    ramp_end_v: float = 3.2
    ramp_speed_mv_s: float = DEFAULT_RAMP_SPEED_MV_S
    ramp_max_step_mv: float = DEFAULT_MAX_STEP_MV
    ramp_active_period_s: float = 1.0
    ramp_settle_s: float = 2.0            # hold and drain samples after each V step
    ramp_restart_each_step: bool = False  # fallback for device-specific safety
    cycle_threshold_ma: float = 1.0
    # Brownout discovery
    brownout_step_mv: int = 50
    brownout_pause_s: float = 3.0
    brownout_drop_ratio: float = 0.5

    def effective_sleep_capture_s(self) -> float:
        if str(self.mode).lower() == "fast":
            return max(0.05, float(self.fast_sleep_capture_s))
        return max(0.05, float(self.sleep_capture_s))


@dataclass
class SweepPoint:
    soc_percent: float
    voltage_mv: int
    ocv_v: float = 0.0
    esr_ohm: float = 0.0
    i_active_ma: Optional[float] = None
    i_sleep_ma: Optional[float] = None
    i_avg_ma: float = 0.0
    active_duration_s: float = 0.0
    sleep_duration_s: float = 0.0
    segment_hours: float = 0.0
    cumulative_hours: float = 0.0
    anomalies: List[str] = field(default_factory=list)


@dataclass
class Anomaly:
    kind: str                  # restart | peak_change | duration_change | sleep_level
    cycle_index: int
    voltage_mv: float
    detail: str = ""


@dataclass
class Cycle:
    index: int
    start_s: float
    end_s: float
    active_start_s: float
    active_end_s: float
    avg_voltage_mv: float
    i_active_ma: float
    i_sleep_ma: float
    peak_ma: float
    active_duration_s: float
    sleep_duration_s: float
    duration_s: float
    anomalies: List[str] = field(default_factory=list)


@dataclass
class BrownoutResult:
    initial_mv: int
    last_stable_mv: int
    event_mv: Optional[int]
    reason: str
    trace: List[Tuple[float, int, float]] = field(default_factory=list)


@dataclass
class SweepResult:
    mode: str
    points: List[SweepPoint]
    warnings: List[str]
    life_hours: float
    life_days: float
    simple_life_hours: float
    simple_life_days: float
    difference_percent: float
    effective_capacity_mah: float
    i_ref_ma: float
    cutoff: CutoffInfo
    config: SweepConfig
    profile_name: str = ""
    profile_file: str = ""
    anomalies: List[Anomaly] = field(default_factory=list)
    trace: List[List[float]] = field(default_factory=list)  # [time_s, voltage_mv, i_avg_ma, i_peak_ma]

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        if self.mode == "single":
            for point in data["points"]:
                for key in ("i_active_ma", "i_sleep_ma", "active_duration_s", "sleep_duration_s"):
                    point.pop(key, None)
            for key in ("active_capture_s", "sleep_capture_s", "real_sleep_period_s",
                        "fast_sleep_capture_s", "ramp_start_v", "ramp_end_v",
                        "ramp_speed_mv_s", "ramp_max_step_mv", "ramp_active_period_s",
                        "ramp_settle_s", "ramp_restart_each_step", "cycle_threshold_ma"):
                data["config"].pop(key, None)
        data["format"] = "battlab-ppk2-sweep"
        data["version"] = 1
        data["battery"] = {
            "rated_capacity_mah": self.config.rated_capacity_mah,
            "cells_series": self.config.cells_series,
            "cells_parallel": self.config.cells_parallel,
            "dut_cutoff_v": self.config.cutoff_v,
        }
        return data


def sweep_result_from_dict(data: Dict[str, Any]) -> SweepResult:
    """Rebuild a :class:`SweepResult` from ``to_dict()``/saved JSON."""
    raw_cfg = dict(data.get("config") or {})
    cfg_fields = {f.name for f in fields(SweepConfig)}
    config = SweepConfig(**{k: v for k, v in raw_cfg.items() if k in cfg_fields})
    raw_cut = dict(data.get("cutoff") or {})
    cut_fields = {f.name for f in fields(CutoffInfo)}
    cutoff = CutoffInfo(**{k: v for k, v in raw_cut.items() if k in cut_fields})

    pt_fields = {f.name for f in fields(SweepPoint)}
    points = []
    for raw in data.get("points") or []:
        values = {k: v for k, v in raw.items() if k in pt_fields}
        values["anomalies"] = list(values.get("anomalies") or [])
        points.append(SweepPoint(**values))

    anomalies = [Anomaly(**{k: a[k] for k in ("kind", "cycle_index", "voltage_mv", "detail")
                            if k in a})
                 for a in (data.get("anomalies") or [])]
    trace_rows = []
    for row in (data.get("trace") or []):
        if len(row) >= 3:
            t = float(row[0])
            v = float(row[1])
            ia = float(row[2])
            ip = float(row[3]) if len(row) >= 4 else ia
            trace_rows.append([t, v, ia, ip])
    return SweepResult(
        mode=str(data.get("mode", config.mode)),
        points=points,
        warnings=list(data.get("warnings") or []),
        life_hours=float(data.get("life_hours", 0.0)),
        life_days=float(data.get("life_days", 0.0)),
        simple_life_hours=float(data.get("simple_life_hours", 0.0)),
        simple_life_days=float(data.get("simple_life_days", 0.0)),
        difference_percent=float(data.get("difference_percent", 0.0)),
        effective_capacity_mah=float(data.get("effective_capacity_mah", 0.0)),
        i_ref_ma=float(data.get("i_ref_ma", 0.0)),
        cutoff=cutoff,
        config=config,
        profile_name=str(data.get("profile_name", "")),
        profile_file=str(data.get("profile_file", "")),
        anomalies=anomalies,
        trace=trace_rows,
    )


# ---------------------------------------------------------------------------
# Sampling helpers
# ---------------------------------------------------------------------------

def _finite_values(samples: Sequence[float]) -> List[float]:
    out: List[float] = []
    for value in samples:
        try:
            v = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(v):
            out.append(v)
    return out


def sample_peak(samples: Sequence[float]) -> float:
    vals = _finite_values(samples)
    return max(vals) if vals else 0.0


def sample_average(samples: Sequence[float]) -> float:
    vals = _finite_values(samples)
    return sum(vals) / len(vals) if vals else 0.0


def reference_current(samples: Sequence[float], criterion: str) -> float:
    """I_ref for the OCV drop: peak, average or none (0)."""
    c = str(criterion).lower()
    if c in ("none", "ninguna", "no", "false"):
        return 0.0
    if c in ("average", "avg", "promedio", "mean"):
        return sample_average(samples)
    return sample_peak(samples)


def measure_settle_time(
    trace: Sequence[Tuple[float, float]],
    tolerance: float = 0.02,
    window_s: float = 1.0,
    max_s: Optional[float] = None,
) -> float:
    """Time until current varies < 2 % during a 1 s window.

    ``trace`` is a sequence of (time_s, current_mA) pairs starting at the
    voltage change.  Returns ``max_s`` if the current never settles.
    """
    pts = sorted((float(t), float(i)) for t, i in trace if math.isfinite(float(i)))
    if not pts:
        return float(max_s if max_s is not None else DEFAULT_SETTLE_S)
    limit = float(max_s if max_s is not None else pts[-1][0])
    for k, (t, _i) in enumerate(pts):
        if t > limit:
            break
        start = t - float(window_s)
        window = [(tt, i) for tt, i in pts[:k + 1] if tt >= start]
        if len(window) < 3 or window[-1][0] - window[0][0] < 0.9 * float(window_s):
            continue
        values = [i for _tt, i in window]
        mean = sum(values) / len(values)
        spread = max(values) - min(values)
        if mean > 0 and spread <= float(tolerance) * mean:
            return max(0.0, t)
    return limit


# ---------------------------------------------------------------------------
# Integration
# ---------------------------------------------------------------------------

def integrate_points(
    points: List[SweepPoint],
    rated_capacity_mah: float,
    cells_parallel: int = 1,
    warnings: Optional[List[str]] = None,
) -> float:
    """Integrate dQ = C*n_par*dSOC/100 over t = dQ / I_mid.

    ``I_mid`` is the mean of the two endpoint currents.  Points with I <= 0
    are skipped with a warning.  Mutates ``segment_hours``/``cumulative_hours``.
    """
    warnings = warnings if warnings is not None else []
    usable = [p for p in points if math.isfinite(p.i_avg_ma) and p.i_avg_ma > 0]
    skipped = len(points) - len(usable)
    if skipped:
        warnings.append(f"Se descartaron {skipped} puntos con corriente ≤ 0 o no válida.")
    usable.sort(key=lambda p: p.soc_percent, reverse=True)
    deduped: List[SweepPoint] = []
    for p in usable:
        if deduped and abs(p.soc_percent - deduped[-1].soc_percent) < 1e-6:
            continue
        deduped.append(p)
    if len(deduped) != len(usable):
        warnings.append("Se eliminaron puntos SOC duplicados.")

    total = 0.0
    points[:] = deduped
    for idx, point in enumerate(points):
        point.segment_hours = 0.0
        point.cumulative_hours = total
        if idx + 1 >= len(points):
            continue
        nxt = points[idx + 1]
        d_soc = point.soc_percent - nxt.soc_percent
        if d_soc <= 0:
            warnings.append("Tramo con SOC no decreciente: se omite.")
            continue
        i_mid = (point.i_avg_ma + nxt.i_avg_ma) / 2.0
        if i_mid <= 0:
            warnings.append("Tramo con corriente media ≤ 0: se omite.")
            continue
        dq_mah = float(rated_capacity_mah) * max(1, int(cells_parallel)) * d_soc / 100.0
        hours = dq_mah / i_mid
        point.segment_hours = hours
        total += hours
    if points:
        points[-1].cumulative_hours = total
    return total


def _simple_life_hours(config: SweepConfig, profile: SocProfile, i_avg_ma: float) -> float:
    eff_cell = effective_capacity_mah(
        config.rated_capacity_mah, config.cutoff_v / max(1, int(config.cells_series)), profile)
    eff_pack = eff_cell * max(1, int(config.cells_parallel))
    if i_avg_ma <= 0:
        return float("inf")
    return eff_pack / i_avg_ma


def _finalize_result(
    config: SweepConfig,
    profile: SocProfile,
    points: List[SweepPoint],
    warnings: List[str],
    i_ref_ma: float,
    cutoff: CutoffInfo,
    anomalies: Optional[List[Anomaly]] = None,
) -> SweepResult:
    life_hours = integrate_points(points, config.rated_capacity_mah,
                                  config.cells_parallel, warnings)
    # The simple method uses the first measured weighted current (initial
    # capture when no point survived).
    i_simple = points[0].i_avg_ma if points and points[0].i_avg_ma > 0 else i_ref_ma
    simple = _simple_life_hours(config, profile, i_simple)
    diff = 0.0
    if math.isfinite(simple) and simple > 0:
        diff = (life_hours - simple) / simple * 100.0
    return SweepResult(
        mode=str(config.mode),
        points=list(points),
        warnings=list(dict.fromkeys(warnings)),
        life_hours=life_hours,
        life_days=life_hours / 24.0,
        simple_life_hours=simple,
        simple_life_days=simple / 24.0,
        difference_percent=diff,
        effective_capacity_mah=effective_capacity_mah(
            config.rated_capacity_mah, cutoff.per_cell_cutoff_v, profile
        ) * max(1, int(config.cells_parallel)),
        i_ref_ma=i_ref_ma,
        cutoff=cutoff,
        config=config,
        profile_name=profile.name,
        profile_file=(profile.source_path.name if profile.source_path else ""),
        anomalies=list(anomalies or []),
    )


# ---------------------------------------------------------------------------
# Controller: stepped / fast
# ---------------------------------------------------------------------------

def _begin_session(device: SweepDevice) -> None:
    """Open one continuous measurement session when the adapter supports it."""
    begin = getattr(device, "begin_session", None)
    if callable(begin):
        begin()


def _end_session(device: SweepDevice) -> None:
    end = getattr(device, "end_session", None)
    if callable(end):
        end()


def estimate_sweep_seconds(config: SweepConfig, num_points: Optional[int] = None) -> float:
    """Estimated duration of one current capture per voltage level."""
    if config.start_v is not None and config.end_v is not None:
        levels = voltage_sweep_levels(config)
        hold = max(0.0, config.settle_s) + config.capture_s + config.transient_discard_s
        speed = max(1e-9, config.speed_mv_s)
        return hold + sum(max(hold, abs(a - b) / speed)
                          for a, b in zip(levels, levels[1:]))
    count = int(num_points if num_points is not None else config.num_points)
    per_point = config.settle_s + config.capture_s + config.transient_discard_s + 0.05
    return float(config.capture_s + config.transient_discard_s + 0.2 + count * per_point)


def voltage_sweep_levels(config: SweepConfig) -> List[int]:
    """Voltage setpoints, including both endpoints and a possibly shorter last step."""
    if config.start_v is None or config.end_v is None:
        raise ValueError("Define el voltaje de inicio y fin.")
    start = int(round(config.start_v * 1000))
    end = int(round(config.end_v * 1000))
    if not config.vmin_mv <= end < start <= config.vmax_mv:
        raise ValueError("Inicio y fin deben estar dentro del rango del PPK2, con inicio mayor que fin.")
    if not math.isfinite(config.speed_mv_s) or config.speed_mv_s <= 0:
        raise ValueError("La velocidad debe ser mayor que cero.")
    if not math.isfinite(config.max_step_mv) or config.max_step_mv < 1:
        raise ValueError("El paso debe ser de al menos 1 mV.")
    step = int(config.max_step_mv)
    return list(range(start, end, -step)) + [end]


def _run_voltage_sweep(config: SweepConfig, profile: SocProfile, device: SweepDevice,
                       cancel: Optional[Callable[[], bool]],
                       progress: Optional[Callable[[Dict[str, Any]], None]]) -> SweepResult:
    levels = voltage_sweep_levels(config)
    cutoff = cutoff_info(profile, config.cutoff_v, config.cells_series)
    warnings = [cutoff.warning] if cutoff.warning else []
    points: List[SweepPoint] = []
    i_ref = 0.0
    use_esr = str(config.drop_criterion).lower() not in ("none", "ninguna", "no", "false")
    estimate = estimate_sweep_seconds(config)
    started = time.monotonic()

    def emit(payload):
        if progress:
            progress(payload)

    def check_cancel():
        if cancel and cancel():
            raise SweepCancelled("Barrido cancelado por el usuario.")

    emit({"type": "start", "total_points": len(levels), "estimated_s": estimate})
    _begin_session(device)
    try:
        for index, mv in enumerate(levels):
            check_cancel()
            device.set_voltage_mv(mv)
            if index and config.restart_each_step and hasattr(device, "restart_measure"):
                device.restart_measure()  # type: ignore[attr-defined]
            wait = max(0.0, config.settle_s)
            if config.settle_auto and hasattr(device, "measure_settle"):
                wait = max(0.0, min(config.settle_max_s, float(device.measure_settle(  # type: ignore[attr-defined]
                    mv, config.settle_max_s, config.settle_tolerance, config.settle_window_s))))
            if index:
                travel = abs(levels[index - 1] - mv) / config.speed_mv_s
                wait = max(wait, travel - config.capture_s - config.transient_discard_s)
            device.settle(wait)
            check_cancel()
            samples = device.capture_samples(config.capture_s, config.transient_discard_s)
            current = sample_average(samples)
            if index == 0:
                i_ref = reference_current(samples, config.drop_criterion)
            if not math.isfinite(current) or current <= 0:
                warnings.append(f"{mv} mV: corriente no positiva o sin muestras; punto omitido.")
                continue
            soc = soc_from_voltage(profile, mv, i_ref, config.cells_series,
                                   config.cells_parallel, use_esr)
            ocv, esr = interpolate_ocv_esr(profile, soc)
            points.append(SweepPoint(soc_percent=soc, voltage_mv=mv, ocv_v=ocv,
                                     esr_ohm=esr, i_avg_ma=current))
            elapsed = time.monotonic() - started
            emit({"type": "point", "index": index, "total": len(levels), "soc": soc,
                  "voltage_mv": mv, "i_avg_ma": current, "elapsed_s": elapsed,
                  "remaining_s": max(0.0, estimate - elapsed)})
    finally:
        _end_session(device)
    # Keep measurements below cutoff visible while integrating only usable capacity.
    usable = [p for p in points if p.soc_percent >= cutoff.soc_floor]
    if points and (points[0].soc_percent < 99.75 or points[-1].soc_percent > cutoff.soc_floor + 0.25):
        warnings.append("El recorrido cubre solo parte del SOC utilizable; la vida integrada cubre ese tramo.")
    result = _finalize_result(config, profile, usable, warnings, i_ref, cutoff)
    for point in points:
        if point.soc_percent < cutoff.soc_floor:
            point.cumulative_hours = result.life_hours
    result.points = points
    emit({"type": "done", "result": result})
    return result


def run_sweep(
    config: SweepConfig,
    profile: SocProfile,
    device: SweepDevice,
    cancel: Optional[Callable[[], bool]] = None,
    progress: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> SweepResult:
    """Measure one mean current at each selected SOC voltage.

    The caller runs this in a worker thread and handles output restoration in
    ``finally``.  Cancellation raises :class:`SweepCancelled`.
    """
    config = replace(config, mode="single")
    if not profile.points:
        raise ValueError("El perfil SOC está vacío.")
    if config.start_v is not None or config.end_v is not None:
        return _run_voltage_sweep(config, profile, device, cancel, progress)

    def check_cancel():
        if cancel is not None and cancel():
            raise SweepCancelled("Barrido cancelado por el usuario.")

    def emit(payload: Dict[str, Any]):
        if progress is not None:
            progress(payload)

    warnings: List[str] = []
    if not profile.points:
        raise ValueError("El perfil SOC está vacío.")
    use_esr = str(config.drop_criterion).lower() not in ("none", "ninguna", "no", "false")
    zeros = [p for p in profile.points if not math.isfinite(p.esr_ohm) or p.esr_ohm <= 0]
    if zeros and use_esr:
        warnings.append(f"ESR faltante o cero en {len(zeros)} puntos: se usa ESR = 0 Ω.")

    soc_values, cutoff = select_soc_points(
        profile, config.cutoff_v, config.cells_series, config.num_points, config.distribution)
    if cutoff.warning:
        warnings.append(cutoff.warning)

    _begin_session(device)
    try:
        # Reference current for the optional ESR voltage correction.
        device.set_voltage_mv(int(config.initial_voltage_mv))
        device.settle(0.2)
        initial = device.capture_samples(config.capture_s, config.transient_discard_s)
        i_ref = reference_current(initial, config.drop_criterion)
        if i_ref <= 0:
            warnings.append("I_ref ≤ 0: se usa 0 para el cálculo de caída por ESR.")

        total_estimate = estimate_sweep_seconds(config, len(soc_values))
        started = time.monotonic()
        points: List[SweepPoint] = []
        emit({"type": "start", "total_points": len(soc_values),
              "estimated_s": total_estimate, "i_ref_ma": i_ref})

        for index, soc in enumerate(soc_values):
            check_cancel()
            mv, ocv, esr = voltage_mv_for_soc(
                profile, soc, i_ref, config.cells_series, config.cells_parallel,
                use_esr, config.vmin_mv, config.vmax_mv)
            if mv is None:
                warnings.append(
                    f"SOC {soc:.1f} %: V calculado fuera de {config.vmin_mv}-{config.vmax_mv} mV; punto omitido.")
                emit({"type": "point_skipped", "index": index, "soc": soc,
                      "reason": "voltaje fuera de rango"})
                continue

            device.set_voltage_mv(mv)
            if config.settle_auto and hasattr(device, "measure_settle"):
                settle_used = float(device.measure_settle(  # type: ignore[attr-defined]
                    mv, config.settle_max_s, config.settle_tolerance, config.settle_window_s))
                settle_used = min(config.settle_max_s, max(0.0, settle_used))
                emit({"type": "settle", "index": index, "settle_s": settle_used})
                device.settle(settle_used)
            else:
                device.settle(config.settle_s)

            check_cancel()
            samples = device.capture_samples(config.capture_s, config.transient_discard_s)
            i_avg = sample_average(samples)
            if i_avg <= 0:
                warnings.append(f"SOC {soc:.1f} %: I_prom ≤ 0; punto descartado.")
                emit({"type": "point_skipped", "index": index, "soc": soc,
                      "voltage_mv": mv, "reason": "corriente no positiva"})
                continue

            point = SweepPoint(
                soc_percent=float(soc),
                voltage_mv=int(mv),
                ocv_v=float(ocv),
                esr_ohm=float(esr),
                i_active_ma=None,
                i_sleep_ma=None,
                i_avg_ma=float(i_avg),
                active_duration_s=0.0,
                sleep_duration_s=0.0,
            )
            points.append(point)
            elapsed = time.monotonic() - started
            emit({"type": "point", "index": index, "total": len(soc_values),
                  "soc": soc, "voltage_mv": mv, "i_avg_ma": i_avg,
                  "elapsed_s": elapsed,
                  "remaining_s": max(0.0, total_estimate - elapsed)})
    finally:
        _end_session(device)

    result = _finalize_result(config, profile, points, warnings, i_ref, cutoff)
    emit({"type": "done", "result": result})
    return result


# ---------------------------------------------------------------------------
# Ramp analysis
# ---------------------------------------------------------------------------

def recommended_max_speed_mv_s(active_period_s: float, max_step_mv: float = DEFAULT_MAX_STEP_MV) -> float:
    """Fastest suggested ramp: one maximum step per active DUT event."""
    period = float(active_period_s)
    if period <= 0:
        return float("inf")
    return float(max_step_mv) / period


def estimate_ramp_seconds(
    start_mv: float,
    end_mv: float,
    speed_mv_s: float,
    restart_each_step: bool = False,
    max_step_mv: float = DEFAULT_MAX_STEP_MV,
    settle_s: float = DEFAULT_SETTLE_S,
) -> float:
    delta = abs(float(start_mv) - float(end_mv))
    speed = max(1e-9, float(speed_mv_s))
    step = max(1, int(max_step_mv))
    full_steps, remainder = divmod(delta, step)
    minimum_hold = max(0.0, float(settle_s)) + 0.05
    return (minimum_hold + int(full_steps) * max(step / speed, minimum_hold)
            + (max(remainder / speed, minimum_hold) if remainder else 0.0))


def run_ramp(
    config: SweepConfig,
    profile: SocProfile,
    device: SweepDevice,
    cancel: Optional[Callable[[], bool]] = None,
    progress: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> SweepResult:
    """Measure a compressed discharge in voltage steps after settling.

    ``set_source_voltage()`` in ppk2-api 0.9.2 is safe while measuring, so the
    default keeps the measurement running. Each level is held and drained
    before measuring. Optionally restart measurement at each step.
    """
    def check_cancel():
        if cancel is not None and cancel():
            raise SweepCancelled("Rampa cancelada por el usuario.")

    def emit(payload: Dict[str, Any]):
        if progress is not None:
            progress(payload)

    if not profile.points:
        raise ValueError("El perfil SOC está vacío.")
    warnings: List[str] = []
    start_mv = int(round(float(config.ramp_start_v) * 1000.0))
    end_mv = int(round(float(config.ramp_end_v) * 1000.0))
    for label, value in (("inicio", start_mv), ("fin", end_mv)):
        if value < config.vmin_mv or value > config.vmax_mv:
            clamped = max(config.vmin_mv, min(config.vmax_mv, value))
            warnings.append(
                f"V de {label} fuera de rango ({value} mV); se usa {clamped} mV.")
            if label == "inicio":
                start_mv = clamped
            else:
                end_mv = clamped

    speed = abs(float(config.ramp_speed_mv_s))
    if speed <= 0:
        raise ValueError("La velocidad de rampa debe ser mayor que cero.")
    recommended = None

    max_step = max(1.0, float(config.ramp_max_step_mv))
    ramp_settle = max(0.0, float(config.ramp_settle_s))
    delta = float(end_mv - start_mv)
    total_estimate = estimate_ramp_seconds(
        start_mv, end_mv, speed, config.ramp_restart_each_step,
        max_step, ramp_settle) + config.active_capture_s + config.transient_discard_s
    direction = 1.0 if delta >= 0 else -1.0
    span = abs(delta)

    _begin_session(device)
    trace: List[Tuple[float, float, float, float]] = []
    try:
        device.set_voltage_mv(start_mv)
        device.settle(ramp_settle)
        initial = device.capture_samples(config.active_capture_s, config.transient_discard_s)
        i_ref = reference_current(initial, config.drop_criterion)
        if i_ref <= 0:
            warnings.append("I_ref ≤ 0: se usa 0 para el cálculo de caída por ESR.")
        emit({"type": "start", "mode": "ramp", "estimated_s": total_estimate,
              "i_ref_ma": i_ref, "speed_mv_s": speed,
              "recommended_mv_s": recommended,
              "warnings": list(warnings)})

        started = time.monotonic()
        current_mv = start_mv
        step_mv = max(1, int(max_step))
        while True:
            check_cancel()
            # Hold each programmed voltage while the regulator settles. The
            # remaining dwell sets the requested average slope.
            if trace or current_mv != start_mv:
                device.set_voltage_mv(current_mv)
                if config.ramp_restart_each_step and hasattr(device, "restart_measure"):
                    device.restart_measure()  # type: ignore[attr-defined]
                device.settle(ramp_settle)
            distance = abs(current_mv - start_mv) if not trace else abs(current_mv - trace[-1][1])
            dwell = max(0.05, distance / speed - ramp_settle)
            # Read bounded blocks to retain the observed current throughout
            # the hold without allocating a whole slow step of raw samples.
            remaining = dwell
            total, count, peak = 0.0, 0, float("-inf")
            while remaining > 1e-9:
                check_cancel()
                block_s = min(0.25, remaining)
                samples = device.capture_samples(block_s, 0.0)
                values = _finite_values(samples)
                if not values:
                    raise RuntimeError("La rampa no recibió muestras válidas después de estabilizar.")
                total += sum(values)
                count += len(values)
                peak = max(peak, max(values))
                remaining -= block_s
            trace.append((time.monotonic() - started, float(current_mv),
                          total / count, peak))
            elapsed = time.monotonic() - started
            done_mv = abs(current_mv - start_mv)
            pct = 100.0 * done_mv / span if span > 0 else 100.0
            emit({"type": "ramp_progress", "percent": min(100.0, pct),
                  "elapsed_s": elapsed,
                  "remaining_s": max(0.0, total_estimate - elapsed),
                  "voltage_mv": current_mv, "current_ma": trace[-1][2]})
            if span == 0 or done_mv >= span:
                break
            current_mv += int(direction) * min(step_mv, abs(end_mv - current_mv))
    finally:
        _end_session(device)

    result = analyze_ramp(trace, config, profile, i_ref)
    result.warnings = list(dict.fromkeys(warnings + result.warnings))
    emit({"type": "done", "result": result})
    return result


def _mean(values: Sequence[float]) -> float:
    vals = _finite_values(values)
    return sum(vals) / len(vals) if vals else 0.0


def _weighted_mean(values: Sequence[float], weights: Sequence[float]) -> float:
    pairs = [(float(v), max(0.0, float(w))) for v, w in zip(values, weights)
             if math.isfinite(float(v)) and math.isfinite(float(w)) and float(w) > 0]
    total = sum(w for _, w in pairs)
    return sum(v * w for v, w in pairs) / total if total > 0 else 0.0


def segment_cycles(
    trace: Sequence[Tuple[float, float, float]],
    threshold_ma: float = 1.0,
) -> List[Cycle]:
    """Split a (time_s, voltage_mV, current_mA) trace into active+sleep cycles.

    Rising/falling edges at ``threshold_ma`` delimit active events.  A cycle
    runs from one active event to the next, so it contains its following sleep
    period; the last cycle ends at the end of the trace.
    """
    # A 4th value, when present, is the peak current of the sampling window;
    # it preserves real event peaks without inflating the averaged I_active.
    data = [(float(row[0]), float(row[1]), float(row[2]),
             float(row[3]) if len(row) > 3 else float(row[2])) for row in trace]
    data.sort(key=lambda row: row[0])
    if not data:
        return []
    thr = float(threshold_ma)
    rises: List[int] = []
    falls: List[int] = []
    if data[0][2] >= thr:
        rises.append(0)
    for k in range(1, len(data)):
        prev, cur = data[k - 1][2], data[k][2]
        if prev < thr <= cur:
            rises.append(k)
        elif prev >= thr > cur:
            falls.append(k)

    windows: List[Tuple[int, Optional[int]]] = []
    for r in rises:
        f = next((x for x in falls if x > r), None)
        if f is None:
            f = len(data)  # active until the end, no sleep
        windows.append((r, f))

    cycles: List[Cycle] = []
    for idx, (r, f) in enumerate(windows):
        end = windows[idx + 1][0] if idx + 1 < len(windows) else len(data)
        end = max(end, f)
        active = data[r:f]
        sleep = data[f:end]
        if not active:
            continue
        i_active = _mean([row[2] for row in active])
        i_sleep = _mean([row[2] for row in sleep])
        peak = max((row[3] for row in active), default=0.0)
        cycles.append(Cycle(
            index=idx,
            start_s=data[r][0],
            end_s=data[min(end, len(data) - 1)][0],
            active_start_s=data[r][0],
            active_end_s=data[min(f, len(data) - 1)][0],
            avg_voltage_mv=_mean([row[1] for row in active + sleep]),
            i_active_ma=i_active,
            i_sleep_ma=i_sleep,
            peak_ma=peak,
            active_duration_s=(data[min(f, len(data) - 1)][0] - data[r][0]),
            sleep_duration_s=(data[min(end, len(data) - 1)][0]
                              - data[min(f, len(data) - 1)][0]),
            duration_s=(data[min(end, len(data) - 1)][0] - data[r][0]),
        ))
    return cycles


def detect_anomalies(
    cycles: Sequence[Cycle],
    restart_floor_ma: float = 0.2,
    restart_peak_ratio: float = 1.8,
    peak_change_ratio: float = 0.35,
    duration_change_ratio: float = 0.4,
    sleep_level_ratio: float = 0.5,
) -> List[Anomaly]:
    """Flag brownout-like restarts, shape changes and sleep-level changes."""
    out: List[Anomaly] = []
    gaps = [b.start_s - a.start_s for a, b in zip(cycles, cycles[1:]) if b.start_s > a.start_s]
    typical_gap = min(gaps) if gaps else 0.0
    for idx, cycle in enumerate(cycles):
        if idx == 0:
            continue
        prev = cycles[idx - 1]
        if (typical_gap > 0 and cycle.start_s - prev.start_s > typical_gap * 1.8
                and max(cycle.sleep_duration_s, prev.sleep_duration_s) > typical_gap * 1.2):
            out.append(Anomaly("restart", idx, cycle.avg_voltage_mv,
                               "evento activo ausente (posible reinicio)"))
            continue
        if cycle.peak_ma <= restart_floor_ma and prev.peak_ma > restart_floor_ma:
            out.append(Anomaly("restart", idx, cycle.avg_voltage_mv,
                               "caída brusca de corriente a ~0"))
            continue
        if (prev.peak_ma > 0 and cycle.peak_ma >= restart_peak_ratio * prev.peak_ma
                and prev.peak_ma <= restart_floor_ma * restart_peak_ratio):
            out.append(Anomaly("restart", idx, cycle.avg_voltage_mv,
                               "reaparición del patrón de arranque"))
            continue
        if prev.peak_ma > 0 and abs(cycle.peak_ma - prev.peak_ma) / prev.peak_ma > peak_change_ratio:
            out.append(Anomaly("peak_change", idx, cycle.avg_voltage_mv,
                               f"pico {cycle.peak_ma:.3f} mA vs {prev.peak_ma:.3f} mA"))
        if (prev.active_duration_s > 0
                and abs(cycle.active_duration_s - prev.active_duration_s) / prev.active_duration_s
                > duration_change_ratio):
            out.append(Anomaly("duration_change", idx, cycle.avg_voltage_mv,
                               f"duración activa {cycle.active_duration_s:.3f} s vs "
                               f"{prev.active_duration_s:.3f} s"))
        if (prev.i_sleep_ma > restart_floor_ma
                and abs(cycle.i_sleep_ma - prev.i_sleep_ma) / prev.i_sleep_ma > sleep_level_ratio):
            out.append(Anomaly("sleep_level", idx, cycle.avg_voltage_mv,
                               f"sleep {cycle.i_sleep_ma:.3f} mA vs {prev.i_sleep_ma:.3f} mA"))
    return out


def analyze_ramp(
    trace: Sequence[Tuple[float, float, float]],
    config: SweepConfig,
    profile: SocProfile,
    i_ref_ma: float,
) -> SweepResult:
    """Group observed ramp current by SOC and integrate the I(V) curve."""
    warnings: List[str] = []
    # A continuous load has no separately measured active or sleep states.
    anomalies: List[Anomaly] = []

    soc_values, cutoff = select_soc_points(
        profile, config.cutoff_v, config.cells_series, config.num_points, config.distribution)
    if cutoff.warning:
        warnings.append(cutoff.warning)

    # Use observed samples for ramp averages. Unlike stepped mode, the ramp
    # does not capture a separate, intentional sleep window at each voltage;
    # extrapolating every bin with the configured 1 s + 60 s duty cycle can
    # turn brief read gaps during voltage updates into a fictitious sleep load.
    sample_bins: Dict[int, List[Tuple[float, float, float]]] = {}
    n_bins = max(2, int(config.num_points))
    soc_span = max(1e-9, (100.0 - cutoff.soc_floor))

    ordered_full = sorted(
        (
            float(row[0]),
            float(row[1]),
            float(row[2]),
            float(row[3]) if len(row) >= 4 else float(row[2]),
        )
        for row in trace
        if len(row) >= 3 and all(math.isfinite(float(v)) for v in row[:3])
    )
    ordered_trace = [(r[0], r[1], r[2]) for r in ordered_full]
    intervals = [max(0.0, b[0] - a[0]) for a, b in zip(ordered_trace, ordered_trace[1:])]
    positive_intervals = sorted(dt for dt in intervals if dt > 0)
    default_weight = positive_intervals[len(positive_intervals) // 2] if positive_intervals else 1.0
    sample_weights = intervals + [default_weight]

    def bin_for_voltage(voltage_mv: float) -> int:
        soc = soc_from_voltage(profile, voltage_mv, i_ref_ma,
                               config.cells_series, config.cells_parallel,
                               use_esr=str(config.drop_criterion).lower()
                               not in ("none", "ninguna", "no", "false"))
        idx = int(round((100.0 - soc) / soc_span * n_bins))
        return max(0, min(n_bins, idx))

    for row, weight in zip(ordered_trace, sample_weights):
        sample_bins.setdefault(bin_for_voltage(row[1]), []).append((row[1], row[2], weight))

    points: List[SweepPoint] = []
    for bin_index in sorted(sample_bins, reverse=True):
        group = sample_bins[bin_index]
        voltages = [entry[0] for entry in group]
        currents = [entry[1] for entry in group]
        weights = [entry[2] for entry in group]
        avg_v = _weighted_mean(voltages, weights)
        i_avg = _weighted_mean(currents, weights)
        soc = soc_from_voltage(profile, avg_v, i_ref_ma, config.cells_series,
                               config.cells_parallel,
                               use_esr=str(config.drop_criterion).lower() not in ("none", "ninguna"))
        if soc < cutoff.soc_floor - 1e-6:
            continue
        ocv_v, esr_ohm = interpolate_ocv_esr(profile, soc)
        points.append(SweepPoint(
            soc_percent=float(soc),
            voltage_mv=int(round(avg_v)),
            ocv_v=float(ocv_v),
            esr_ohm=float(esr_ohm),
            i_active_ma=None,
            i_sleep_ma=None,
            i_avg_ma=float(i_avg),
            active_duration_s=0.0,
            sleep_duration_s=0.0,
            anomalies=[],
        ))
    points.sort(key=lambda p: p.soc_percent, reverse=True)
    result = _finalize_result(config, profile, points, warnings, i_ref_ma, cutoff, anomalies)
    # Keep the SOC selection for callers that want to compare ideal vs measured.
    result.anomalies = anomalies
    result.trace = [[t, v, ia, ip] for t, v, ia, ip in ordered_full]
    return result


# ---------------------------------------------------------------------------
# Brownout discovery
# ---------------------------------------------------------------------------

def run_brownout(
    device: SweepDevice,
    start_mv: int,
    step_mv: int = 50,
    pause_s: float = 3.0,
    drop_ratio: float = 0.5,
    capture_s: float = 0.3,
    cancel: Optional[Callable[[], bool]] = None,
    progress: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> BrownoutResult:
    """Lower the voltage until the DUT resets/collapses; restore on exit."""
    mv = int(start_mv)
    device.set_voltage_mv(mv)
    device.settle(pause_s)
    baseline = sample_average(device.capture_samples(capture_s, 0.05))
    trace: List[Tuple[float, int, float]] = []
    last_stable = mv
    event_mv: Optional[int] = None
    reason = "sin_evento"
    t = 0.0
    try:
        while mv > MIN_VOLTAGE_MV:
            if cancel is not None and cancel():
                reason = "cancelado"
                break
            mv = max(MIN_VOLTAGE_MV, mv - max(1, int(step_mv)))
            device.set_voltage_mv(mv)
            device.settle(pause_s)
            current = sample_average(device.capture_samples(capture_s, 0.05))
            trace.append((t, mv, current))
            t += pause_s + capture_s
            if progress is not None:
                progress({"type": "brownout_step", "voltage_mv": mv,
                          "current_ma": current, "baseline_ma": baseline})
            if current <= max(0.0, baseline * (1.0 - float(drop_ratio))):
                event_mv = mv
                reason = "caída_de_consumo"
                break
            last_stable = mv
    finally:
        device.restore_voltage()
    return BrownoutResult(initial_mv=int(start_mv), last_stable_mv=int(last_stable),
                          event_mv=event_mv, reason=reason, trace=trace)


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

def save_sweep(path: str | Path, result: SweepResult) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result.to_dict(), indent=2, ensure_ascii=False),
                    encoding="utf-8")
    return path


def load_sweep(path: str | Path) -> Dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def export_sweep_csv(path: str | Path, result: SweepResult) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if result.mode == "single":
            writer.writerow(["soc_percent", "voltage_mv", "ocv_v", "esr_ohm",
                             "i_avg_ma", "segment_hours", "cumulative_hours"])
            for p in result.points:
                writer.writerow([f"{p.soc_percent:.6f}", p.voltage_mv,
                                 f"{p.ocv_v:.6f}", f"{p.esr_ohm:.6f}",
                                 f"{p.i_avg_ma:.6f}", f"{p.segment_hours:.6f}",
                                 f"{p.cumulative_hours:.6f}"])
            return path
        writer.writerow(["soc_percent", "voltage_mv", "ocv_v", "esr_ohm",
                         "i_active_ma", "i_sleep_ma", "i_avg_ma",
                         "segment_hours", "cumulative_hours", "anomalies"])
        for p in result.points:
            writer.writerow([f"{p.soc_percent:.6f}", p.voltage_mv,
                             f"{p.ocv_v:.6f}", f"{p.esr_ohm:.6f}",
                             "" if p.i_active_ma is None else f"{p.i_active_ma:.6f}",
                             "" if p.i_sleep_ma is None else f"{p.i_sleep_ma:.6f}",
                             f"{p.i_avg_ma:.6f}", f"{p.segment_hours:.6f}",
                             f"{p.cumulative_hours:.6f}", "|".join(p.anomalies)])
    return path


def export_ramp_trace_csv(path: str | Path, result: SweepResult) -> Path:
    """Export the full continuous ramp trace (time, voltage, avg/peak current)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["time_s", "voltage_mv", "voltage_v", "i_avg_ma", "i_peak_ma"])
        for row in result.trace:
            if len(row) < 3:
                continue
            t = float(row[0])
            v_mv = float(row[1])
            i_avg = float(row[2])
            i_peak = float(row[3]) if len(row) >= 4 else i_avg
            writer.writerow([
                f"{t:.4f}",
                f"{v_mv:.2f}",
                f"{v_mv / 1000.0:.4f}",
                f"{i_avg:.6f}",
                f"{i_peak:.6f}",
            ])
    return path
