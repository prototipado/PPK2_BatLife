"""Shared number formatting/parsing rules for the UI and profile comparison.

Rules used across the application (table, big cards, stats, profiles):
  * currents:   3 decimals (mA)
  * durations:  2 decimals (s)
  * capacity:   1 decimal  (mAh)
  * life:       2 decimals (hours and days)
  * voltage:    2 decimals (V)
Empty/missing values are shown as an em dash.
"""
from __future__ import annotations

from typing import Any, Optional

DASH = "—"

FIELD_FORMATS = {
    "active_ma": ".3f",
    "sleep_ma": ".3f",
    "avg_ma": ".3f",
    "active_s": ".2f",
    "sleep_s": ".2f",
    "eff_mah": ".1f",
    "life_h": ".2f",
    "life_d": ".2f",
    "cutoff_v": ".2f",
    "sweep_life_h": ".2f",
    "sweep_simple_h": ".2f",
    "sweep_diff": ".2f",
    "sweep_brownout": ".0f",
}


def parse_num(value: Any) -> Optional[float]:
    """Return a float for numeric strings/numbers; None for empty/dash/invalid."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        try:
            v = float(value)
        except Exception:
            return None
        return v if v == v else None  # reject NaN
    text = str(value).strip().replace(",", ".")
    if not text or text in (DASH, "-", "–"):
        return None
    try:
        v = float(text)
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def fmt_num(key: str, value: Any) -> str:
    """Format a numeric value for a given result field, or DASH if missing."""
    v = parse_num(value)
    if v is None:
        return DASH
    return format(v, FIELD_FORMATS.get(key, ".2f"))


def fmt_value(key: str, value: Any) -> str:
    """Like fmt_num but returns DASH for non-finite values too."""
    v = parse_num(value)
    if v is None:
        return DASH
    try:
        return format(v, FIELD_FORMATS.get(key, ".2f"))
    except Exception:
        return DASH
