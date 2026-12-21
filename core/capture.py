"""Acquisition thread, buffering, decimation and trigger detection.

The capture runs in a background thread and communicates with the UI through
queue.Queue messages. No tkinter imports here.

Samples from the PPK2 are in microamps (uA) at 100 kSPS.
For calculations we use mA; for plotting we use decimated min/max envelopes so
peaks are not lost.
"""
from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import numpy as np

from .ppk2_driver import BasePPK2, SAMPLE_RATE_HZ


def ua_to_ma(values_ua: np.ndarray) -> np.ndarray:
    return values_ua / 1000.0


def decimate_minmax(x: np.ndarray, y: np.ndarray, max_points: int = 4000) -> Tuple[np.ndarray, np.ndarray]:
    """Min/max decimation that preserves peaks.

    Returns (x_decimated, y_decimated) where each bin contributes up to 2 points
    (min and max) in time order. If data is already small, returns it unchanged.
    """
    n = len(y)
    if n <= max_points or max_points < 4:
        return x, y
    # number of bins (each gives 2 points)
    bins = max_points // 2
    edges = np.linspace(0, n, bins + 1, dtype=np.int64)
    xs: List[float] = []
    ys: List[float] = []
    for i in range(bins):
        s = int(edges[i])
        e = int(edges[i + 1])
        if e <= s:
            continue
        seg_y = y[s:e]
        seg_x = x[s:e]
        i_min = int(np.argmin(seg_y))
        i_max = int(np.argmax(seg_y))
        # keep time order
        if i_min <= i_max:
            xs.extend([float(seg_x[i_min]), float(seg_x[i_max])])
            ys.extend([float(seg_y[i_min]), float(seg_y[i_max])])
        else:
            xs.extend([float(seg_x[i_max]), float(seg_x[i_min])])
            ys.extend([float(seg_y[i_max]), float(seg_y[i_min])])
    return np.asarray(xs, dtype=np.float64), np.asarray(ys, dtype=np.float64)


