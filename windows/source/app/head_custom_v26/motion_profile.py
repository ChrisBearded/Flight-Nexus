"""Independent, deterministic axis mapping for experimental Flight Nexus tracker.

User-specific reference loaded only from an opt-in, private file; no OpenTrack runtime,
model, DLL, or source is imported. Mapping is approximate; not identical to Accela.
"""
import json
import math
from pathlib import Path

REFERENCE_FILE = Path(__file__).with_name("private_SC_reference.json")

def load_profile(path=REFERENCE_FILE):
    with open(path, encoding="utf-8") as f:
        result = json.load(f)
    if result.get("schema") != 1:
        raise ValueError("Unknown profile version")
    return result

def interpolate_curve(x, points, max_output=180.0):
    """Signed piecewise-linear curve through origin with bounded extrapolation."""
    x = float(x)
    if not math.isfinite(x):
        raise ValueError("Invalid head angle")
    sign = -1.0 if x < 0 else 1.0
    a = abs(x)
    anchors = [(0.0, 0.0)]
    anchors.extend((float(px), float(py)) for px, py in points)
    if len(anchors) == 1:
        return sign * min(a, max_output)
    if any(bx <= ax or by < ay for (ax, ay), (bx, by) in zip(anchors, anchors[1:])):
        raise ValueError("Curve points must increase")
    left, right = anchors[-2], anchors[-1]
    for before, after in zip(anchors, anchors[1:]):
        if a <= after[0]:
            left, right = before, after
            break
    t = (a - left[0]) / (right[0] - left[0])
    return sign * min(max_output, max(0.0, left[1] + t * (right[1] - left[1])))

class AxisMapper:
    """Deadzone + piecewise mapping + time-invariant low-pass filter.

    The Accela reference values are carried for review but are not falsely treated
    as exact coefficients of a different filter implementation.
    """
    def __init__(self, config=None, alpha=0.27, deadzone_overrides=None):
        self.config = config or load_profile()
        if not 0.0 < alpha <= 1.0:
            raise ValueError("Alpha must be in (0, 1]")
        self.alpha = alpha
        self.deadzones = dict(deadzone_overrides or {})
        if any(not math.isfinite(float(v)) or not 0 <= float(v) <= 15 for v in self.deadzones.values()):
            raise ValueError('Deadzone must be between 0 and 15 degrees')
        self.last = None

    def recenter(self):
        self.last = None

    def update(self, yaw, pitch, roll):
        raw = [float(yaw), float(pitch), float(roll)]
        if not all(math.isfinite(x) for x in raw):
            raise ValueError("Invalid head pose")
        base_deadzone = float(self.config["accela_reference"]["rotation_deadzone"])
        curves = self.config["rotation_curves"]
        mapped = []
        for axis, angle in zip(("yaw", "pitch", "roll"), raw):
            dz = float(self.deadzones.get(axis, base_deadzone))
            # Continuous deadzone: offset the input rather than creating a jump
            # when the head crosses the threshold. Pitch gets extra suppression.
            residual = math.copysign(max(0.0, abs(angle) - dz), angle)
            mapped.append(interpolate_curve(residual, curves.get(axis, []),
                           float(self.config["limits"]["yaw_max_degrees"])))
        if self.last is None:
            self.last = [0.0, 0.0, 0.0]
        self.last = [(1 - self.alpha) * a + self.alpha * b
                     for a, b in zip(self.last, mapped)]
        return tuple(self.last)
