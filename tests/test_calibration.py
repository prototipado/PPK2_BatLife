import math

import pytest

from core.calibration import DEFAULT_GAINS, RangeCalibration, proposed_gain, validate_gains, parse_user_gains


def test_range_gains_and_unmodified_reference_statistics():
    calibration = RangeCalibration()
    calibration.set_gains((1, 1.1, 0.9, 1, 1))
    calibration.begin()
    assert calibration.apply("1", 0.0001) == pytest.approx(0.00011)
    assert calibration.apply(2, 0.001) == pytest.approx(0.0009)
    stats = calibration.end()
    assert stats[1][1] == pytest.approx(0.00011)
    assert stats[2][1] == pytest.approx(0.0009)
    assert calibration.end() is None


def test_reference_gain():
    assert proposed_gain(3.7, 100000, 40) == pytest.approx(0.925)
    assert validate_gains(DEFAULT_GAINS) == DEFAULT_GAINS
    assert proposed_gain(3.7, 100000, 40, 1.1) == pytest.approx(1.0175)


def test_metadata_requires_all_device_gains():
    metadata = "Calibrated: 1\r\n" + "\r\n".join(f"UG{i}: {1+i/100}" for i in range(5)) + "\r\nEND"
    assert parse_user_gains(metadata) == pytest.approx((1, 1.01, 1.02, 1.03, 1.04))
    with pytest.raises(ValueError):
        parse_user_gains("UG0: 1.0\nEND")


def test_observe_does_not_apply_gain_twice():
    calibration = RangeCalibration()
    calibration.set_gains((1.2,) * 5)
    calibration.begin()
    assert calibration.observe(0, 0.001) == 0.001
    assert calibration.end()[0] == [1, 0.001]


@pytest.mark.parametrize("values", [(1, 1), (1, 1, 1, 1, math.nan), (1, 1, 1, 1, 0)])
def test_invalid_gains(values):
    with pytest.raises(ValueError):
        validate_gains(values)


def test_invalid_reference():
    with pytest.raises(ValueError):
        proposed_gain(3.7, 0, 40)
    with pytest.raises(ValueError):
        proposed_gain(3.7, 100000, 0)
