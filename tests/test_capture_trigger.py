"""Pruebas de disparo por umbral de corriente y por pines digitales D0-D7."""
import queue
from typing import List, Tuple

from core.capture import CaptureConfig, CaptureThread
from core.ppk2_driver import BasePPK2


class _SeqPPK2(BasePPK2):
    """Dispositivo simulado con secuencia determinista de corriente y bits digitales."""

    def __init__(self, chunks: List[Tuple[List[float], List[int]]]):
        self._chunks = list(chunks)
        self._idx = 0

    def get_data(self) -> bytes:
        return b""

    def get_samples(self, buf: bytes) -> Tuple[List[float], List[int]]:
        return [], []

    def read_samples(self) -> Tuple[List[float], List[int]]:
        if self._idx < len(self._chunks):
            out = self._chunks[self._idx]
            self._idx += 1
            return out
        return [], []


def _run_capture(chunks, cfg: CaptureConfig):
    q: queue.Queue = queue.Queue()
    th = CaptureThread(_SeqPPK2(chunks), cfg, q)
    th.run()
    msgs = []
    while not q.empty():
        msgs.append(q.get())
    return msgs


def test_digital_pin_trigger_selects_requested_pin():
    # D0 está alto en el primer bloque (debe ignorarse si disparamos por D3).
    # D3 sube en el segundo bloque en el índice 2 y baja en el tercer bloque en el índice 1.
    chunks = [
        ([1000.0, 1000.0, 1000.0, 1000.0], [0b00000001] * 4),
        ([1000.0, 1000.0, 5000.0, 6000.0], [0b00000000, 0b00000000, 0b00001000, 0b00001000]),
        ([7000.0, 2000.0, 2000.0, 2000.0], [0b00001000, 0b00000000, 0b00000000, 0b00000000]),
    ]
    cfg = CaptureConfig(
        mode="trigger",
        trig_source="digital",
        trig_digital_pin=3,
        trig_max_s=5.0,
        sample_rate_hz=1000,
    )
    msgs = _run_capture(chunks, cfg)
    done = [m for m in msgs if m["type"] == "done"]
    assert len(done) == 1
    res = done[0]["result"]
    # Captura desde índice 2 del bloque 2 (5 mA, 6 mA) + bloque 3 completo (7, 2, 2, 2 mA)
    assert list(res.samples_ma) == [5.0, 6.0, 7.0, 2.0, 2.0, 2.0]


def test_digital_pin_trigger_error_when_never_high():
    chunks = [
        ([1000.0, 1000.0], [0b00000010, 0b00000010]),  # solo D1 activo, no D5
    ]
    cfg = CaptureConfig(
        mode="trigger",
        trig_source="digital",
        trig_digital_pin=5,
        trig_max_s=0.05,
        sample_rate_hz=1000,
    )
    msgs = _run_capture(chunks, cfg)
    err = [m for m in msgs if m["type"] == "error"]
    assert len(err) == 1
    assert "D5" in err[0]["error"]


def test_current_threshold_trigger_still_works():
    chunks = [
        ([500.0, 500.0, 2000.0, 2500.0], [0, 0, 0, 0]),
        ([2500.0, 400.0, 400.0], [0, 0, 0]),
    ]
    cfg = CaptureConfig(
        mode="trigger",
        trig_source="current",
        trig_current_ma=1.0,
        trig_stop_below_ma=0.8,
        trig_max_s=5.0,
        sample_rate_hz=1000,
    )
    msgs = _run_capture(chunks, cfg)
    done = [m for m in msgs if m["type"] == "done"]
    assert len(done) == 1
    res = done[0]["result"]
    assert list(res.samples_ma) == [2.0, 2.5, 2.5, 0.4, 0.4]
