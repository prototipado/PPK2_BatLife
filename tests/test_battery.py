import math
import sys
from pathlib import Path

# Ensure package root is importable when running tests directly
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.battery import (  # noqa: E402
    average_current_ma,
    battery_life_days,
    battery_life_hours,
    effective_capacity_mah,
    estimate_life,
    load_soc_profile,
    soc_at_cutoff,
)


SOC_DIR = ROOT / "SOC_profiles"


def test_load_liion_profile():
    p = load_soc_profile(SOC_DIR / "LiIon.csv")
    assert len(p.points) == 101
    assert p.points[0].soc_percent == 0
    assert p.points[-1].soc_percent == 100
    # sanity on OCV range
    assert min(p.ocv) < 2.6
    assert max(p.ocv) > 4.0


def test_liion_soc_at_3v2_cutoff():
    """Manual-expected case: Li-Ion 1S, 2600 mAh, cutoff 3.2V.

    From the shipped LiIon.csv: OCV crosses 3.2V around SOC 4% (3.1787V @4, 3.2614V @5).
    The original logic counts rows where OCV < cutoff (strict), excluding the last row.
    So soc_state = count of points with OCV < 3.2V = 4 (SOC 0..3).
    Effective capacity = (1 - 4/100) * 2600 = 0.96 * 2600 = 2496 mAh.
    """
    profile = load_soc_profile(SOC_DIR / "LiIon.csv")
    soc_state = soc_at_cutoff(profile, 3.2)
    assert soc_state == 4
    eff = effective_capacity_mah(2600, 3.2, profile)
    assert math.isclose(eff, 2496.0, rel_tol=0, abs_tol=0.01)


def test_manual_expected_average_current_and_life():
    """Validate the numbers given in the task spec.

    Active 77.11 mA for 4.944 s, sleep 0.11 mA for 60 s.
    I_avg = (77.11*4.944 + 0.11*60) / (4.944 + 60)
          = (381.232 + 6.6) / 64.944
          = 387.832 / 64.944
          = 5.972... mA
    Life = 2496 / 5.972... = 417.9... h = 17.41... days
    """
    i_avg = average_current_ma(
        active_current_ma=77.11,
        active_duration_s=4.944,
        sleep_current_ma=0.11,
        sleep_duration_s=60.0,
    )
    assert math.isclose(i_avg, 5.972, rel_tol=0, abs_tol=0.02)

    hours = battery_life_hours(2496.0, i_avg)
    days = battery_life_days(2496.0, i_avg)
    assert math.isclose(hours, 417.86, rel_tol=0, abs_tol=0.5)
    assert math.isclose(days, 17.41, rel_tol=0, abs_tol=0.05)


def test_estimate_life_end_to_end_liion():
    profile = load_soc_profile(SOC_DIR / "LiIon.csv")
    result = estimate_life(
        rated_capacity_mah=2600,
        cutoff_v=3.2,
        profile=profile,
        active_current_ma=77.11,
        active_duration_s=4.944,
        sleep_current_ma=0.11,
        sleep_duration_s=60.0,
    )
    assert math.isclose(result["effective_capacity_mah"], 2496.0, abs_tol=0.01)
    assert math.isclose(result["avg_current_ma"], 5.972, abs_tol=0.02)
    assert math.isclose(result["life_hours"], 417.86, abs_tol=0.5)
    assert math.isclose(result["life_days"], 17.41, abs_tol=0.05)
    assert result["soc_state_percent"] == 4


def test_average_current_zero_sleep():
    # edge case: no sleep period (should still work)
    i_avg = average_current_ma(10.0, 5.0, 0.0, 0.0)
    # total duration 5s -> avg = (0 + 50)/5 = 10
    assert math.isclose(i_avg, 10.0, abs_tol=1e-9)


def test_zero_total_duration_raises():
    try:
        average_current_ma(1, 0, 1, 0)
        assert False, "should have raised"
    except ValueError:
        pass
