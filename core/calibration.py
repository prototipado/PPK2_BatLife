"""User gain validation and per-range measurement statistics."""
import math
import re

DEFAULT_GAINS = (1.0,) * 5


def validate_gains(values):
    gains = tuple(float(v) for v in values)
    if len(gains) != 5 or any(not math.isfinite(v) or not 0.5 <= v <= 1.5 for v in gains):
        raise ValueError("Se requieren cinco ganancias entre 0,5 y 1,5.")
    return gains


def parse_user_gains(metadata):
    """Read all five user gains from a PPK2 metadata response."""
    found = dict(re.findall(r"^UG([0-4]):\s*([^\r\n]+)", metadata or "", re.MULTILINE))
    if len(found) != 5:
        raise ValueError("El PPK2 no devolvió las cinco ganancias UG.")
    return validate_gains(found[str(i)].strip() for i in range(5))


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
        """Apply gain in the simulator, where no device conversion exists."""
        index = int(range_index)
        if not 0 <= index < 5:
            return current
        return self.observe(index, current * self.gains[index])

    def observe(self, range_index, current):
        """Collect already converted readings without applying a second gain."""
        index = int(range_index)
        if not 0 <= index < 5:
            return current
        if self._stats is not None and math.isfinite(current):
            self._stats[index][0] += 1
            self._stats[index][1] += current
        return current


def proposed_gain(voltage_v, resistance_ohm, measured_current_ua, current_gain=1.0):
    values = (voltage_v, resistance_ohm, measured_current_ua, current_gain)
    if any(not math.isfinite(v) or v <= 0 for v in values):
        raise ValueError("Tensión, resistencia y corriente deben ser positivas y finitas.")
    gain = current_gain * voltage_v / resistance_ohm * 1e6 / measured_current_ua
    if not math.isfinite(gain) or not 0.5 <= gain <= 1.5:
        raise ValueError(f"Factor calculado {gain:.4g} fuera del intervalo 0,5–1,5.")
    return gain
