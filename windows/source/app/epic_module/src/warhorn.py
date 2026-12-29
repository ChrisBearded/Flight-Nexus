"""Optional, independent local SFX channel for Serenity Desktop.

No game input is sent. The hotkey is read-only global Windows key polling.
The separate pygame Sound channel does not replace pygame.mixer.music,
which is reserved for Epic Arrival's existing soundtrack engine.
"""
from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path
from typing import Callable

SFX_FOLDER_NAME = 'warhorn_sfx'
SFX_EXTENSIONS = {'.mp3', '.wav', '.ogg'}
DEFAULTS = {'file': '', 'hotkey': 'Ctrl+F8', 'volume': 0.7,
            'loop': False, 'enabled': True}

MODIFIER_ALIASES = {
    'CTRL': 'CTRL', 'CONTROL': 'CTRL', 'SHIFT': 'SHIFT',
    'ALT': 'ALT', 'OPTION': 'ALT'
}
MODIFIER_VKS = {'CTRL': 0x11, 'SHIFT': 0x10, 'ALT': 0x12}


def parse_hotkey(value: str) -> tuple[str, tuple[int, ...], int]:
    """Return display label, virtual modifier keys, and main key.

    Reject known Epic Arrival shortcuts. Plain typing keys are allowed
    intentionally for users who prefer a one-press warhorn.
    A key cannot be grabbed or suppressed by this observer.
    """
    if not isinstance(value, str):
        raise ValueError('Choose a shortcut such as Ctrl+F8 or Num7.')
    parts = [part.strip().upper().replace(' ', '') for part in value.split('+')]
    if not parts or any(not x for x in parts):
        raise ValueError('Use a shortcut such as Ctrl+F8, Shift+F7 or Num7.')
    mods: set[str] = set()
    keys: list[str] = []
    for part in parts:
        part = MODIFIER_ALIASES.get(part, part)
        if part in MODIFIER_VKS:
            if part in mods:
                raise ValueError('Do not repeat a shortcut modifier.')
            mods.add(part)
        else:
            keys.append(part)
    if len(keys) != 1:
        raise ValueError('Choose exactly one key, optionally with Ctrl, Alt, or Shift.')
    key = keys[0]
    if key in ('F9', 'F10'):
        raise ValueError('F9 and F10 are reserved for Serenity music controls.')
    if key.startswith('F') and key[1:].isdigit() and 1 <= int(key[1:]) <= 12:
        vk = 0x70 + int(key[1:]) - 1
        label = key
    elif key.startswith('NUMPAD') and key[6:].isdigit() and len(key[6:]) == 1:
        vk = 0x60 + int(key[6:]); label = 'Num' + key[6:]
    elif key.startswith('NUM') and key[3:].isdigit() and len(key[3:]) == 1:
        vk = 0x60 + int(key[3:]); label = 'Num' + key[3:]
    elif len(key) == 1 and key.isascii() and key.isalnum():
        vk = ord(key); label = key
    else:
        raise ValueError('Use a letter, number, F1–F8/F11/F12, or Num0–Num9.')
    if key == 'F4' and mods == {'ALT'}:
        raise ValueError('Alt+F4 is reserved by Windows.')
    ordered = [mod for mod in ('CTRL', 'SHIFT', 'ALT') if mod in mods]
    display = '+'.join([m.title() for m in ordered] + [label])
    return display, tuple(MODIFIER_VKS[m] for m in ordered), vk


def normalize_settings(value: object) -> dict:
    raw = value if isinstance(value, dict) else {}
    settings = dict(DEFAULTS)
    filename = raw.get('file', '')
    if isinstance(filename, str) and filename == Path(filename).name and Path(filename).suffix.lower() in SFX_EXTENSIONS:
        settings['file'] = filename
    try:
        settings['volume'] = max(0.0, min(1.0, float(raw.get('volume', 0.7))))
    except (ValueError, TypeError, OverflowError):
        pass
    settings['loop'] = raw.get('loop') is True
    settings['enabled'] = raw.get('enabled') is not False
    try:
        settings['hotkey'] = parse_hotkey(raw.get('hotkey', 'Ctrl+F8'))[0]
    except ValueError:
        pass
    return settings


