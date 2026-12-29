"""Flight Nexus QA: Accela-style six-axis velocity filter.

Based on OpenTrack filter-accela (upstream commit 4e9ee77).
Copyright (c) 2012-2016 Stanislaw Halik

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THIS IS AN INDEPENDENT PYTHON ADAPTATION, NOT A BYTE-IDENTICAL PORT:
The velocity curve is linearly interpolated rather than using OpenTrack's
native sampled Catmull-Rom spline. No model files, OpenTrack binaries,
webcam capture, driver, or game output are included.
"""
from __future__ import annotations
from bisect import bisect_right
from math import copysign, hypot, isfinite
from typing import Sequence

ROT_GAINS = ((0.0,0.0), (.5,.4), (1.0,1.5), (1.5,8.0),
             (2.5,35.0), (5.0,100.0), (8.0,200.0), (9.0,300.0))
POS_GAINS = ((0.0,0.0), (.33,.375), (.66,.75), (1.33,2.25),
             (1.66,4.5), (2.0,7.5), (3.0,24.0), (5.0,60.0),
             (7.0,110.0), (8.0,150.0), (9.0,200.0))


def gain(x: float, points: tuple[tuple[float,float],...]) -> float:
    if x <= 0: return 0.0
    if x >= points[-1][0]: return points[-1][1]
    i = bisect_right([p[0] for p in points], x)
    left,right = points[i-1],points[i]
    fraction = (x-left[0])/(right[0]-left[0])
    return left[1] + fraction*(right[1]-left[1])


class AccelaQA:
    """Six-dimensional pose: x/y/z in cm, yaw/pitch/roll in degrees."""
    def __init__(self, rotation_smoothing=1.5, translation_smoothing=1.0,
                 rotation_deadzone=0.03, translation_deadzone=0.1):
        self.rotation_smoothing=float(rotation_smoothing)
        self.translation_smoothing=float(translation_smoothing)
        self.rotation_deadzone=float(rotation_deadzone)
        self.translation_deadzone=float(translation_deadzone)
        if min(self.rotation_smoothing,self.translation_smoothing) <= 0:
            raise ValueError("Smoothing must be positive")
        if min(self.rotation_deadzone,self.translation_deadzone) < 0:
            raise ValueError("Deadzones cannot be negative")
        self.reset()

    def reset(self):
        self.previous=None
        self.at=None

    @staticmethod
    def group(input_pose, previous, indices, smoothing, deadzone, points, dt):
        differences=[]
        for axis in indices:
            delta=input_pose[axis]-previous[axis]
            if axis >= 3 and abs(delta)>180:
                delta-=copysign(360.,delta)
            diff=copysign(max(0.,abs(delta)-deadzone),delta)/smoothing
            differences.append(diff)
        magnitude=hypot(*differences)
        amount=gain(magnitude,points)*dt
        # Original Accela normalizes a 3D vector by its L1 contribution,
        # using Euclidean magnitude as the common gain input.
        divisor=sum(abs(v) for v in differences)
        if divisor < 1e-10: return [previous[i] for i in indices]
        result=[]
        for axis,delta in zip(indices,differences):
            advance=(delta/divisor)*amount
            # Do not overshoot the new raw measurement.
            bound=input_pose[axis]-previous[axis]
            if axis >= 3 and abs(bound)>180: bound-=copysign(360.,bound)
            advance=copysign(min(abs(advance),abs(bound)),advance)
            val=previous[axis]+advance
            if axis >= 3 and abs(val)>180: val-=copysign(360.,val)
            result.append(val)
        return result

    def update(self, six_axis_pose: Sequence[float], timestamp: float) -> tuple[float,...]:
        if len(six_axis_pose)!=6:raise ValueError("Expected x y z yaw pitch roll")
        raw=tuple(float(v) for v in six_axis_pose)
        t=float(timestamp)
        if not all(isfinite(v) for v in (*raw,t)):
            raise ValueError("Nonfinite tracking data")
        if self.at is None or t<=self.at or t-self.at>.75:
            self.previous=raw
            self.at=t
            return raw
        dt=max(.001,min(.12,t-self.at))
        last=self.previous
        result=list(last)
        result[:3]=self.group(raw,last,range(3),self.translation_smoothing,
                              self.translation_deadzone,POS_GAINS,dt)
        result[3:]=self.group(raw,last,range(3,6),self.rotation_smoothing,
                              self.rotation_deadzone,ROT_GAINS,dt)
        self.previous=tuple(result)
        self.at=t
        return self.previous
