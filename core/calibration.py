"""Local, post-conversion current gain corrections. Never writes device memory."""
import math

DEFAULT_GAINS = (1.0,) * 5


def validate_gains(values):
    gains = tuple(float(v) for v in values)
    if len(gains) != 5 or any(not math.isfinite(v) or not 0.5 <= v <= 1.5 for v in gains):
        raise ValueError("Se requieren cinco ganancias entre 0,5 y 1,5.")
    return gains


class RangeCalibration:
    def __init__(self):
        self.gains = DEFAULT_GAINS
        self._stats = None

    def set_gains(self, gains):
        self.gains = validate_gains(gains)

    def begin(self):
        self._stats = [[0, 0.0] for _ in range(5)]

    def end(self):
        stats, self._stats = self._stats, None
        return stats

    def apply(self, range_index, current):
        index = int(range_index)
        if not 0 <= index < 5:
            return current
        if self._stats is not None and math.isfinite(current):
            self._stats[index][0] += 1
            self._stats[index][1] += current
        return current * self.gains[index]


def proposed_gain(voltage_v, resistance_ohm, raw_current_ua):
    values = (voltage_v, resistance_ohm, raw_current_ua)
    if any(not math.isfinite(v) or v <= 0 for v in values):
        raise ValueError("Tensión, resistencia y corriente deben ser positivas y finitas.")
    gain = voltage_v / resistance_ohm * 1e6 / raw_current_ua
    if not math.isfinite(gain) or not 0.5 <= gain <= 1.5:
        raise ValueError(f"Factor calculado {gain:.4g} fuera del intervalo 0,5–1,5.")
    return gain
