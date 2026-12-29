"""Battery SOC/capacity/life calculations.

Logic faithfully replicated from BattLab-One (Bluebird Labs, MIT).
Source reference: BattLab-Release_V1.2.1.py, functions update_soc_chart() and
calc_battery_life()/optimize_profile()/capture_sleep_profile().

SOC CSV format (as shipped in SOC_profiles/*.csv):
  - Row 1: model/name (free text), e.g. "PW_MODEL_PW2281S_20_6 ,,"
  - Row 2: capacity line, e.g. "Capacity=1.4266AH,," (informational, not used by original)
  - Row 3: header "SOC(%), Open Voltage(V), ESR(ohm)"
  - Rows 4+: integer SOC percent, OCV in volts, ESR in ohms

The original code reads with csv.reader, skips 3 header rows (next() x3),
then for each data row appends int(col0), float(col1), float(col2).

Effective capacity (update_soc_chart / capture_sleep_profile):
  soc_state = number of data rows where OCV < cutoff_voltage
  effective_capacity_mAh = (1 - soc_state/100) * rated_capacity_mAh

This means soc_state is the SOC percentage point (0-100 scale) at which the
OCV curve crosses the cutoff. Usable capacity is the fraction above that point.

Average current (optimize_profile / capture_sleep_profile):
  I_avg = (I_sleep_mA * t_sleep_s + I_active_mA * t_active_s) / (t_sleep_s + t_active_s)

Battery life:
  life_hours = effective_capacity_mAh / I_avg_mA
  life_days = life_hours / 24
"""
from __future__ import annotations

import csv
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional


@dataclass
class SocPoint:
    soc_percent: int
    ocv_v: float
    esr_ohm: float


@dataclass
class SocProfile:
    """Parsed SOC profile from a BattLab-One CSV."""
    name: str
    capacity_header: str
    points: List[SocPoint]
    source_path: Optional[Path] = None

    @property
    def soc(self) -> List[int]:
        return [p.soc_percent for p in self.points]

    @property
    def ocv(self) -> List[float]:
        return [p.ocv_v for p in self.points]

    @property
    def esr(self) -> List[float]:
        return [p.esr_ohm for p in self.points]

    @property
    def capacity_mah(self) -> Optional[float]:
        return parse_capacity_mah(self.capacity_header)


def load_soc_profile(path: str | Path) -> SocProfile:
    """Load a SOC profile CSV in the original BattLab-One format.

    Skips exactly 3 header rows (model line, capacity line, column header),
    matching the original: next(inp1) called 3 times.
    """
    path = Path(path)
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f, delimiter=",")
        # Original does: headers = next(inp1); headers1 = next(inp1); headers2 = next(inp1)
        try:
            row0 = next(reader)
        except StopIteration:
            row0 = []
        try:
            row1 = next(reader)
        except StopIteration:
            row1 = []
        try:
            _row2 = next(reader)  # column header
        except StopIteration:
            _row2 = []

        name = (row0[0].strip() if row0 else path.stem) or path.stem
        capacity_header = (row1[0].strip() if row1 else "")

        points: List[SocPoint] = []
        for row in reader:
            if not row or len(row) < 3:
                continue
            # Skip empty/ malformed lines defensively
            try:
                soc = int(float(row[0].strip()))
                ocv = float(row[1].strip())
                esr = float(row[2].strip())
            except (ValueError, IndexError):
                continue
            points.append(SocPoint(soc_percent=soc, ocv_v=ocv, esr_ohm=esr))

    return SocProfile(name=name, capacity_header=capacity_header, points=points, source_path=path)


def soc_at_cutoff(profile: SocProfile, cutoff_v: float) -> int:
    """Return soc_state as the original code does.

    Original (update_soc_chart):
        soc_state = 0
        for i in range(len(ocv_tab)-1):
            if float(ocv_tab[i]) < float(dut_cutoff.get()):
                soc_state = soc_state + 1

    Note: iterates up to len-1 (excludes last point) and compares with strict '<'.
    Returns the count (an integer percent index on the 0-100 table).
    """
    soc_state = 0
    ocv = profile.ocv
    for i in range(len(ocv) - 1):
        if float(ocv[i]) < float(cutoff_v):
            soc_state += 1
    return soc_state


