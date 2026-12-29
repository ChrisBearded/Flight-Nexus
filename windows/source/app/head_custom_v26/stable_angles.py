"""Standalone head-pose conditioner for experimental Flight Nexus v7.

Filters *measured* pitch/yaw/roll before the game response curves amplify noise.
3-sample median rejects flicker, then a velocity-adaptive 1-Euro filter keeps
still poses stable while allowing intentional turns to respond.
No hardware access, recording, or external dependencies beyond NumPy.
"""
from collections import deque
import math
import numpy as np

class StableAxes:
    def __init__(self, min_cutoff=0.85, beta=0.055, d_cutoff=1.3):
        self.min_cutoff = float(min_cutoff)
        self.beta = float(beta)
        self.d_cutoff = float(d_cutoff)
        self.history = deque(maxlen=3)
        self.filtered = None
        self.prev_median = None
        self.filtered_speed = np.zeros(3, dtype=float)
        self.last_time = None

    def reset(self):
        self.history.clear()
        self.filtered = None
        self.prev_median = None
        self.filtered_speed[:] = 0
        self.last_time = None

    @staticmethod
    def alpha(cutoff, dt):
        return (2 * math.pi * cutoff * dt) / (1.0 + 2 * math.pi * cutoff * dt)

    def update(self, angles, timestamp=None, smoothness=7.0):
        from time import monotonic
        timestamp = monotonic() if timestamp is None else float(timestamp)
        angles = np.asarray(angles, dtype=float).reshape(3)
        if not np.isfinite(angles).all():
            raise ValueError("non-finite pose")
        if not (1.0 <= smoothness <= 10.0):
            raise ValueError("smoothness must be 1 to 10")
        self.history.append(angles)
        med = np.median(np.asarray(self.history), axis=0)
        if self.filtered is None:
            self.filtered = med.copy()
            self.prev_median = med.copy()
            self.last_time = timestamp
            return self.filtered.copy()
        dt = max(0.01, min(0.15, timestamp - self.last_time))
        # More smoothness = lower stationary cutoff; beta allows fast head turns.
        strength = (float(smoothness) - 1.0) / 9.0
        base_cutoff = (1 - strength) * 2.0 + strength * self.min_cutoff
        beta = self.beta * (1.0 - 0.45 * strength)
        speed = (med - self.prev_median) / dt
        d_alpha = self.alpha(self.d_cutoff, dt)
        self.filtered_speed += d_alpha * (speed - self.filtered_speed)
        cutoff = base_cutoff + beta * np.abs(self.filtered_speed)
        filt_alpha = (2 * math.pi * cutoff * dt) / (1 + 2 * math.pi * cutoff * dt)
        self.filtered += filt_alpha * (med - self.filtered)
        self.prev_median = med.copy()
        self.last_time = timestamp
        return self.filtered.copy()
