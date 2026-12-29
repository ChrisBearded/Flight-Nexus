"""Experimental guard against false near-arrival OCR distance jumps.

Pure deterministic logic, independent of Star Citizen, audio and file IO.
Does not change the ETA calibration or user's per-song timing.
"""
from __future__ import annotations
import math


def suspicious_near_arrival_leap(
    previous_km: float,
    current_km: float,
    elapsed_seconds: float,
    prior_smoothed_speed_km_s: float | None,
    confirmed_motion_samples: int,
) -> bool:
    """Reject apparent distance collapse inconsistent with prior quantum speed.

    Near the end of a quantum jump the ship is generally decelerating, not
    instantaneously accelerating to multiple times its just-observed speed.
    One OCR pass can drop the leading digit (e.g. 836.1Mm -> 036.1Mm).
    This guard holds the last trusted distance for a rescan, rather than
    committing the suspect number or cueing music from it.

    It intentionally does NOT impose a fixed distance cutoff or constant
    max-speed for all ships; it only catches large near-end collapses after
    a confirmed history of valid movement.
    """
    values = (previous_km, current_km, elapsed_seconds)
    if not all(isinstance(v, (float, int)) and math.isfinite(v) for v in values):
        return False
    if (prior_smoothed_speed_km_s is None
            or not isinstance(prior_smoothed_speed_km_s, (float, int))
            or not math.isfinite(prior_smoothed_speed_km_s)):
        return False
    if confirmed_motion_samples < 3 or prior_smoothed_speed_km_s < 15_000:
        return False
    if previous_km <= 175_000 or current_km < 0 or elapsed_seconds <= 0:
        return False
    # Require a sudden transition from a credible distant marker to a
    # much nearer marker in a single read; ordinary gradual deceleration
    # and late-stage precise km reads are not affected.
    if current_km > min(150_000, previous_km * 0.35):
        return False
    drop_km = previous_km - current_km
    if drop_km < 150_000:
        return False
    new_speed = drop_km / elapsed_seconds
    return new_speed > max(160_000, prior_smoothed_speed_km_s * 1.8)
