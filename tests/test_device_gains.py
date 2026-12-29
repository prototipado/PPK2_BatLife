from types import SimpleNamespace

import pytest

from core.ppk2_driver import PPK2Error, PPK2Hardware


def test_session_gains_do_not_write_to_device():
    commands = []
    device = PPK2Hardware()
    device._api = SimpleNamespace(ser=SimpleNamespace(is_open=True), _write_serial=commands.append)
    device.set_session_gains((1, 1, 1, 0.97, 1))
    assert commands == []
    assert device.calibration.apply(3, 0.03) == pytest.approx(0.0291)
    assert device.calibration.apply(2, 0.003) == pytest.approx(0.003)
    device._measuring = True
    with pytest.raises(PPK2Error):
        device.set_session_gains((1,) * 5)


def test_session_gains_can_be_set_without_device():
    device = PPK2Hardware()
    device.set_session_gains((1, 1, 1, 0.95, 1))
    assert device.calibration.gains[3] == 0.95
