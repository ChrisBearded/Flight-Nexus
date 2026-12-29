"""Adjustable S-curve and gentle time easing for experimental yaw only.

Smootherstep curve blends with v17's original yaw response. Curve strength
zero is a bit-for-bit passthrough in pure Python. Full curve preserves the
original endpoint and physical center. No camera or game access.
"""
import math
import time


def smootherstep(x):
    x=max(0.0,min(1.0,float(x)))
    return x*x*x*(x*(x*6.0-15.0)+10.0)


def curved_yaw(angle_degrees, strength=0.4, max_degrees=105.0):
    angle=float(angle_degrees)
    strength=float(strength)
    max_degrees=float(max_degrees)
    if (not all(math.isfinite(v) for v in (angle,strength,max_degrees))
            or not 0.0<=strength<=1.0 or max_degrees<=0.0):
        raise ValueError("Invalid yaw curve parameters")
    if strength==0.0 or angle==0.0:
        return angle
    normalized=min(1.0,abs(angle)/max_degrees)
    blended=(1.0-strength)*normalized+strength*smootherstep(normalized)
    return math.copysign(blended*max_degrees,angle)


class YawCurveV18:
    """Position-based curve; brief frame-time easing avoids sharp yaw steps."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.value=0.0
        self.last_time=None

    def update(self, yaw, now=None, strength=0.4, max_degrees=105.0,
               center_locked=False):
        now=time.monotonic() if now is None else float(now)
        if not math.isfinite(now):
            raise ValueError("Invalid timestamp")
        if center_locked:
            self.reset()
            return 0.0
        target=curved_yaw(yaw,strength,max_degrees)
        if float(strength)==0.0:
            self.value=target
            self.last_time=now
            return target
        dt=(1.0/30.0 if self.last_time is None
            else max(.005,min(.15,now-self.last_time)))
        self.last_time=now
        # Strength changes both curvature and slight time-based easing.
        tau=.035+.070*float(strength)
        alpha=-math.expm1(-dt/tau)
        self.value+=alpha*(target-self.value)
        return self.value