def effective_capacity_mah(rated_capacity_mah: float, cutoff_v: float, profile: SocProfile) -> float:
    """Compute effective capacity in mAh, matching original formula.

    Original:
        new_bat_cap = float(1-(soc_state/100))*float(battery_capactity_entry_1.get())
    """
    soc_state = soc_at_cutoff(profile, cutoff_v)
    return float(1 - (soc_state / 100.0)) * float(rated_capacity_mah)


def average_current_ma(
    active_current_ma: float,
    active_duration_s: float,
    sleep_current_ma: float,
    sleep_duration_s: float,
) -> float:
    """Weighted average current over one active+sleep cycle.

    Original (calc in optimize_profile / capture_sleep_profile):
        (sleep_duration * sleep_current + active_duration * active_current)
        / (sleep_duration + active_duration)

    Durations are in seconds (same unit in numerator and denominator, they cancel).
    Currents in mA.
    """
    total_duration = float(active_duration_s) + float(sleep_duration_s)
    if total_duration <= 0:
        raise ValueError("Total duration (active + sleep) must be > 0")
    return (
        float(sleep_duration_s) * float(sleep_current_ma)
        + float(active_duration_s) * float(active_current_ma)
    ) / total_duration


def battery_life_hours(effective_capacity_mah_value: float, avg_current_ma_value: float) -> float:
    """Battery life in hours. Original: capacity_mAh / avg_current_mA."""
    if avg_current_ma_value <= 0:
        raise ValueError("Average current must be > 0")
    return float(effective_capacity_mah_value) / float(avg_current_ma_value)


def battery_life_days(effective_capacity_mah_value: float, avg_current_ma_value: float) -> float:
    return battery_life_hours(effective_capacity_mah_value, avg_current_ma_value) / 24.0


def estimate_life(
    rated_capacity_mah: float,
    cutoff_v: float,
    profile: SocProfile,
    active_current_ma: float,
    active_duration_s: float,
    sleep_current_ma: float,
    sleep_duration_s: float,
) -> dict:
    """Convenience all-in-one estimate returning the key numbers."""
    eff = effective_capacity_mah(rated_capacity_mah, cutoff_v, profile)
    avg = average_current_ma(active_current_ma, active_duration_s, sleep_current_ma, sleep_duration_s)
    hours = battery_life_hours(eff, avg)
    return {
        "effective_capacity_mah": eff,
        "avg_current_ma": avg,
        "life_hours": hours,
        "life_days": hours / 24.0,
        "soc_state_percent": soc_at_cutoff(profile, cutoff_v),
    }


def list_soc_profiles(directory: str | Path | None = None) -> List[Path]:
    """Return all .csv profiles in directory, sorted by name.

    If directory is None, uses the central SOC profiles resource dir
    (works both in development and when frozen with PyInstaller).
    """
    if directory is None:
        from .paths import soc_profiles_dir
        directory = soc_profiles_dir()
    directory = Path(directory)
    if not directory.exists():
        return []
    return sorted(directory.glob("*.csv"), key=lambda p: p.name.lower())


@dataclass(frozen=True)
class BatteryTechnology:
    """Per-cell voltage hints used when a profile does not carry metadata."""
    name: str
    nominal_v_per_cell: float
    cutoff_v_per_cell: float


@dataclass(frozen=True)
class ProfileDefaults:
    """Suggested UI defaults derived from a SOC profile CSV."""
    technology: str
    capacity_mah: Optional[float]
    nominal_v: float
    cutoff_v: float
    sweep_start_v: float
    sweep_end_v: float


_TECHNOLOGIES = (
    ("lifepo4", BatteryTechnology("LiFePO4", 3.2, 2.8)),
    ("liion", BatteryTechnology("Li-Ion / LiPo", 3.7, 3.2)),
    ("lipo", BatteryTechnology("Li-Ion / LiPo", 3.7, 3.2)),
    ("nimh", BatteryTechnology("NiMH", 1.2, 1.0)),
    ("cr123", BatteryTechnology("CR123", 3.0, 2.0)),
    ("cr2032", BatteryTechnology("CR2032", 3.0, 2.4)),
    ("aaaaa", BatteryTechnology("AA / AAA", 1.5, 0.9)),
)


