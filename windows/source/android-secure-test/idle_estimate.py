"""Opt-in idle estimate. No input details, writes, injection, or game connections."""
from typing import NamedTuple
from time import monotonic

class Stick(NamedTuple):
    axes: tuple
    buttons: int
    pov: int

class Estimate:
    def __init__(self, limit=900, warning=180, axis_delta=3200):
        self.limit, self.warning, self.axis_delta=limit,warning,axis_delta
        self.latest=None
        self.epoch=0
        self.baselines={}
        self.last_focus=False
        self.last_live=None
        self.axis_pending={}

    def tick(self, now, *, session, focused, activity=False, sticks=()):
        if not session:
            # A transient missing game snapshot is not user activity.
            if self.last_live is None or now-self.last_live>=30:
                self.latest=None
                self.last_live=None
            self.baselines.clear()
            self.axis_pending.clear()
            self.last_focus=False
            return
        self.last_live=now
        if not focused:
            self.last_focus=False
            self.baselines.clear()
            self.axis_pending.clear()
            return
        current=dict(sticks)
        if self.last_focus:
            for key,new in current.items():
                before=self.baselines.get(key)
                if before is None or new.pov!=before.pov or new.buttons & ~before.buttons:
                    self.baselines[key]=new
                    self.axis_pending.pop(key,None)
                    activity |= before is not None
                elif any(abs(a-b)>=self.axis_delta for a,b in zip(new.axes,before.axes)):
                    count=self.axis_pending.get(key,0)+1
                    if count>=3:
                        self.baselines[key]=new
                        self.axis_pending.pop(key,None)
                        activity=True
                    else:
                        self.axis_pending[key]=count
                else:
                    self.axis_pending.pop(key,None)
                    if before.buttons!=new.buttons:
                        self.baselines[key]=Stick(before.axes,new.buttons,before.pov)
            for key in self.baselines.keys()-current.keys():
                del self.baselines[key]
                self.axis_pending.pop(key,None)
        else:
            self.baselines=current
        self.last_focus=True
        if activity:
            self.latest=now
            self.epoch+=1

    def payload(self, now=None):
        latest=self.latest
        if latest is None:
            return None
        idle=int(max(0,min(86400,(monotonic() if now is None else now)-latest)))
        return {'epoch':self.epoch%(2**31),'idle':idle,'limit':self.limit,'warning':self.warning}
