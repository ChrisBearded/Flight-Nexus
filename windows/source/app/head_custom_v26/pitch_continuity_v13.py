"""Frame-time based smooth pitch response for v13 experimental output.

One final low-pass stage is applied to mapped pitch instead of a second
fixed per-frame mapper filter. No input devices, camera, or game connection.
"""
import math
import time

class PitchContinuity:
    def __init__(self, slow_tau=0.20, moving_tau=0.08, moving_threshold=0.85):
        if not (0 < moving_tau < slow_tau):
            raise ValueError("Invalid pitch filter timing")
        self.slow_tau=float(slow_tau)
        self.moving_tau=float(moving_tau)
        self.moving_threshold=float(moving_threshold)
        self.reset()

    def reset(self):
        self.value=0.0
        self.last_time=None

    def update(self, pitch, now=None):
        pitch=float(pitch)
        if not math.isfinite(pitch):
            raise ValueError("Invalid pitch")
        now=time.monotonic() if now is None else float(now)
        if not math.isfinite(now):
            raise ValueError("Invalid timestamp")
        dt=(1./30.) if self.last_time is None else max(.001,min(.20,now-self.last_time))
        self.last_time=now
        difference=pitch-self.value
        tau=self.moving_tau if abs(difference)>self.moving_threshold else self.slow_tau
        alpha=-math.expm1(-dt/tau)
        self.value+=alpha*difference
        return self.value
