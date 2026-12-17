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


def load_soc_profile(path: str | Path) -> SocProfile:
    """Load a SOC profile CSV in the original BattLab-One format.

    Skips exactly 3 header rows (model line, capacity line, column header),
    matching the original: next(inp1) called 3 times.
    """
    path = Path(path)
    with path.open("r", newline="") as f:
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
