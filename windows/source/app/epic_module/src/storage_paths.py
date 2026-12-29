"""Stable data storage for updater-enabled Epic Arrival versions.

Code versions install separately, while user settings and audio stay at
%LOCALAPPDATA%/SerenityEpicArrival/data. Never mutate legacy installations.
"""
from __future__ import annotations
import os
from pathlib import Path
import json
import sys

APP_INSTALL_DIR = Path(sys.executable if getattr(sys, "frozen", False)
                       else __file__).resolve().parent


def user_data_dir() -> Path:
    override = os.environ.get("SERENITY_EPIC_ARRIVAL_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        base = str(Path.home() / "AppData" / "Local")
    return Path(base) / "SerenityEpicArrival" / "data"


def bundled_asset(filename: str) -> Path:
    if filename != "quantum_drives.json":
        raise ValueError("Only immutable, reviewed built-in assets may be loaded")
    roots = (Path(getattr(sys, "_MEIPASS", APP_INSTALL_DIR)), APP_INSTALL_DIR)
    for root in roots:
        item = root / filename
        if item.is_file():
            return item
    raise FileNotFoundError(f"Bundled application asset missing: {filename}")


def prepare_user_data_dir() -> Path:
    """Create per-user data and retain a separately overridable drive database.

    This DOES NOT automatically import legacy settings: first upgrade uses an
    explicit, no-overwrite migration before switching the active installation.
    """
    home = user_data_dir()
    home.mkdir(parents=True, exist_ok=True)
    drive = home / "quantum_drives.json"
    if not drive.exists():
        # A fresh install ships no third-party drive records.
        try:
            with drive.open("x", encoding="utf-8") as writer:
                json.dump({"source":"User-provided drive specifications","drives":[]},writer,indent=2)
        except FileExistsError:
            pass
    return home
