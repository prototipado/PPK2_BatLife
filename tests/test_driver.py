"""Pruebas del wrapper de hardware sin dispositivo fisico."""
import sys
import types
import pytest

from core.ppk2_driver import PPK2Error, PPK2Hardware


class _FakeSerial:
    is_open = True

    def __init__(self):
        self.closed = False

    def read(self, size=1):
        return b""

    def close(self):
        self.closed = True


class _FakeApi:
    """API que falla al decodificar la metadata, como ocurrio en COM9."""

    def __init__(self, port, timeout=1):
        self.port = port
        self.ser = _FakeSerial()
        self.remainder = {"sequence": b"", "len": 0}
        self.current_vdd = None
        self.mode = None

    def _pack_struct(self, command):
        return bytes(command)

    def get_modifiers(self):
        raise UnicodeDecodeError("utf-8", b"\x80", 0, 1, "invalid start byte")


def test_connect_survives_metadata_decode_error(monkeypatch):
    fake_mod = types.ModuleType("ppk2_api.ppk2_api")
    fake_mod.PPK2_API = _FakeApi
    fake_pkg = types.ModuleType("ppk2_api")
    fake_pkg.__path__ = []
    monkeypatch.setitem(sys.modules, "ppk2_api", fake_pkg)
    monkeypatch.setitem(sys.modules, "ppk2_api.ppk2_api", fake_mod)

    dev = PPK2Hardware()
    dev.connect("COM9")
    try:
        assert dev.is_connected()
        assert dev.port == "COM9"
    finally:
        dev.disconnect()
    assert not dev.is_connected()


def test_measure_requires_conversion_voltage():
    dev = PPK2Hardware()
    dev._api = _FakeApi("COM9")
    with pytest.raises(PPK2Error, match="tensión de conversión"):
        dev.start_measuring()
