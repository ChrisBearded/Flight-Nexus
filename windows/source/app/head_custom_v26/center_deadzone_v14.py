"""Independent center deadzone gate for the experimental local head tracker.

Suppress drift exactly at neutral, with a small hysteresis margin to avoid
rapid lock / unlock changes. Returns no values beyond the two rotation axes.
"""
import math

class CenterDeadzone:
    def __init__(self, width_degrees=4.0, hysteresis_degrees=0.8):
        self.hysteresis = float(hysteresis_degrees)
        self.width = float(width_degrees)
        self.reset()
        self.set_width(self.width)
        if not 0.0 < self.hysteresis < 5.0:
            raise ValueError("Hysteresis must be positive and under 5 degrees")

    def reset(self):
        self.locked = [True, True]

    def set_width(self, width_degrees):
        width = float(width_degrees)
        if not math.isfinite(width) or not 0.5 <= width <= 12.0:
            raise ValueError("Center deadzone must be between 0.5 and 12 degrees")
        self.width = width

    def update(self, yaw, pitch, width_degrees=None):
        if width_degrees is not None:
            self.set_width(width_degrees)
        angles = (float(yaw), float(pitch))
        if not all(math.isfinite(value) for value in angles):
            raise ValueError("Nonfinite center input")
        out = []
        exit_at = self.width + self.hysteresis
        for index, angle in enumerate(angles):
            amplitude = abs(angle)
            if self.locked[index]:
                if amplitude >= exit_at:
                    self.locked[index] = False
            elif amplitude <= self.width:
                self.locked[index] = True
            # Subtract full exit threshold to avoid a jump when unlocking.
            residual = max(0.0, amplitude - exit_at)
            out.append(math.copysign(residual, angle) if not self.locked[index] else 0.0)
        return tuple(out), tuple(self.locked)
