"""PPK2 hardware wrapper and a mock (FakePPK2) for development without hardware.

Real implementation uses ppk2_api.PPK2_API (IRNAS) with pyserial.

Verified API names from ppk2-api 0.9.2 (inspected source):
  - PPK2_API(port)                          # takes serial port path
  - PPK2_API.list_devices() -> [ports]      # static
  - get_modifiers() -> bool/None            # read calibration from device
  - use_source_meter() / use_ampere_meter()
  - set_source_voltage(mV)                  # 800..5000 mV
  - toggle_DUT_power("ON"|"OFF")
  - start_measuring(); stop_measuring()
  - get_data() -> bytes
  - get_samples(buf) -> (samples_uA_list, raw_digital_bits_list)
  - digital_channels(bits_list) -> 8-row matrix

Samples are in microamps (uA) at ~100 kSPS.

All methods are safe to call from a worker thread; the wrapper itself is not
thread-safe beyond serial's own behaviour, so callers should serialize access.
"""
from __future__ import annotations

import math
import random
import threading
import time
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple
from .calibration import RangeCalibration, parse_user_gains, validate_gains
import struct


SAMPLE_RATE_HZ = 100_000


@dataclass
class DeviceInfo:
    port: str
    description: str = ""


class PPK2Error(RuntimeError):
    pass


class BasePPK2:
    """Minimal interface used by the capture layer."""

    def list_devices(self) -> List[DeviceInfo]:
        raise NotImplementedError

    def connect(self, port: Optional[str] = None) -> None:
        raise NotImplementedError

    def disconnect(self) -> None:
        raise NotImplementedError

    def is_connected(self) -> bool:
        return False

    def get_modifiers(self) -> bool:
        return True

    def read_user_gains(self):
        if not self.is_connected():
            raise PPK2Error("PPK2 no conectado.")
        return self.calibration.gains

    def set_user_gains(self, gains):
        if not self.is_connected() or self._measuring:
            raise PPK2Error("Conectá el PPK2 y detené la captura.")
        self.calibration.set_gains(gains)

    def set_io_logger(self, callback) -> None:
        """Optionally receive short serial I/O diagnostics (direction, text)."""

    def use_source_meter(self) -> None:
        raise NotImplementedError

    def use_ampere_meter(self) -> None:
        raise NotImplementedError

    def set_source_voltage_mv(self, mv: int) -> None:
        raise NotImplementedError

    def toggle_dut_power(self, on: bool) -> None:
        raise NotImplementedError

    def start_measuring(self) -> None:
        raise NotImplementedError

    def stop_measuring(self) -> None:
        raise NotImplementedError

    def get_data(self) -> bytes:
        raise NotImplementedError

    def read_samples(self) -> Tuple[List[float], List[int]]:
        """Read and decode one complete batch of samples."""
        buf = self.get_data()
        return self.get_samples(buf) if buf else ([], [])

    def get_samples(self, buf: bytes) -> Tuple[List[float], List[int]]:
        """Return (samples_uA, raw_digital_bits)."""
        raise NotImplementedError


