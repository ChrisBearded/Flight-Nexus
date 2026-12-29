"""Independent adaptive pitch filter for Flight Nexus. No camera or game access."""
import math
from collections import deque
from statistics import median

class PitchStability:
    def __init__(self):self.reset()
    def reset(self):
        self.value=None;self.last_time=None;self.history=deque(maxlen=13)
        self.held=0;self.direction=0;self.direction_since=None
    def update(self,yaw,pitch,now,strength=0.):
        yaw,pitch,now=map(float,(yaw,pitch,now))
        if not all(map(math.isfinite,(yaw,pitch,now))):raise ValueError('Nonfinite pose')
        s=max(0.,min(10.,float(strength)))/10.
        if self.value is None or s==0:
            self.value=pitch;self.last_time=now;self.history.clear()
            self.history.append((now,pitch));self.direction=0;self.direction_since=None
            return pitch
        dt=max(.005,min(.1,now-self.last_time));self.last_time=now
        # Corner weight fades in smoothly. Central pitch remains responsive.
        side=max(0.,min(1.,(abs(yaw)-5.)/9.))
        # Apply the same robust hold to vertical tilt, even at zero yaw.
        # Fade in beyond the neutral region; preserve both pitch directions.
        vertical=max(0.,min(1.,(max(abs(pitch),abs(self.value))-4.)/7.))
        weight=max(side,vertical)
        if weight==0:
            self.value=pitch;self.history.clear();self.history.append((now,pitch))
            self.direction=0;self.direction_since=None
            return pitch
        self.history.append((now,pitch))
        window=.12+.20*s*weight
        while len(self.history)>1 and now-self.history[0][0]>window:self.history.popleft()
        robust=median(v for _,v in self.history)
        target=pitch+(robust-pitch)*weight*min(1.,.35+.8*s)
        error=target-self.value
        # Stabilize small oblique fluctuations before sensitivity multiplies them.
        band=(.30+2.2*s)*weight
        if abs(error)<=band:
            self.held+=1;self.direction=0;self.direction_since=None
            return self.value
        direction=1 if error>0 else -1
        if direction!=self.direction:
            self.direction=direction;self.direction_since=now
        duration=now-self.direction_since
        # Require short sustained evidence before responding to ambiguous
        # small movement; larger deliberate movements bypass this hold.
        confirmation=.05+.14*s*weight
        if abs(error)<(3.5+2.0*s)*weight and duration<confirmation:
            self.held+=1;return self.value
        remaining=math.copysign(max(0.,abs(error)-band*.55),error)
        tau=.055+.18*s*weight/(1.+(abs(error)/4.)**2)
        step=-math.expm1(-dt/tau)*remaining
        limit=(85.+35.*(1.-s))*dt
        self.value+=max(-limit,min(limit,step))
        return self.value