def band_stats(
    y: np.ndarray,
    sample_rate_hz: int = SAMPLE_RATE_HZ,
    max_bins: int = 480,
    smooth_bins: int = 5,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Build a min/max band plus a moving-average line for plotting.

    Returns (t_s, y_min, y_max, y_avg) where each bin holds the min/max/mean
    of the samples in that time slice and y_avg is smoothed with a moving
    average of ``smooth_bins`` bins. Sample units are preserved.
    """
    arr = np.asarray(y, dtype=np.float64)
    n = arr.size
    empty = np.empty(0, dtype=np.float64)
    if n == 0:
        return empty, empty, empty, empty
    bins = int(max(1, min(max_bins, n)))
    edges = np.linspace(0, n, bins + 1).astype(np.int64)
    t = np.empty(bins, dtype=np.float64)
    ymin = np.empty(bins, dtype=np.float64)
    ymax = np.empty(bins, dtype=np.float64)
    yavg = np.empty(bins, dtype=np.float64)
    sr = float(sample_rate_hz) if sample_rate_hz else float(SAMPLE_RATE_HZ)
    for i in range(bins):
        s = int(edges[i])
        e = int(edges[i + 1])
        if e <= s:
            e = min(n, s + 1)
        if e <= s:
            e = s + 1
        seg = arr[s:e]
        t[i] = ((s + e - 1) / 2.0) / sr
        ymin[i] = float(seg.min())
        ymax[i] = float(seg.max())
        yavg[i] = float(seg.mean())
    k = int(smooth_bins)
    if k > 1 and bins > k:
        kernel = np.ones(k, dtype=np.float64) / k
        pad = k // 2
        padded = np.pad(yavg, (pad, k - 1 - pad), mode="edge")
        yavg = np.convolve(padded, kernel, mode="valid")[:bins]
    return t, ymin, ymax, yavg


@dataclass
class CaptureStats:
    avg_ma: float = 0.0
    min_ma: float = 0.0
    max_ma: float = 0.0
    duration_s: float = 0.0
    n_samples: int = 0


def compute_stats(samples_ma: np.ndarray, sample_rate_hz: int = SAMPLE_RATE_HZ) -> CaptureStats:
    if samples_ma.size == 0:
        return CaptureStats()
    return CaptureStats(
        avg_ma=float(np.mean(samples_ma)),
        min_ma=float(np.min(samples_ma)),
        max_ma=float(np.max(samples_ma)),
        duration_s=float(samples_ma.size) / float(sample_rate_hz),
        n_samples=int(samples_ma.size),
    )


@dataclass
class CaptureConfig:
    # mode: "fixed" or "trigger"
    mode: str = "fixed"
    duration_s: float = 10.0
    # trigger settings
    trig_source: str = "current"  # "current" or "digital"
    trig_digital_pin: int = 0  # 0..7 (D0..D7)
    trig_current_ma: float = 1.0
    trig_stop_below_ma: Optional[float] = None  # if None uses trig_current_ma
    trig_pre_s: float = 0.0
    trig_post_s: float = 0.0
    trig_max_s: float = 30.0  # safety timeout for trigger mode
    # filtering
    ignore_first_ms: float = 50.0  # ignore range-switch transients for stats
    sample_rate_hz: int = SAMPLE_RATE_HZ
    # plot decimation
    plot_max_points: int = 4000


class CaptureResult:
    def __init__(self, samples_ma: np.ndarray, sample_rate_hz: int = SAMPLE_RATE_HZ, config: Optional[CaptureConfig] = None):
        self.samples_ma = samples_ma  # full data
        self.sample_rate_hz = sample_rate_hz
        self.config = config or CaptureConfig()
        self.stats_all = compute_stats(samples_ma, sample_rate_hz)
        # stats ignoring initial transient
        ignore_n = int((self.config.ignore_first_ms / 1000.0) * sample_rate_hz)
        if 0 < ignore_n < samples_ma.size:
            self.stats = compute_stats(samples_ma[ignore_n:], sample_rate_hz)
            # keep duration as full capture duration (more intuitive) but avg/min/max filtered
            self.stats.duration_s = self.stats_all.duration_s
            self.stats.n_samples = self.stats_all.n_samples
        else:
            self.stats = self.stats_all

    def time_axis_s(self) -> np.ndarray:
        return np.arange(self.samples_ma.size, dtype=np.float64) / float(self.sample_rate_hz)

    def decimated_for_plot(self, max_points: int = 4000) -> Tuple[np.ndarray, np.ndarray]:
        return decimate_minmax(self.time_axis_s(), self.samples_ma, max_points=max_points)

    def band_for_plot(self, max_bins: int = 480, smooth_bins: int = 5):
        """Return (t_s, y_min_ma, y_max_ma, y_avg_ma) for a band + mean plot."""
        return band_stats(self.samples_ma, self.sample_rate_hz,
                          max_bins=max_bins, smooth_bins=smooth_bins)


class CaptureThread(threading.Thread):
    """Background acquisition thread.

    Messages put into msg_queue are dicts with keys:
      type: 'progress'|'done'|'error'|'status'
    """

    def __init__(self, ppk2: BasePPK2, config: CaptureConfig, msg_queue: "queue.Queue[dict]"):
        super().__init__(daemon=True)
        self.ppk2 = ppk2
        self.config = config
        self.msg_queue = msg_queue
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        try:
            result = self._run_capture()
            self.msg_queue.put({"type": "done", "result": result})
        except Exception as e:
            self.msg_queue.put({"type": "error", "error": str(e)})

    def _emit_progress(self, samples_collected: int, target_samples: int, note: str = "",
                       preview: Optional[Tuple[List[float], List[float]]] = None) -> None:
        pct = 0.0
        if target_samples > 0:
            pct = min(100.0, 100.0 * samples_collected / target_samples)
        msg = {
            "type": "progress",
            "samples": samples_collected,
            "target": target_samples,
            "percent": pct,
            "note": note,
        }
        if preview is not None:
            msg["preview"] = preview
        self.msg_queue.put(msg)

    @staticmethod
    def _preview_from_chunks(chunks: List[np.ndarray], sample_rate_hz: int,
                             max_preview_samples: int = 2_000_000,
                             max_points: int = 1200) -> Optional[Tuple[List[float], List[float]]]:
        """Build a min/max decimated preview (seconds, mA) for the live plot.

        Only a bounded tail of the data is used so long captures don't slow down
        the acquisition thread. Returns None if there is nothing to show yet.
        """
        if not chunks:
            return None
        try:
            total = sum(int(c.size) for c in chunks)
            if total <= 0:
                return None
            if total <= max_preview_samples:
                data = np.concatenate(chunks)
                start = 0
            else:
                # keep the newest chunks up to the cap
                keep: List[np.ndarray] = []
                acc = 0
                for c in reversed(chunks):
                    keep.append(c)
                    acc += int(c.size)
                    if acc >= max_preview_samples:
                        break
                keep.reverse()
                data = np.concatenate(keep)
                if data.size > max_preview_samples:
                    data = data[-max_preview_samples:]
                start = total - data.size
            idx = np.arange(start, start + data.size, dtype=np.float64)
            t = idx / float(sample_rate_hz)
            y = data.astype(np.float64) / 1000.0  # uA -> mA
            x, y = decimate_minmax(t, y, max_points=max_points)
            return x.tolist(), y.tolist()
        except Exception:
            return None

    def _read_samples(self):
        reader = getattr(self.ppk2, "read_samples", None)
        if callable(reader):
            return reader()
        buf = self.ppk2.get_data()
        return self.ppk2.get_samples(buf) if buf else ([], [])

    def _run_capture(self) -> CaptureResult:
        cfg = self.config
        sr = cfg.sample_rate_hz
        # Buffers: collect in chunks then concatenate once at the end.
        chunks: List[np.ndarray] = []
        total = 0

        def append_samples(samples_uA: List[float]) -> int:
            nonlocal total
            if not samples_uA:
                return 0
            arr = np.asarray(samples_uA, dtype=np.float32)
            chunks.append(arr)
            total += arr.size
            return arr.size

        # Drain any stale data
        _ = self.ppk2.get_data()

        mode = (cfg.mode or "fixed").lower()
        if mode == "trigger":
            return self._run_trigger_capture(chunks, sr)

        # Fixed duration capture
        target = max(1, int(cfg.duration_s * sr))
        last_emit = 0.0
        last_data = time.monotonic()
        self._emit_progress(0, target, "Capturando...")

        while not self._stop_event.is_set() and total < target:
            samples_uA, _bits = self._read_samples()
            if samples_uA:
                append_samples(samples_uA)
                last_data = time.monotonic()
            else:
                if time.monotonic() - last_data > 5.0:
                    raise RuntimeError("No se reciben muestras del PPK2 durante 5 segundos. Verifica la conexión USB y vuelve a intentar.")
                time.sleep(0.005)

            now = time.time()
            if now - last_emit >= 0.1:
                preview = self._preview_from_chunks(chunks, sr)
                self._emit_progress(total, target, "Capturando...", preview=preview)
                last_emit = now

        # Concatenate and trim to target
        if chunks:
            data_uA = np.concatenate(chunks)
        else:
            data_uA = np.empty((0,), dtype=np.float32)
        if data_uA.size > target:
            data_uA = data_uA[:target]

        data_ma = ua_to_ma(data_uA.astype(np.float64))
        if data_ma.size == 0:
            raise RuntimeError("La captura se detuvo antes de recibir muestras.")
        self._emit_progress(data_ma.size, target, "Completo")
        return CaptureResult(samples_ma=data_ma, sample_rate_hz=sr, config=cfg)

    def _run_trigger_capture(self, chunks: List[np.ndarray], sr: int) -> CaptureResult:
        cfg = self.config
        is_digital = (cfg.trig_source or "current").lower() == "digital"
        pin = max(0, min(7, int(cfg.trig_digital_pin)))
        pin_mask = 1 << pin
        thresh = float(cfg.trig_current_ma) * 1000.0  # to uA
        stop_below = float(cfg.trig_stop_below_ma if cfg.trig_stop_below_ma is not None else cfg.trig_current_ma) * 1000.0
        max_samples = max(1, int(cfg.trig_max_s * sr))
        pre_samples = max(0, int(cfg.trig_pre_s * sr))
        post_samples = max(0, int(cfg.trig_post_s * sr))

        wait_note = f"Esperando disparo (D{pin})..." if is_digital else "Esperando disparo..."
        no_trig_stop_msg = (
            f"La captura se detuvo sin recibir disparo en el pin D{pin}."
            if is_digital
            else "La captura se detuvo sin alcanzar el umbral de disparo."
        )
        no_trig_empty_msg = (
            f"No se recibió disparo en el pin D{pin}; no se generó una captura."
            if is_digital
            else "No se alcanzó el umbral de disparo; no se generó una captura."
        )

        # rolling pre-trigger buffer (uA)
        pre_buf = np.empty((0,), dtype=np.float32)
        triggered = False
        post_remaining = None
        collected = 0
        last_emit = 0.0
        last_data = time.monotonic()
        started = last_data
        self.msg_queue.put({"type": "status", "note": wait_note})

        while not self._stop_event.is_set() and collected < max_samples:
            if time.monotonic() - started >= float(cfg.trig_max_s):
                break
            samples_uA, bits = self._read_samples()
            if not samples_uA:
                if time.monotonic() - last_data > 5.0:
                    raise RuntimeError("No se reciben muestras del PPK2 durante 5 segundos. Verifica la conexión USB y vuelve a intentar.")
                time.sleep(0.005)
                continue
            last_data = time.monotonic()
            arr = np.asarray(samples_uA, dtype=np.float32)

            if is_digital:
                if len(bits) >= arr.size:
                    bits_arr = np.asarray(bits[:arr.size], dtype=np.uint8)
                else:
                    bits_arr = np.zeros(arr.size, dtype=np.uint8)
                    if bits:
                        bits_arr[:len(bits)] = np.asarray(bits, dtype=np.uint8)
                trig_cond = (bits_arr & pin_mask) != 0
                stop_cond = ~trig_cond
            else:
                trig_cond = arr >= thresh
                stop_cond = arr < stop_below

            if not triggered:
                # Look for rising edge
                above = np.where(trig_cond)[0]
                if above.size == 0:
                    # keep only pre-trigger tail
                    if pre_samples > 0:
                        pre_buf = np.concatenate([pre_buf, arr])[-pre_samples:]
                    # progress: waiting
                    now = time.time()
                    if now - last_emit >= 0.2:
                        self.msg_queue.put({"type": "progress", "samples": 0, "target": 1, "percent": 0.0, "note": wait_note})
                        last_emit = now
                    continue
                # Triggered
                trig_idx = int(above[0])
                triggered = True
                self.msg_queue.put({"type": "status", "note": "Disparo detectado, capturando..."})
                # include pre-buffer and samples from trigger point onward
                start = max(0, trig_idx - pre_samples) if pre_samples > 0 else trig_idx
                to_take = arr[start:]
                if pre_buf.size > 0 and pre_samples > 0:
                    # pre_buf already trimmed to pre_samples; combine with the part before trig in this chunk
                    pre_part = arr[:trig_idx]
                    combined_pre = np.concatenate([pre_buf, pre_part])[-pre_samples:]
                    to_take = np.concatenate([combined_pre, arr[trig_idx:]])
                chunks.append(to_take.astype(np.float32))
                collected += to_take.size
                post_remaining = None
            else:
                chunks.append(arr)
                collected += arr.size
                # determine stop condition: fallen below threshold / pin LOW -> collect post samples then stop
                if post_remaining is None:
                    if np.any(stop_cond):
                        # start counting post samples from the first falling-edge index
                        idx = int(np.where(stop_cond)[0][0])
                        already_post = arr.size - idx
                        post_remaining = max(0, post_samples - already_post)
                        if post_remaining == 0:
                            break
                else:
                    post_remaining -= arr.size
                    if post_remaining <= 0:
                        break

            now = time.time()
            if now - last_emit >= 0.1:
                self.msg_queue.put({"type": "progress", "samples": collected, "target": max_samples, "percent": min(99.0, 100.0 * collected / max_samples), "note": "Capturando (disparo)..."})
                last_emit = now

        if not triggered:
            raise RuntimeError(no_trig_stop_msg)
        if chunks:
            data_uA = np.concatenate(chunks)
        else:
            # include prebuffer if nothing triggered (timeout) so user sees something
            data_uA = pre_buf if pre_buf.size else np.empty((0,), dtype=np.float32)
        if data_uA.size > max_samples:
            data_uA = data_uA[:max_samples]
        data_ma = ua_to_ma(data_uA.astype(np.float64))
        if data_ma.size == 0:
            raise RuntimeError(no_trig_empty_msg)
        self._emit_progress(data_ma.size, max_samples, "Completo")
        return CaptureResult(samples_ma=data_ma, sample_rate_hz=sr, config=cfg)
