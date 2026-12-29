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
    list_soc_profiles,
    load_soc_profile,
    parse_capacity_mah,
    profile_defaults,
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


def test_parse_capacity_mah():
    assert math.isclose(parse_capacity_mah("Capacity=1.4266AH"), 1426.6, abs_tol=1e-6)
    assert math.isclose(parse_capacity_mah("Capacity=1426.6 mAh"), 1426.6, abs_tol=1e-6)
    assert math.isclose(parse_capacity_mah("Capacity=0,5Ah"), 500.0, abs_tol=1e-6)
    assert parse_capacity_mah("Capacity=unknown") is None
    assert parse_capacity_mah("") is None
    assert parse_capacity_mah("Capacity=0AH") is None


def test_profile_defaults_liion():
    profile = load_soc_profile(SOC_DIR / "LiIon.csv")
    d = profile_defaults(profile)
    assert d.technology == "Li-Ion / LiPo"
    assert math.isclose(d.capacity_mah, 1426.6, abs_tol=1e-6)
    assert d.nominal_v == 3.7
    assert d.cutoff_v == 3.2
    assert d.sweep_start_v == 4.1
    assert d.sweep_end_v == 3.2


def test_profile_defaults_series_suffix_profiles():
    aa2 = profile_defaults(load_soc_profile(SOC_DIR / "AA_AAA_2.csv"))
    assert aa2.technology == "AA / AAA 2S"
    assert aa2.nominal_v == 3.0
    assert aa2.cutoff_v == 1.8
    assert aa2.sweep_start_v == 3.15
    assert math.isclose(aa2.capacity_mah, 811.4, abs_tol=1e-6)

    nimh3 = profile_defaults(load_soc_profile(SOC_DIR / "NiMH_AA_3.csv"))
    assert nimh3.technology == "NiMH 3S"
    assert nimh3.nominal_v == 3.6
    assert nimh3.cutoff_v == 3.0
    assert nimh3.sweep_start_v == 3.9
    assert math.isclose(nimh3.capacity_mah, 1514.7, abs_tol=1e-6)


def test_profile_defaults_all_shipped_profiles_are_consistent():
    expected = {
        "AA_AAA.csv": (811.4, 1.5, 0.9, 1.6),
        "AA_AAA_2.csv": (811.4, 3.0, 1.8, 3.15),
        "AA_AAA_3.csv": (811.4, 4.5, 2.7, 4.7),
        "CR123.csv": (1674.6, 3.0, 2.0, 3.25),
        "CR2032.csv": (212.5, 3.0, 2.4, 3.3),
        "LiFePO4.csv": (1526.0, 3.2, 2.8, 3.6),
        "LiIon.csv": (1426.6, 3.7, 3.2, 4.1),
        "NiMH_AA.csv": (1514.7, 1.2, 1.0, 1.3),
        "NiMH_AA_2.csv": (1514.7, 2.4, 2.0, 2.6),
        "NiMH_AA_3.csv": (1514.7, 3.6, 3.0, 3.9),
        "NiMH_AAA.csv": (916.0, 1.2, 1.0, 1.3),
        "NiMH_AAA_2.csv": (916.0, 2.4, 2.0, 2.6),
        "NiMH_AAA_3.csv": (916.0, 3.6, 3.0, 3.9),
    }
    profiles = list_soc_profiles(SOC_DIR)
    assert {p.name for p in profiles} == set(expected)
    for path in profiles:
        profile = load_soc_profile(path)
        assert not profile.name.startswith("\ufeff"), path.name
        d = profile_defaults(profile)
        cap, nominal, cutoff, sweep_start = expected[path.name]
        assert math.isclose(d.capacity_mah, cap, abs_tol=1e-6), path.name
        assert d.nominal_v == nominal, path.name
        assert d.cutoff_v == cutoff, path.name
        assert d.sweep_start_v == sweep_start, path.name
        assert d.sweep_end_v == cutoff, path.name
        assert min(profile.ocv) <= d.cutoff_v <= max(profile.ocv), path.name
        assert d.sweep_start_v >= max(profile.ocv) - 0.01, path.name
        assert 0.8 <= d.nominal_v <= 5.0, path.name


def test_profile_defaults_custom_profile(tmp_path):
    path = tmp_path / "Custom.csv"
    path.write_text(
        "PW_MODEL_PW2281S_20_6 ,,\n"
        "Capacity=2AH,,\n"
        "SOC(%), Open Voltage(V), ESR(ohm)\n"
        "0,2.5,0.1\n"
        "50,3.0,0.1\n"
        "100,3.5,0.1\n",
        encoding="utf-8",
    )
    profile = load_soc_profile(path)
    d = profile_defaults(profile)
    assert d.technology == "Personalizado"
    assert math.isclose(d.capacity_mah, 2000.0, abs_tol=1e-6)
    assert d.nominal_v == 3.0
    assert d.cutoff_v == 2.55
    assert d.sweep_start_v == 3.5
    assert d.sweep_end_v == 2.55