class PPK2Hardware(BasePPK2):
    """Real PPK2 device wrapper."""

    def __init__(self):
        self.calibration = RangeCalibration()
        self._api = None
        self._port: Optional[str] = None
        self._mode = "source"
        self._io_lock = threading.RLock()
        self._pending_raw = b""
        self._io_logger = None
        self._measuring = False
        self._last_metadata = None
        self._rx_window_start = time.monotonic()
        self._rx_window_bytes = 0
        self._rx_window_reads = 0
        self._rx_total_bytes = 0
        self._rx_total_reads = 0

    def set_io_logger(self, callback) -> None:
        self._io_logger = callback

    def _log_io(self, direction: str, message: str) -> None:
        callback = self._io_logger
        if callback is not None:
            try:
                callback(direction, message)
            except Exception:
                pass

    @staticmethod
    def _command_description(command) -> str:
        commands = {
            0x01: "TRIGGER_SET", 0x02: "AVG_NUM_SET",
            0x06: "AVERAGE_START", 0x07: "AVERAGE_STOP",
            0x0C: "DUT_POWER", 0x0D: "REGULATOR_SET",
            0x11: "SET_POWER_MODE", 0x19: "GET_META_DATA", 0x25: "SET_USER_GAINS",
        }
        code = command[0] if command else -1
        label = commands.get(code, "COMANDO")
        if code == 0x0C and len(command) > 1:
            label = "DUT ON" if command[1] == 1 else "DUT OFF"
        elif code == 0x11 and len(command) > 1:
            label = "MODO AMPERE" if command[1] == 1 else "MODO SOURCE"
        elif code == 0x0D and len(command) > 2:
            return f"{label} ({command[1]:02X} {command[2]:02X})"
        return label

    def list_devices(self) -> List[DeviceInfo]:
        try:
            from ppk2_api.ppk2_api import PPK2_API  # type: ignore
        except Exception as e:
            raise PPK2Error(
                "ppk2-api no está instalado. Instala con: pip install ppk2-api"
            ) from e
        try:
            ports = PPK2_API.list_devices()
        except Exception as e:
            raise PPK2Error(f"No se pudo enumerar dispositivos PPK2: {e}") from e
        return [DeviceInfo(port=p, description="PPK2") for p in ports]

    def connect(self, port: Optional[str] = None) -> None:
        from ppk2_api.ppk2_api import PPK2_API  # type: ignore

        with self._io_lock:
            if self.is_connected():
                return
            old_api = self._api
            if old_api is not None:
                try:
                    old_api.ser.close()
                except Exception:
                    pass
            self._api = None
            self._port = None
            self._pending_raw = b""
            self._measuring = False

        if port is None:
            devices = self.list_devices()
            if not devices:
                raise PPK2Error("No se encontró ningún PPK2 conectado.")
            port = devices[0].port

        try:
            self._api = PPK2_API(port, timeout=1)
            api = self._api

            # ppk2-api logs and swallows serial write failures. Surface them so
            # the UI cannot report a successful command when the device missed it.
            def strict_write(command):
                payload = api._pack_struct(command)
                try:
                    written = api.ser.write(payload)
                    if written != len(payload):
                        raise PPK2Error(f"Escritura incompleta en {port}: {written}/{len(payload)} bytes.")
                    self._log_io(
                        "TX", f"{payload.hex(' ').upper()} · {self._command_description(command)}"
                    )
                except Exception as exc:
                    self._log_io("ERR", f"TX falló ({payload.hex(' ').upper()}): {exc}")
                    raise

            api._write_serial = strict_write
            original_read = api.ser.read

            def traced_read(size=1):
                try:
                    data = original_read(size)
                except Exception as exc:
                    self._log_io("ERR", f"RX serial falló: {exc}")
                    raise
                if data and not self._measuring:
                    preview = data[:16].hex(" ").upper()
                    suffix = " …" if len(data) > 16 else ""
                    self._log_io("RX", f"{len(data)} bytes · {preview}{suffix}")
                return data

            api.ser.read = traced_read

            # ppk2-api decodes the serial buffer as strict UTF-8; binary data
            # left in the buffer makes metadata parsing fail and then every
            # current range uses generic calibration (large errors at low
            # currents).  Ignore non-text bytes and retry a few times.
            def robust_read_metadata():
                self._last_metadata = None
                for _ in range(5):
                    raw = api.ser.read(api.ser.in_waiting)
                    time.sleep(0.1)
                    if not raw or b"Calibrated" not in raw:
                        continue
                    text = raw.decode("utf-8", errors="ignore")
                    if "END" in text and "Calibrated:" in text:
                        self._last_metadata = text
                        return text
                return None

            api._read_metadata = robust_read_metadata

            # Stale measurement bytes must be removed before GET_META_DATA,
            # otherwise they precede the text answer and corrupt the parse.
            try:
                if api.ser.in_waiting:
                    api.ser.read(api.ser.in_waiting)
            except Exception:
                pass

            self._port = port
            # Metadata is only calibration info.  ppk2-api decodes the raw
            # serial buffer as UTF-8 and can raise UnicodeDecodeError when
            # binary samples are still queued; that must not abort the
            # connection, so keep the library defaults and continue.
            try:
                ok = self._api.get_modifiers()
                if ok:
                    self.calibration.set_gains(parse_user_gains(self._last_metadata))
                self._log_io("INFO", f"Metadatos de calibración: {'OK' if ok else 'incompletos'}")
            except Exception as exc:
                ok = None
                self._log_io("WARN", f"Metadatos no disponibles ({type(exc).__name__}: {exc}); "
                                     "se usan calibraciones por defecto.")
            # ppk2-api already applies UG in its conversion. Only collect statistics here.
            original_adc_result = getattr(api, "get_adc_result", None)
            if callable(original_adc_result):
                def calibrated_adc_result(current_range, adc_value):
                    current_a = original_adc_result(current_range, adc_value)
                    return self.calibration.observe(current_range, current_a)

                api.get_adc_result = calibrated_adc_result
        except Exception as e:
            try:
                if self._api is not None and getattr(self._api, "ser", None):
                    self._api.ser.close()
            except Exception:
                pass
            self._api = None
            self._port = None
            self._pending_raw = b""
            self._measuring = False
            raise PPK2Error(f"No se pudo conectar al PPK2 en {port}: {e}") from e

    def disconnect(self) -> None:
        with self._io_lock:
            if self._api is not None:
                try:
                    try:
                        self._api.stop_measuring()
                    except Exception:
                        pass
                    try:
                        self._api.toggle_DUT_power("OFF")
                    except Exception:
                        pass
                finally:
                    try:
                        if getattr(self._api, "ser", None):
                            self._api.ser.close()
                    except Exception:
                        pass
            self._api = None
            self._port = None
            self._pending_raw = b""
            self._measuring = False

    def is_connected(self) -> bool:
        api = self._api
        ser = getattr(api, "ser", None) if api is not None else None
        return bool(ser is not None and getattr(ser, "is_open", True))

    @property
    def port(self) -> Optional[str]:
        return self._port

    def _require(self):
        if not self.is_connected():
            raise PPK2Error("PPK2 no conectado.")

    def get_modifiers(self) -> bool:
        with self._io_lock:
            self._require()
            try:
                r = self._api.get_modifiers()
            except Exception as exc:
                # Some firmware answers with binary data that ppk2-api tries
                # to decode as UTF-8.  Calibration is optional: keep defaults.
                self._log_io("WARN", f"Metadatos no disponibles ({type(exc).__name__}: {exc}); "
                                     "se usan calibraciones por defecto.")
                return False
            return bool(r) if r is not None else False

    def read_user_gains(self):
        with self._io_lock:
            self._require()
            if self._measuring:
                raise PPK2Error("Detené la captura antes de leer la configuración.")
            try:
                self._api._write_serial((0x19,))
                metadata = self._api._read_metadata()
                gains = parse_user_gains(metadata)
                self._api._parse_metadata(metadata)
                self.calibration.set_gains(gains)
                return gains
            except Exception as exc:
                raise PPK2Error(f"No se pudieron leer las ganancias del PPK2: {exc}") from exc

    def set_user_gains(self, gains):
        gains = validate_gains(gains)
        with self._io_lock:
            self._require()
            if self._measuring:
                raise PPK2Error("Detené la captura antes de enviar ganancias.")
            try:
                for index, gain in enumerate(gains):
                    encoded = struct.pack("<f", gain)
                    self._api._write_serial((0x25, index, *encoded))
                    self._api.modifiers["UG"][str(index)] = struct.unpack("<f", encoded)[0]
                self.calibration.set_gains(gains)
            except Exception as exc:
                raise PPK2Error(f"Envío incompleto. Leé la configuración antes de continuar: {exc}") from exc

    def use_source_meter(self) -> None:
        with self._io_lock:
            self._require()
            self._api.use_source_meter()
            self._mode = "source"

    def use_ampere_meter(self) -> None:
        with self._io_lock:
            self._require()
            self._api.use_ampere_meter()
            self._mode = "ampere"

    def set_source_voltage_mv(self, mv: int) -> None:
        with self._io_lock:
            self._require()
            mv = int(max(800, min(5000, mv)))
            self._api.set_source_voltage(mv)

    def toggle_dut_power(self, on: bool) -> None:
        with self._io_lock:
            self._require()
            self._api.toggle_DUT_power("ON" if on else "OFF")

    def start_measuring(self) -> None:
        with self._io_lock:
            self._require()
            if hasattr(self._api, "current_vdd") and self._api.current_vdd is None:
                raise PPK2Error(
                    "Falta configurar la tensión de conversión. "
                    "Configurá el voltaje de salida antes de medir.")
            self._pending_raw = b""
            self._api.remainder = {"sequence": b"", "len": 0}
            self._rx_window_start = time.monotonic()
            self._rx_window_bytes = 0
            self._rx_window_reads = 0
            self._rx_total_bytes = 0
            self._rx_total_reads = 0
            self._measuring = False
            self._api.start_measuring()
            self._measuring = True
            self._log_io("INFO", f"Muestreo iniciado en {self._port}; esperando flujo de datos.")

    def stop_measuring(self) -> None:
        with self._io_lock:
            self._require()
            self._api.stop_measuring()
            if self._measuring:
                self._measuring = False
                self._log_io(
                    "INFO", f"Muestreo detenido: {self._rx_total_bytes} bytes en "
                    f"{self._rx_total_reads} lecturas."
                )

    def get_data(self) -> bytes:
        with self._io_lock:
            self._require()
            raw = self._api.get_data()
            if self._measuring:
                now = time.monotonic()
                self._rx_window_reads += 1
                self._rx_total_reads += 1
                if raw:
                    self._rx_window_bytes += len(raw)
                    self._rx_total_bytes += len(raw)
                elapsed = now - self._rx_window_start
                if elapsed >= 1.0:
                    samples = self._rx_window_bytes // 4
                    self._log_io(
                        "RX", f"Muestreo: {self._rx_window_bytes} bytes / {samples} muestras "
                        f"en {elapsed:.1f} s ({self._rx_window_reads} consultas); "
                        f"total {self._rx_total_bytes} bytes / {self._rx_total_reads} consultas."
                    )
                    self._rx_window_start = now
                    self._rx_window_bytes = 0
                    self._rx_window_reads = 0
            combined = self._pending_raw + (raw or b"")
            complete = len(combined) - (len(combined) % 4)
            self._pending_raw = combined[complete:]
            return combined[:complete]

    def get_samples(self, buf: bytes) -> Tuple[List[float], List[int]]:
        with self._io_lock:
            self._require()
            samples, bits = self._api.get_samples(buf)
            return [float(s) for s in samples], list(bits or [])

    def read_samples(self) -> Tuple[List[float], List[int]]:
        with self._io_lock:
            buf = self.get_data()
            if not buf:
                return [], []
            return self.get_samples(buf)


