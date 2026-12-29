import struct
from types import SimpleNamespace

import pytest

from core.ppk2_driver import PPK2Error, PPK2Hardware


def test_device_gain_commands_and_readback():
    commands = []
    metadata = "\n".join(f"UG{i}: {1 + i / 100}" for i in range(5))
    api = SimpleNamespace(ser=SimpleNamespace(is_open=True), modifiers={"UG": {}},
                          _write_serial=commands.append, _read_metadata=lambda: metadata,
                          _parse_metadata=lambda _: True)
    device = PPK2Hardware()
    device._api = api
    gains = (1, 1.1, 0.9, 1.2, 0.8)
    device.set_user_gains(gains)
    assert commands == [(0x25, i, *struct.pack("<f", g)) for i, g in enumerate(gains)]
    assert device.read_user_gains() == pytest.approx((1, 1.01, 1.02, 1.03, 1.04))
    assert commands[-1] == (0x19,)
    device._measuring = True
    with pytest.raises(PPK2Error):
        device.set_user_gains(gains)
    with pytest.raises(PPK2Error):
        device.read_user_gains()


def test_missing_device_metadata_is_not_reported_as_default():
    device = PPK2Hardware()
    device._api = SimpleNamespace(ser=SimpleNamespace(is_open=True),
                                  _write_serial=lambda _: None, _read_metadata=lambda: None)
    with pytest.raises(PPK2Error):
        device.read_user_gains()
