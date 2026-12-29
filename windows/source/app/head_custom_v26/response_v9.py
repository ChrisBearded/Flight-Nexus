"""Experimental Flight Nexus v9: axis-specific game mapping and dropout control.

No webcam, game hooks, or external APIs.  Intended for in-memory controls only.
"""
import math
import time
from motion_profile import AxisMapper, interpolate_curve

class AxisMapperV9(AxisMapper):
    def __init__(self, *, alpha=(0.24,0.50,0.23), deadzone_overrides=None):
        super().__init__(alpha=0.25,deadzone_overrides=deadzone_overrides)
        self.axis_alpha=tuple(float(x) for x in alpha)
        if len(self.axis_alpha)!=3 or any(not (0<x<=1) for x in self.axis_alpha):
            raise ValueError("three alpha values in (0,1] required")

    def update(self, yaw, pitch, roll):
        raw=(float(yaw),float(pitch),float(roll))
        if not all(math.isfinite(x) for x in raw):
            raise ValueError("Invalid head pose")
        reference=float(self.config["accela_reference"]["rotation_deadzone"])
        curves=self.config["rotation_curves"]
        mapped=[]
        for axis,angle in zip(("yaw","pitch","roll"),raw):
            dz=float(self.deadzones.get(axis,reference))
            remaining=math.copysign(max(0.0,abs(angle)-dz),angle)
            mapped.append(interpolate_curve(remaining,curves.get(axis,[]),
                          float(self.config["limits"]["yaw_max_degrees"])))
        if self.last is None:
            self.last=[0.0,0.0,0.0]
        self.last=[prev+alpha*(target-prev) for prev,target,alpha
                    in zip(self.last,mapped,self.axis_alpha)]
        return tuple(self.last)

class OutputHold:
    """Hold brief invalid-pose gaps, then smoothly ease to center.

    Invalid poses are *not* treated as legitimate head movement. A short gap
    holds the last stable position; after it, ease toward neutral for safety.
    After reacquisition, optionally limit sharp jumps with bounded angular
    speed without suppressing normal nodding.
    """
    def __init__(self,hold_s=0.75,return_rate=20.0,max_rate=(220.0,200.0,130.0)):
        self.hold_s=hold_s
        self.return_rate=float(return_rate)
        self.max_rate=tuple(max_rate)
        self.last=None
        self.last_valid=None
        self.last_update=None

    def reset(self):
        self.last=self.last_valid=self.last_update=None

    def update(self, pose=None, timestamp=None):
        now=time.monotonic() if timestamp is None else float(timestamp)
        dt=.05 if self.last_update is None else max(.01,min(.15,now-self.last_update))
        self.last_update=now
        if pose is not None:
            target=tuple(float(x) for x in pose)
            if len(target)!=3 or not all(math.isfinite(x) for x in target):
                raise ValueError("invalid pose")
            self.last_valid=now
        elif self.last is None:
            return (0.,0.,0.)
        elif self.last_valid is not None and now-self.last_valid<self.hold_s:
            return self.last
        else:
            # Ease out if face is truly gone, avoid a sudden neutral snap.
            max_step=self.return_rate*dt
            target=tuple(max(-max_step,min(max_step,-x))+x for x in self.last)
        if self.last is None:
            self.last=target
            return self.last
        # A strict velocity bound only prevents extreme frame-to-frame flips.
        max_rates=self.max_rate if pose is not None else (self.return_rate,)*3
        self.last=tuple(prev+max(-rate*dt,min(rate*dt,desired-prev))
                        for prev,desired,rate in zip(self.last,target,max_rates))
        return self.last
