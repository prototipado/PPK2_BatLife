"""Save/load/export profiles and CSV data for BattLab-PPK2.

Profile format is JSON and stores all parameters/results. Also can include
decimated sample arrays for the active and sleep captures.
"""
from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


PROFILE_VERSION = 1


def _safe_float(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return float(default)


def save_profile(path: str | Path, data: Dict[str, Any]) -> Path:
    path = Path(path)
    payload = {
        "format": "battlab-ppk2-profile",
        "version": PROFILE_VERSION,
        **data,
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def load_profile(path: str | Path) -> Dict[str, Any]:
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Profile file is not a JSON object")
    # Accept both our format and a loose dict
    return data


def export_csv_xy(path: str | Path, x_values: List[float], y_values: List[float],
                  x_header: str = "time_s", y_header: str = "current_mA") -> Path:
    path = Path(path)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([x_header, y_header])
        for x, y in zip(x_values, y_values):
            w.writerow([x, y])
    return path


def load_legacy_battlab_csv(path: str | Path) -> Dict[str, Any]:
    """Load a legacy BattLab-One saved CSV (the format produced by SaveFile()).

    This is best-effort: maps the original columns into our profile dict.
    """
    path = Path(path)
    with path.open("r", newline="", encoding="utf-8") as f:
        r = csv.reader(f)
        header = next(r, None)
        if not header or header[0].strip().lower() != "battery type":
            raise ValueError("Not a BattLab-One CSV profile")
        row = next(r, None)
        if row is None:
            raise ValueError("BattLab-One CSV profile has no data row")

    # Match the column order used in BattLab-Release_V1.2.1.py SaveFile/OpenFile
    # 0 batt_type,1 capacity,2 cells,3 dut_cutoff,4 voltage,5 ae_duration_setting,6 sl_duration_setting,
    # 7 ae_captured_current,8 ae_captured_duration,9 sl_captured_current,10 sl_captured_duration,
    # 11 dut_cutoff_captured,12 batt_cap_captured,13 avg_captured,
    # 14 ae_opt_current,15 ae_opt_duration,16 sl_opt_current,17 sl_opt_duration,
    # 18 dut_cutoff_opt,19 batt_cap_opt,20 avg_opt,
    # 21 captured_life_hours,22 captured_life_days,23 opt_life_hours,24 opt_life_days
    def g(i, default=""):
        return row[i] if i < len(row) else default

    return {
        "format": "battlab-legacy-csv-import",
        "version": PROFILE_VERSION,
        "battery": {
            "chemistry_profile": g(0),
            "rated_capacity_mah": _safe_float(g(1)),
            "cells": int(_safe_float(g(2), 1)),
            "dut_cutoff_v": _safe_float(g(3)),
            "source_voltage_v": _safe_float(g(4)),
        },
        "capture": {
            "active_duration_s": _safe_float(g(5)),
            "sleep_duration_s": _safe_float(g(6)),
        },
        "captured": {
            "active_current_ma": _safe_float(g(7)),
            "active_duration_s": _safe_float(g(8)),
            "sleep_current_ma": _safe_float(g(9)),
            "sleep_duration_s": _safe_float(g(10)),
            "dut_cutoff_v": _safe_float(g(11)),
            "effective_capacity_mah": _safe_float(g(12)),
            "avg_current_ma": _safe_float(g(13)),
            "life_hours": _safe_float(g(21)),
            "life_days": _safe_float(g(22)),
        },
        "optimized": {
            "active_current_ma": _safe_float(g(14)),
            "active_duration_s": _safe_float(g(15)),
            "sleep_current_ma": _safe_float(g(16)),
            "sleep_duration_s": _safe_float(g(17)),
            "dut_cutoff_v": _safe_float(g(18)),
            "effective_capacity_mah": _safe_float(g(19)),
            "avg_current_ma": _safe_float(g(20)),
            "life_hours": _safe_float(g(23)),
            "life_days": _safe_float(g(24)),
        },
    }
