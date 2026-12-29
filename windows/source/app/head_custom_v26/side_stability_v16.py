"""Independent high-angle yaw/pose stabilization, no camera or game access.

A one-frame 10+ degree pose spike is quarantined. Consistent intentional
movement passes through with a time-normalized slew rate. The yaw stabilizer
adds a small outer-angle hold threshold (not a center deadzone).
"""
import math
import time
import numpy as np

class PoseJumpGuard:
    def __init__(self, threshold=(9., 8.), corroboration=(5., 5.),
                 max_rate=(150., 115.)):
        self.threshold=np.asarray(threshold,dtype=float)
        self.corroboration=np.asarray(corroboration,dtype=float)
        self.max_rate=np.asarray(max_rate,dtype=float)
        self.reset()

    def reset(self):
        self.last=None
        self.last_time=None
        self.pending=None
        self.spikes_held=0

    def update(self, yaw_pitch, timestamp=None):
        now=time.monotonic() if timestamp is None else float(timestamp)
        angles=np.asarray(yaw_pitch,dtype=float).reshape(2)
        if not np.isfinite(angles).all() or not math.isfinite(now):
            raise ValueError("Invalid orientation")
        if self.last is None:
            self.last=angles.copy()
            self.last_time=now
            return self.last.copy()
        dt=max(0.005,min(.15,now-self.last_time))
        self.last_time=now
        deviation=np.abs(angles-self.last)
        # Large jumps get one-frame confirmation. A movement that persists
        # is followed with a physical angular speed limit, never teleported.
        sudden=np.any(deviation>self.threshold)
        if sudden and self.pending is None:
            self.pending=angles.copy()
            self.spikes_held+=1
            return self.last.copy()
        if self.pending is not None:
            confirm=np.all(np.abs(angles-self.pending)<=self.corroboration)
            self.pending=None
            if not confirm and sudden:
                self.spikes_held+=1
                return self.last.copy()
        change=np.clip(angles-self.last,-self.max_rate*dt,self.max_rate*dt)
        self.last=self.last+change
        return self.last.copy()

class SideYawDamper:
    def __init__(self, start_at=11.0, hysteresis=1.15,
                 moving_tau=.12, max_rate=145.):
        self.start_at=float(start_at)
        self.hysteresis=float(hysteresis)
        self.moving_tau=float(moving_tau)
        self.max_rate=float(max_rate)
        self.reset()

    def reset(self):
        self.value=None
        self.last_time=None

    def update(self, yaw, timestamp=None):
        now=time.monotonic() if timestamp is None else float(timestamp)
        yaw=float(yaw)
        if not math.isfinite(yaw) or not math.isfinite(now):
            raise ValueError("Invalid yaw")
        if self.value is None:
            self.value=yaw
            self.last_time=now
            return yaw
        dt=max(.005,min(.15,now-self.last_time))
        self.last_time=now
        error=yaw-self.value
        # Small noise when looking far to a side is a hold, not a view bounce.
        # To leave that hold, the head must move beyond the hysteresis band.
        outer=abs(yaw)>=self.start_at or abs(self.value)>=self.start_at
        threshold=self.hysteresis if outer else .12
        if abs(error)<=threshold:
            return self.value
        # Subtract threshold only from a movement attempt, preserving zero
        # errors and avoiding a sudden snap at the hold boundary.
        remaining=math.copysign(abs(error)-threshold,error)
        alpha=-math.expm1(-dt/self.moving_tau)
        delta=remaining*alpha
        delta=max(-self.max_rate*dt,min(self.max_rate*dt,delta))
        self.value+=delta
        return self.value
