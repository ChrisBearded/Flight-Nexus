"""Ship-specific warhorn sound preferences with legacy global defaults.

Warhorn sounds/volume/loop are per profile. One global hotkey, enabled flag
and proximity routing remain shared across all ships. This module never edits
user data by itself; the desktop UI explicitly persists changes.
"""
from __future__ import annotations

from pathlib import Path
from warhorn import normalize_settings, SFX_EXTENSIONS


def normalize_ship_warhorns(raw: object) -> dict[str, dict]:
    """Return safe, normalized per-ship overrides, ignoring unknown keys."""
    if not isinstance(raw, dict):
        return {}
    ships = raw.get("ships", {})
    if not isinstance(ships, dict):
        return {}
    result = {}
    for identifier, cfg in ships.items():
        if not isinstance(identifier, str) or not identifier or len(identifier) > 128:
            continue
        if not isinstance(cfg, dict):
            continue
        normalized = normalize_settings(cfg)
        # An empty sound is allowed (intentionally silent for a particular ship).
        result[identifier] = {
            "file": normalized["file"],
            "volume": normalized["volume"],
            "loop": normalized["loop"],
        }
    return result


def effective_warhorn(defaults: object, overrides: dict, profile_id: str) -> dict:
    """Resolve current ship without ever changing the shared shortcut."""
    result = normalize_settings(defaults)
    override = overrides.get(profile_id) if isinstance(overrides, dict) else None
    if isinstance(override, dict):
        normalized = normalize_settings(override)
        for key in ("file", "volume", "loop"):
            result[key] = normalized[key]
    return result


def serialize_ship_warhorns(overrides: dict) -> dict:
    return {"version": 1, "ships": normalize_ship_warhorns({"ships": overrides})}


def ship_sound_settings(file: str, volume: float, loop: bool) -> dict:
    """Validate a chosen library file name, clamp volume, and store sound only."""
    if file:
        if not isinstance(file, str) or Path(file).name != file or Path(file).suffix.lower() not in SFX_EXTENSIONS:
            raise ValueError("Invalid warhorn sound file name")
    else:
        file = ""
    clean = normalize_settings({"file": file, "volume": volume, "loop": loop})
    return {k: clean[k] for k in ("file", "volume", "loop")}
