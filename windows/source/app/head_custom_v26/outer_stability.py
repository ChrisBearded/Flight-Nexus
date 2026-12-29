"""Optional vector anti-jitter and conservative landmark reacquisition."""
import math
import numpy as np

class OuterStability:
    def __init__(self):self.reset()
    def reset(self):
        self.last=None;self.last_time=None;self.missing=False;self.pending=None;self.attempts=0;self.recover_until=0.;self.held=0
    def note_missing(self):
        self.missing=True;self.pending=None;self.attempts=0
    def update(self, angles, now, strength=0.):
        target=np.asarray(angles,dtype=float).reshape(2)
        if not np.isfinite(target).all():raise ValueError('Invalid pose')
        s=max(0.,min(10.,float(strength)))/10.
        now=float(now)
        if self.last is None or s==0:
            self.last=target.copy();self.last_time=now;self.missing=False;self.pending=None;self.attempts=0;self.recover_until=0.
            return target.copy()
        dt=max(.005,min(.1,now-self.last_time));self.last_time=now
        diff=target-self.last;distance=float(np.linalg.norm(diff))
        # Keep brief landmark-loss spikes out of the existing per-axis filters.
        if self.missing:
            if distance>2.0:
                corroborated=self.pending is not None and np.linalg.norm(target-self.pending)<=2.5
                if not corroborated and self.attempts<3:
                    self.pending=target.copy();self.attempts+=1;self.held+=1
                    return self.last.copy()
                self.recover_until=now+.25
            self.missing=False;self.pending=None;self.attempts=0
        if now<self.recover_until and distance>0:
            step=(130.-65.*s)*dt
            if distance>step:target=self.last+diff*(step/distance)
        else:
            # A vector threshold keeps yaw and pitch coordinated at oblique angles.
            # Fade in away from center; large intentional movements pass unfiltered.
            angle=max(float(np.linalg.norm(target)),float(np.linalg.norm(self.last)))
            outer=max(0.,min(1.,(angle-7.)/8.))
            threshold=(.25+1.25*s)*outer
            if outer>0 and distance<=threshold:
                self.held+=1;return self.last.copy()
            if outer>0 and distance<3.5:
                gain=1.-.55*s*outer*(1.-distance/3.5)
                target=self.last+diff*gain
        self.last=target.copy()
        return self.last.copy()
