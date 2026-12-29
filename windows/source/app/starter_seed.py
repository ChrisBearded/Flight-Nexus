"""Safe first-run preset installer for Flight Nexus.

The packager embeds sanitized JSON in app/factory_defaults. A fresh install
copies these to the tester's separate personal data folder. An upgrade never
overwrites personal settings, including manually adjusted song timings.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ALLOWED = {
    "epic": {
        "experimental_settings.json", "interface_sound_settings.json",
        "music_volume.json", "ship_profiles.json", "timing_offset.json",
        "travel_display_settings.json", "ui_settings.json",
        "warhorn_broadcast_settings.json", "warhorn_settings.json"
    },
    "head-tracker": {"profile.json"},
    "voice": {"settings.json"},
}

def seed_factory_defaults(source: Path, data_root: Path) -> tuple[int, int]:
    """Install factory presets missing in data_root; fail closed on malformed JSON.

    Do not follow symlinks from package or into personal data, nor overwrite
    existing settings. Each entry uses exclusive create, with a small bounded
    read to prevent accidental huge or extra files.
    """
    source=Path(source)
    data_root=Path(data_root)
    if not source.is_dir() or source.is_symlink():
        raise RuntimeError("Missing or invalid Flight Nexus preset directory")
    package=[]
    for module,names in ALLOWED.items():
        folder=source/module
        if not folder.is_dir() or folder.is_symlink():
            raise RuntimeError("Missing factory module presets: "+module)
        entries={x.name for x in folder.iterdir()}
        if entries!=names:
            raise RuntimeError("Factory preset inventory mismatch: "+module)
        for name in sorted(names):
            path=folder/name
            if not path.is_file() or path.is_symlink() or path.stat().st_size>128*1024:
                raise RuntimeError("Invalid factory preset: "+module+"/"+name)
            raw=path.read_bytes()
            obj=json.loads(raw.decode("utf-8"))
            if not isinstance(obj,dict):
                raise RuntimeError("Invalid factory JSON: "+module+"/"+name)
            package.append((module,name,raw))
    created=0
    kept=0
    data_root.mkdir(parents=True,exist_ok=True)
    if data_root.is_symlink():
        raise RuntimeError("Personal data destination is a symlink")
    for module,name,raw in package:
        folder=data_root/module
        folder.mkdir(parents=True,exist_ok=True)
        if folder.is_symlink():
            raise RuntimeError("Personal data module is a symlink: "+module)
        destination=folder/name
        if destination.is_symlink():
            raise RuntimeError("Refusing symlinked personal settings: "+module+"/"+name)
        try:
            with destination.open("xb") as out:
                out.write(raw)
                out.flush()
                os.fsync(out.fileno())
            created+=1
        except FileExistsError:
            kept+=1
        except OSError:
            if destination.is_file() and destination.stat().st_size==0:
                destination.unlink(missing_ok=True)
            raise
    return created,kept