def parse_capacity_mah(header: str) -> Optional[float]:
    """Parse values like ``Capacity=1.4266AH`` or ``Capacity=1426.6 mAh``."""
    if not header:
        return None
    match = re.search(r"(\d+(?:[.,]\d+)?)\s*(m?ah)\b", str(header), re.IGNORECASE)
    if not match:
        return None
    try:
        value = float(match.group(1).replace(",", "."))
    except ValueError:
        return None
    if match.group(2).lower() == "ah":
        value *= 1000.0
    return value if math.isfinite(value) and value > 0 else None


def _parse_series_suffix(stem: str) -> int:
    match = re.search(r"[_-](\d+)s?$", stem.strip(), re.IGNORECASE)
    if not match:
        return 1
    try:
        series = int(match.group(1))
    except ValueError:
        return 1
    return series if 1 <= series <= 8 else 1


def _interpolate_ocv(profile: SocProfile, soc_percent: float) -> float:
    points = sorted(profile.points, key=lambda p: p.soc_percent)
    if not points:
        return 0.0
    if soc_percent <= points[0].soc_percent:
        return float(points[0].ocv_v)
    for lo, hi in zip(points, points[1:]):
        if lo.soc_percent <= soc_percent <= hi.soc_percent:
            span = hi.soc_percent - lo.soc_percent
            if span <= 0:
                return float(lo.ocv_v)
            frac = (soc_percent - lo.soc_percent) / span
            return float(lo.ocv_v) + (float(hi.ocv_v) - float(lo.ocv_v)) * frac
    return float(points[-1].ocv_v)


def _ceil_step(value: float, step: float) -> float:
    return round(math.ceil(value / step - 1e-9) * step, 6)


def profile_defaults(profile: SocProfile, filename: Optional[str] = None) -> ProfileDefaults:
    """Return UI defaults consistent with a profile's OCV curve and chemistry.

    The capacity comes from the CSV ``Capacity=`` header.  Nominal and cutoff
    voltages come from the filename chemistry (and optional ``_2``/``_3``
    series suffix), clamped to the loaded OCV curve.  Unknown profiles fall
    back to the curve's OCV at 50 % and 5 % SOC.
    """
    if not profile.points:
        raise ValueError("El perfil SOC no contiene puntos.")
    if filename is None and profile.source_path is not None:
        filename = profile.source_path.name
    stem = Path(filename).stem if filename else ""
    key = re.sub(r"[^a-z0-9]", "", stem.lower())
    series = _parse_series_suffix(stem) if stem else 1
    tech = next((t for token, t in _TECHNOLOGIES if token in key), None)

    ocv_values = profile.ocv
    ocv_min = min(ocv_values)
    ocv_max = max(ocv_values)
    if tech is not None:
        nominal = round(tech.nominal_v_per_cell * series, 4)
        cutoff = round(tech.cutoff_v_per_cell * series, 4)
        label = tech.name + (f" {series}S" if series > 1 else "")
    else:
        nominal = round(_interpolate_ocv(profile, 50.0), 2)
        cutoff = round(_interpolate_ocv(profile, 5.0), 2)
        label = "Personalizado"

    cutoff = min(max(cutoff, ocv_min), ocv_max)
    # The PPK2 source output covers 0.8-5.0 V; keep the suggested setpoint
    # inside that window for packs whose nominal voltage exceeds it.
    nominal = min(max(nominal, 0.8), 5.0)
    sweep_start = _ceil_step(round(ocv_max, 2), 0.05)
    if sweep_start <= cutoff:
        sweep_start = _ceil_step(cutoff + 0.05, 0.05)
    return ProfileDefaults(
        technology=label,
        capacity_mah=profile.capacity_mah,
        nominal_v=round(nominal, 2),
        cutoff_v=round(cutoff, 2),
        sweep_start_v=round(sweep_start, 2),
        sweep_end_v=round(cutoff, 2),
    )