class GlobalHotkey:
    """Poll Windows key state, use rising edges only, never simulate input."""

    def __init__(self, on_press: Callable[[], None]):
        self.on_press = on_press
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._shortcut = parse_hotkey(DEFAULTS['hotkey'])
        self._enabled = False
        self._thread: threading.Thread | None = None

    def update(self, shortcut: str, enabled: bool):
        parsed = parse_hotkey(shortcut)
        with self._lock:
            self._shortcut = parsed
            self._enabled = bool(enabled)

    def start(self) -> bool:
        if sys.platform != 'win32':
            return False
        if self._thread is not None and self._thread.is_alive():
            return True
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name='serenity-warhorn-hotkey')
        self._thread.start()
        return True

    def _run(self):
        # ctypes is built into Python. Avoid privileged keyboard hooks.
        import ctypes
        get_state = ctypes.windll.user32.GetAsyncKeyState
        get_state.argtypes = [ctypes.c_int]
        get_state.restype = ctypes.c_short
        previous_pressed = False
        previous_shortcut = None
        last_trigger = 0.0
        while not self._stop.wait(0.035):
            with self._lock:
                shortcut, enabled = self._shortcut, self._enabled
            if not enabled:
                previous_pressed = False
                previous_shortcut = None
                continue
            if shortcut != previous_shortcut:
                previous_pressed = False
                previous_shortcut = shortcut
            _, mods, vk = shortcut
            down = bool(get_state(vk) & 0x8000)
            modifiers_match = all(bool(get_state(m) & 0x8000) for m in mods)
            # Unrequested held modifiers must not accidentally activate the binding.
            modifiers_match = modifiers_match and all(
                not (get_state(m) & 0x8000) for m in MODIFIER_VKS.values() if m not in mods)
            pressed = down and modifiers_match
            if pressed and not previous_pressed and time.monotonic() - last_trigger > 0.18:
                last_trigger = time.monotonic()
                try:
                    self.on_press()
                except Exception:
                    pass
            previous_pressed = pressed

    def close(self):
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=0.3)


class WarhornPlayer:
    """Owns exactly one ordinary pygame SFX channel, not the music channel."""

    def __init__(self, directory: Path):
        self.directory = Path(directory)
        self._lock = threading.RLock()
        self._mixer = None
        self._channel = None
        self._sound = None
        self._sound_path: Path | None = None
        self._mixer_was_off = False

    def available(self) -> list[str]:
        if not self.directory.is_dir():
            return []
        return sorted((p.name for p in self.directory.iterdir() if p.is_file() and p.suffix.lower() in SFX_EXTENSIONS), key=str.casefold)

    def resolve_sound(self, name: str) -> Path:
        if not isinstance(name, str) or not name or name != Path(name).name or Path(name).suffix.lower() not in SFX_EXTENSIONS:
            raise ValueError('Choose a valid MP3, WAV, or OGG effect from the Warhorn library.')
        path = self.directory / name
        if not path.is_file() or not path.resolve().is_relative_to(self.directory.resolve()):
            raise FileNotFoundError('Warhorn audio file not found: ' + name)
        return path

    def _prepare_audio(self, name: str):
        from pygame import mixer
        if mixer.get_init() is None:
            mixer.init()
            self._sound = None
            self._channel = None
            self._sound_path = None
        if mixer.get_num_channels() < 8:
            mixer.set_num_channels(8)
        if self._channel is None:
            self._channel = mixer.Channel(7)
        path = self.resolve_sound(name)
        if self._sound is None or path != self._sound_path:
            self._sound = mixer.Sound(str(path))
            self._sound_path = path
        self._mixer = mixer

    def is_playing(self) -> bool:
        with self._lock:
            try:
                return bool(self._mixer and self._mixer.get_init() and
                            self._channel and self._channel.get_busy())
            except Exception:
                return False

    def toggle(self, name: str, volume: float, loop: bool) -> str:
        """Press once: play. Press again while active: stop. Return action."""
        with self._lock:
            # Validate the selected library sound even on a stop/toggle call.
            self.resolve_sound(name)
            if self.is_playing():
                self.stop()
                return 'stopped'
            self._prepare_audio(name)
            assert self._channel is not None
            self._channel.set_volume(max(0.0, min(1.0, float(volume))))
            self._channel.play(self._sound, loops=-1 if loop else 0)
            return 'playing'

    def set_volume(self, volume: float):
        with self._lock:
            if self._channel and self._mixer and self._mixer.get_init():
                self._channel.set_volume(max(0.0, min(1.0, float(volume))))

    def stop(self):
        with self._lock:
            if self._channel and self._mixer and self._mixer.get_init():
                self._channel.stop()

    def engine_stopped(self):
        # A stopped quantum engine may have shut down pygame's shared mixer.
        # Drop only our cached native audio objects when the mixer is gone.
        with self._lock:
            if self._mixer is not None and not self._mixer.get_init():
                self._channel = None
                self._sound = None
                self._sound_path = None

    def close(self):
        self.stop()
        # NEVER quit the shared mixer: the quantum soundtrack may be playing.