class FakePPK2(BasePPK2):
    """Synthetic PPK2 that generates a realistic-ish current profile.

    Active state: ~6 mA base between periodic radio bursts of 30-50 mA and a
    higher boot spike (~60 mA decaying during the first 50 ms) right after
    power-on. Currents are in uA (same as real API) and never go below 0.1 mA.
    """

    MIN_UA = 100.0      # 0.1 mA floor (never below 0.1 mA)
    MAX_BURST_UA = 50000.0  # 50 mA ceiling for non-boot samples
    BOOT_PEAK_UA = 60000.0  # 60 mA boot spike (higher than any burst)
    BOOT_WIDTH_S = 0.05

    def __init__(
        self,
        seed: int = 1,
        burst_period_s: float = 1.0,
        burst_width_s: float = 0.12,
        burst_peak_ua: float = 45000.0,
        burst_base_ua: float = 6000.0,
        sleep_ua: float = 100.0,
        boot_spike: bool = True,
        model: str = "default",
        resistance_ohm: float = 1000.0,
        nominal_voltage_mv: int = 3600,
        brownout_mv: Optional[int] = None,
        peak_change_mv: Optional[int] = None,
        peak_change_ratio: float = 1.7,
    ):
        """
        seed: RNG seed for reproducible noise.
        burst_period_s / burst_width_s: period and width of the periodic radio bursts.
        burst_peak_ua: nominal burst peak (uA); each burst varies ~0.72x..1.10x
            around it so peaks land in the 30-50 mA range with the defaults.
        burst_base_ua: active-state base current between bursts (uA), ~6 mA.
        sleep_ua: baseline sleep current (uA) used when set_sleep_mode(True).
        boot_spike: include a boot current spike in the first 50 ms after power-on.
        model: "default" (original shape), "ldo" (constant with V), "switched"
            (current ~ 1/V) or "resistive" (I = V/R, no bursts/noise).
        resistance_ohm: R used by the "resistive" model.
        nominal_voltage_mv: reference voltage for the "switched" model.
        brownout_mv: if set, the mock DUT resets below this voltage (current
            falls to ~0 briefly and then shows a fresh boot spike).
        peak_change_mv / peak_change_ratio: change the active-event peak near
            the cutoff so anomaly detection can be exercised.
        """
        self.calibration = RangeCalibration()
        self._connected = False
        self._port = "MOCK"
        self._mode = "source"
        self._voltage_mv = 3600
        self._dut_on = False
        self._measuring = False
        self._t0 = 0.0
        self._rng = random.Random(seed)
        self._lock = threading.Lock()
        self._sample_cursor = 0  # samples generated since start
        self._burst_period_s = max(0.01, float(burst_period_s))
        self._burst_width_s = max(0.001, float(burst_width_s))
        self._burst_peak_ua = float(burst_peak_ua)
        self._burst_base_ua = max(self.MIN_UA, float(burst_base_ua))
        self._sleep_ua = max(self.MIN_UA, float(sleep_ua))
        self._boot_spike = bool(boot_spike)
        self._sleep_mode = False  # mock-only: when True the DUT is in deep sleep (no bursts)
        self._model = str(model or "default").lower()
        self._resistance_ohm = max(1e-6, float(resistance_ohm))
        self._nominal_mv = max(1, int(nominal_voltage_mv))
        self._brownout_mv = int(brownout_mv) if brownout_mv is not None else None
        self._peak_change_mv = (int(peak_change_mv) if peak_change_mv is not None
                                else (self._brownout_mv + 300 if self._brownout_mv is not None else None))
        self._peak_change_ratio = max(0.01, float(peak_change_ratio))
        self._reset_until_s = -1.0
        self._boot_until_s = -1.0

    def list_devices(self) -> List[DeviceInfo]:
        return [DeviceInfo(port="MOCK", description="FakePPK2 (simulación)")]

    def connect(self, port: Optional[str] = None) -> None:
        self._connected = True
        self._port = port or "MOCK"

    def disconnect(self) -> None:
        self._measuring = False
        self._dut_on = False
        self._connected = False

    def is_connected(self) -> bool:
        return self._connected

    @property
    def port(self) -> Optional[str]:
        return self._port

    def use_source_meter(self) -> None:
        self._mode = "source"

    def use_ampere_meter(self) -> None:
        self._mode = "ampere"

    def set_source_voltage_mv(self, mv: int) -> None:
        self._voltage_mv = int(max(800, min(5000, mv)))
        if (self._brownout_mv is not None and self._dut_on
                and self._voltage_mv < self._brownout_mv):
            now_s = self._sample_cursor / float(SAMPLE_RATE_HZ)
            self._reset_until_s = now_s + 0.20
            self._boot_until_s = now_s + 0.20 + self.BOOT_WIDTH_S
        if self._peak_change_mv is not None and self._voltage_mv <= self._peak_change_mv:
            self._boot_until_s = max(self._boot_until_s,
                                     self._sample_cursor / float(SAMPLE_RATE_HZ))

    def toggle_dut_power(self, on: bool) -> None:
        self._dut_on = bool(on)
        if not on:
            # reset cursor so next ON gives a nice boot spike
            self._sample_cursor = 0

    def start_measuring(self) -> None:
        if not self._connected:
            raise PPK2Error("Mock no conectado")
        self._measuring = True
        self._t0 = time.time()

    def stop_measuring(self) -> None:
        self._measuring = False

    def set_sleep_mode(self, enabled: bool = True) -> None:
        """Mock-only helper: simulate the DUT entering deep sleep.

        When enabled, the periodic radio bursts are suppressed and only the
        ~sleep_ua baseline with a small amount of noise remains. The real PPK2
        driver does not have this method; it exists so demos/tests can show a
        realistic sleep capture. Default is False (normal mock profile).
        """
        self._sleep_mode = bool(enabled)

    def _scale_ua(self, ua: float) -> float:
        """Apply the selected voltage-dependence model to a mock current."""
        if self._model == "ldo":
            factor = 1.0
        elif self._model == "switched":
            factor = self._nominal_mv / max(1.0, float(self._voltage_mv))
        else:
            factor = 1.0
        if self._peak_change_mv is not None and self._voltage_mv <= self._peak_change_mv:
            factor *= self._peak_change_ratio
        return max(self.MIN_UA, ua * factor)

    def _profile_ua(self, t_s: float) -> float:
        """Current in uA for time t_s since DUT on."""
        if not self._dut_on:
            return self.MIN_UA
        # Resistive model: exact I = V/R, no bursts, no noise, no boot spike.
        if self._model == "resistive":
            return max(0.0, self._voltage_mv * 1000.0 / self._resistance_ohm)
        # Brownout/restart: current collapses to ~0 and a boot spike follows.
        if t_s < self._reset_until_s:
            return 1.0
        if self._sleep_mode:
            # Deep sleep: ~sleep_ua baseline with small noise, never below 0.1 mA.
            base = self._sleep_ua + self._rng.gauss(0, 8.0)
            return self._scale_ua(base)
        # Boot: starts at BOOT_PEAK_UA and decays to the active base.
        if self._boot_spike and (t_s < self.BOOT_WIDTH_S or t_s < self._boot_until_s):
            boot_start = min(t_s, max(0.0, self._boot_until_s - self.BOOT_WIDTH_S))
            frac_t = min(1.0, max(0.0, (t_s - boot_start) / self.BOOT_WIDTH_S))
            boot_peak = max(self.BOOT_PEAK_UA, self._burst_base_ua + 30000.0)
            base = self._burst_base_ua + (boot_peak - self._burst_base_ua) * (1.0 - frac_t)
            return self._scale_ua(base + self._rng.gauss(0, 200.0))
        period = self._burst_period_s
        burst_w = min(self._burst_width_s, period * 0.9)
        burst_start = min(period / 2.0, max(0.0, period - burst_w))
        burst_idx = int(t_s // period)
        phase = t_s - burst_idx * period
        if burst_start <= phase < burst_start + burst_w:
            # Shaped burst; deterministic peak per burst -> 30-50 mA spread.
            x = (phase - burst_start) / burst_w
            envelope = math.sin(math.pi * x)
            frac = (burst_idx * 0.61803398875) % 1.0
            nominal_peak = self._burst_peak_ua * (0.72 + 0.38 * frac)
            span = nominal_peak - self._burst_base_ua
            base = self._burst_base_ua + span * envelope
            # sub-bursts (same relative shape as the original mock)
            base += 0.10 * nominal_peak * max(0.0, math.sin(2 * math.pi * x * 3)) * envelope
            base += self._rng.gauss(0, 200.0)
            return max(self.MIN_UA, min(self.MAX_BURST_UA * 4, self._scale_ua(base)))
        # Between bursts: active-state base (~6 mA).
        base = self._burst_base_ua + self._rng.gauss(0, 180.0)
        return max(self.MIN_UA, min(self.MAX_BURST_UA, self._scale_ua(base)))

    def get_data(self) -> bytes:
        """Return fake 'raw' bytes. We encode samples as float32 for the mock path.

        The real API returns device-specific bytes parsed by get_samples().
        For the mock we bypass get_samples parsing by using a sentinel format:
        a header b"FAKE" followed by float32 little-endian microamp samples.
        """
        if not self._measuring:
            return b""
        # Generate chunks equivalent to ~10ms of data per poll to keep UI responsive
        n = 1000  # 1000 samples = 10ms at 100kSPS
        import struct
        out = bytearray()
        out += b"FAKE"
        with self._lock:
            start = self._sample_cursor
            self._sample_cursor += n
        for i in range(n):
            t_s = (start + i) / SAMPLE_RATE_HZ
            ua = self._profile_ua(t_s)
            out += struct.pack("<f", float(ua))
        # Simulate device pacing roughly
        time.sleep(0.01)
        return bytes(out)

    def get_samples(self, buf: bytes) -> Tuple[List[float], List[int]]:
        """Parse mock buffer produced by get_data()."""
        import struct
        if not buf:
            return [], []
        # Mock format
        if buf.startswith(b"FAKE"):
            payload = buf[4:]
            n = len(payload) // 4
            samples = list(struct.unpack("<" + "f" * n, payload[: n * 4]))
            if self._dut_on and not self._sleep_mode and self._model != "resistive":
                bits = [0xFF if s >= 15000.0 else 0 for s in samples]
            else:
                bits = [0] * n
            limits = (50, 500, 5000, 50000)
            samples = [self.calibration.apply(sum(s >= limit for limit in limits), s * 1e-6) * 1e6
                       for s in samples]
            return samples, bits
        # Fallback: treat as real bytes (should not happen for mock)
        return [], []
