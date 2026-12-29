"""Axis-specific 1-Euro filter for v9. Pitch receives less lag than yaw.
3-frame temporal median filters brief YuNet landmark errors.
"""
from stable_angles import StableAxes
import numpy as np

class StableAxesV9(StableAxes):
    def update(self, angles, timestamp=None, smoothness=8.0):
        from time import monotonic
        timestamp=monotonic() if timestamp is None else float(timestamp)
        angles=np.asarray(angles,dtype=float).reshape(3)
        if not np.isfinite(angles).all():
            raise ValueError("nonfinite pose")
        if not 1<=smoothness<=10:
            raise ValueError("smoothness 1..10")
        self.history.append(angles)
        med=np.median(np.stack(tuple(self.history)),axis=0)
        if self.filtered is None:
            self.filtered=med.copy()
            self.prev_median=med.copy()
            self.last_time=timestamp
            return self.filtered.copy()
        dt=max(.01,min(.15,timestamp-self.last_time))
        axis_strength=np.array([smoothness,max(1.,smoothness-3.5),
                                min(10.,smoothness+1)],dtype=float)
        strength=(axis_strength-1)/9
        base_cutoff=(1-strength)*2.0+strength*self.min_cutoff
        beta=self.beta*(1-.45*strength)
        speed=(med-self.prev_median)/dt
        self.filtered_speed+=self.alpha(self.d_cutoff,dt)*(speed-self.filtered_speed)
        cutoff=base_cutoff+beta*np.abs(self.filtered_speed)
        alpha=(2*np.pi*cutoff*dt)/(1+2*np.pi*cutoff*dt)
        self.filtered+=alpha*(med-self.filtered)
        self.prev_median=med.copy()
        self.last_time=timestamp
        return self.filtered.copy()
