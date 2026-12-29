"""Optional, passive Star Citizen screen diagnostics for Serenity v1.3.8.

Neither sensor reads game memory, changes game data, presses keys, nor triggers music.
The ETA predictor can be selected by the desktop UI as an EXPERIMENTAL alternative;
the flash observer can only report a possible exit flash for diagnostic comparison.
"""
from __future__ import annotations

import math
import statistics
import threading
import time
from collections import deque
from dataclasses import dataclass
from queue import Empty, SimpleQueue


@dataclass(frozen=True)
class ETAForecast:
    seconds: float
    phase: str
    acceleration_km_s2: float
    confidence: float


class PredictiveETAModel:
    """Estimate deceleration from screen-OCR distance/speed history.

    The provided sample code assumed known acceleration and its deceleration
    distance equation was inconsistent. Here measurements are authoritative.
    A physical prediction is *bounded against* the existing calibrated ETA,
    so an incorrect instantaneous acceleration cannot cause a giant cue jump.
    This is a TEST mode, not a replacement for the proven timing.
    """
    def __init__(self):
        self.samples = deque(maxlen=18)

    def reset(self):
        self.samples.clear()

    def observe(self, distance_km: float, speed_km_s: float | None, at: float):
        if speed_km_s is None or not (250 < speed_km_s < 330001):
            return
        if not (math.isfinite(distance_km) and math.isfinite(at)):
            return
        if self.samples and (at <= self.samples[-1][0] or distance_km > self.samples[-1][1] * 1.001 + 1000):
            # Out-of-order or a different waypoint: don't corrupt the fit.
            return
        self.samples.append((at, distance_km, speed_km_s))

    def forecast(self, distance_km: float, calibrated_eta: float | None,
                 calibration_shift: float = 0.0) -> ETAForecast | None:
        if calibrated_eta is None or calibrated_eta <= 0 or len(self.samples) < 4:
            return None
        recent = list(self.samples)[-8:]
        if recent[-1][0] - recent[0][0] < 4.0:
            return None
        speeds = [v for _, _, v in recent[-3:]]
        speed = statistics.median(speeds)
        trends = []
        for (t0, _, v0), (t1, _, v1) in zip(recent, recent[1:]):
            dt = t1 - t0
            if 0.4 <= dt <= 14:
                trends.append((v1-v0)/dt)
        if len(trends) < 2:
            return None
        accel = max(-15000.0, min(15000.0, statistics.median(trends[-5:])))
        if accel < -75:
            # Solve d = v*t + 1/2*a*t^2 for the first nonnegative root.
            discriminant = speed*speed + 2*accel*distance_km
            if discriminant <= 0:
                return None  # Extrapolated speed would reach zero before arrival.
            seconds_physics = (-speed + math.sqrt(discriminant)) / accel
            phase = 'DECELERATING'
        else:
            seconds_physics = distance_km / max(250.0, speed)
            phase = 'ACCELERATING' if accel > 100 else 'CRUISING'
        if not math.isfinite(seconds_physics) or seconds_physics <= 0 or seconds_physics > 120:
            return None
        # Calibration already incorporates the operator's saved timing offset.
        # Compare pure travel times, then apply only a LIMITED correction.
        calibrated_physical = calibrated_eta - calibration_shift
        difference = max(-4.0, min(4.0, seconds_physics - calibrated_physical))
        confidence = min(0.65, 0.15 + 0.05 * len(trends))
        adjusted = calibrated_eta + confidence * difference
        return ETAForecast(max(0.1, adjusted), phase, accel, confidence)


class FlashClassifier:
    """Conservative optical-change detector; NEVER an audio trigger.

    A single white pixel is not evidence of exit. We require multiple frames
    of comparatively dark travel followed by a broad brightness rise.
    Brightness thresholds are experimental and may miss some exit effects.
    """
    def __init__(self):
        self.reset()

    def reset(self):
        self.dark_frames = 0
        self.dark_mean = None
        self.dark_fraction = 0.0
        self.pending_bright = 0
        self.detected = False

    def observe(self, mean: float, bright_fraction: float) -> bool:
        if self.detected:
            return False
        is_dark = mean < 100 and bright_fraction < 0.08
        if is_dark:
            self.dark_frames += 1
            self.dark_mean = mean if self.dark_mean is None else 0.85*self.dark_mean + .15*mean
            self.dark_fraction = .85*self.dark_fraction + .15*bright_fraction
            self.pending_bright = 0
            return False
        enough_dark = self.dark_frames >= 5 and self.dark_mean is not None
        sudden_rise = (mean > self.dark_mean + 40 and
                       bright_fraction > self.dark_fraction + .13 and
                       bright_fraction >= .16) if enough_dark else False
        self.pending_bright = (self.pending_bright + 1) if sudden_rise else 0
        # Strong broad flash can be just one video frame at 8 Hz.
        strong = sudden_rise and mean >= 155 and bright_fraction >= .38
        if enough_dark and (strong or self.pending_bright >= 2):
            self.detected = True
            return True
        return False


class FlashExitObserver:
    """Own screen-capture thread; passive exit-flash candidate timestamps only."""
    def __init__(self, monitor_id: int):
        self.monitor_id = monitor_id
        self._armed = threading.Event()
        self._stop = threading.Event()
        self._started = False
        self._queue = SimpleQueue()
        self._thread = threading.Thread(target=self._run, daemon=True, name='serenity-flash-diagnostic')
        self._thread.start()

    def arm(self):
        self._armed.set()

    def disarm(self):
        self._armed.clear()

    def drain(self) -> list[dict]:
        events = []
        for _ in range(16):
            try:
                events.append(self._queue.get_nowait())
            except Empty:
                break
        return events

    def close(self):
        self._stop.set()
        self._thread.join(timeout=1.0)

    def _run(self):
        try:
            import mss
            from PIL import Image, ImageOps
            with mss.mss() as sct:
                if not 1 <= self.monitor_id < len(sct.monitors):
                    raise ValueError(f'Flash observer monitor {self.monitor_id} unavailable')
                monitor = sct.monitors[self.monitor_id]
                # Center is where exit glare is expected; never uses full-screen maxima.
                width = min(320, monitor['width'])
                height = min(240, monitor['height'])
                region = dict(left=monitor['left'] + (monitor['width']-width)//2,
                              top=monitor['top'] + (monitor['height']-height)//2,
                              width=width, height=height)
                detector = FlashClassifier()
                was_armed = False
                while not self._stop.is_set():
                    enabled = self._armed.is_set()
                    if not enabled:
                        if was_armed:
                            detector.reset()
                        was_armed = False
                        self._stop.wait(.12)
                        continue
                    was_armed = True
                    frame = sct.grab(region)
                    image = Image.frombytes('RGB', frame.size, frame.rgb)
                    gray = ImageOps.grayscale(image.resize((64, 48)))
                    pixels = gray.histogram()
                    total = sum(pixels)
                    mean = sum(level * number for level, number in enumerate(pixels))/max(1, total)
                    broad_bright = sum(pixels[215:])/max(1, total)
                    captured = time.monotonic()
                    if detector.observe(mean, broad_bright):
                        self._queue.put({'type':'flash', 'at':captured,
                                         'mean':round(mean,1), 'bright_fraction':round(broad_bright,3)})
                    self._stop.wait(.12)
        except Exception as exc:
            self._queue.put({'type':'flash_error', 'message':str(exc)})
