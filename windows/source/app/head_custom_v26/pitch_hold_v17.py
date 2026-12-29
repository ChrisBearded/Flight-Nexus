"""Pitch-only output conditioner for isolated Flight Nexus v17.

Suppress tiny fluctuations while holding the head tilted. Time-normalized
tracking ensures deliberate nods still move smoothly. Zero is exact when
the user's center deadzone says pitch is locked.
"""
import math
import time

class PitchHoldV17:
    def __init__(self, hold_degrees=0.65, move_tau=0.09, max_speed_deg_s=110.0):
        self.hold_degrees=float(hold_degrees)
        self.move_tau=float(move_tau)
        self.max_speed_deg_s=float(max_speed_deg_s)
        if not (0.0 < self.hold_degrees < 4.0 and
                0.01 <= self.move_tau <= 0.5 and
                20.0 <= self.max_speed_deg_s <= 250.0):
            raise ValueError("Invalid pitch conditioner settings")
        self.reset()

    def reset(self):
        self.output=0.0
        self.last_timestamp=None
        self.held_frames=0

    def update(self, mapped_pitch, timestamp=None, centered=False):
        now=time.monotonic() if timestamp is None else float(timestamp)
        value=float(mapped_pitch)
        if not math.isfinite(now) or not math.isfinite(value):
            raise ValueError("Nonfinite pitch or timestamp")
        if centered:
            self.output=0.0
            self.last_timestamp=now
            return 0.0
        dt=1/30 if self.last_timestamp is None else max(0.005,min(0.15,now-self.last_timestamp))
        self.last_timestamp=now
        error=value-self.output
        # No cumulative creep from consecutive 0.3-0.6 degree fluctuations.
        if abs(error)<=self.hold_degrees:
            self.held_frames+=1
            return self.output
        # Subtract hold threshold from a genuine target change, so the
        # first unlocked frame cannot jump by the full threshold.
        remaining=math.copysign(abs(error)-self.hold_degrees,error)
        alpha=-math.expm1(-dt/self.move_tau)
        delta=max(-self.max_speed_deg_s*dt,min(self.max_speed_deg_s*dt,alpha*remaining))
        self.output+=delta
        return self.output
