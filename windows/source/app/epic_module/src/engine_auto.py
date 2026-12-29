"""Operation Epic Arrival v1.3.8 test engine - v1.3.7 plus optional experimental sensors.

Windows 11, Star Citizen cockpit HUD at 2560x1080. This is an external screen
reader: no injected game code, mods, or game files are changed.
F9/F10/Alt+F10 are detected via a background Windows key-state poll; no keys are injected.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from queue import SimpleQueue
from threading import Event, Thread

import mss
from PIL import Image, ImageOps
import pytesseract
from experimental_sensors import PredictiveETAModel, FlashExitObserver
from fast_input_control import FastControls
from cue_guard import suspicious_near_arrival_leap

# Calibrated from a Star Citizen 2560x1080, 45-second first-person recording.
# Each tuple is (distance_remaining_in_km, seconds_until_quantum_exit).
# Distance units in HUD: Gm = 1,000,000 km; Mm = 1,000 km.
CALIBRATION = [
    (0.0, 0.0),
    (721.8, 0.5),
    (23_800.0, 3.5),
    (85_100.0, 6.5),
    (185_000.0, 9.5),
    (499_800.0, 15.5),
    (1_260_000.0, 24.5),
]

# Initial candidate, based on a pronounced early audio onset. You can change it.
IMPACT_AT_SECONDS = 14.7
ETA_ADJUSTMENT_SECONDS = -4.6  # Base calibration; saved tuning adds to this.
# Keep MP3s and saved settings next to the EXE rather than in PyInstaller's _internal.
BASE_FOLDER = (Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False)
               else Path(__file__).resolve().parent)
LEGACY_TUNING_FILE = BASE_FOLDER / 'timing_offset.json'
SONG_SETTINGS_FILE = BASE_FOLDER / 'song_settings.json'
OVERLAY_SETTINGS_FILE = BASE_FOLDER / 'overlay_settings.json'
TUNING_STEP_SECONDS = 1.0
MAX_EXTRA_DELAY_SECONDS = 20.0


def _read_v6_delay() -> float:
    """Import the user's hard-won v6 +5 second calibration on first v7 launch."""
    try:
        value = float(json.loads(LEGACY_TUNING_FILE.read_text(encoding='utf-8'))['extra_delay_seconds'])
        if -MAX_EXTRA_DELAY_SECONDS <= value <= MAX_EXTRA_DELAY_SECONDS:
            return value
    except (FileNotFoundError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        pass
    return 0.0


class SongLibrary:
    """Manually selected MP3s with independent, persistent cue and timing settings."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.tracks: list[Path] = []
        self.selected_name: str | None = None
        self.settings: dict[str, dict[str, float]] = {}
        self.is_migrating = not SONG_SETTINGS_FILE.exists()
        if not self.is_migrating:
            try:
                data = json.loads(SONG_SETTINGS_FILE.read_text(encoding='utf-8'))
                if isinstance(data, dict):
                    selected = data.get('selected_song')
                    if isinstance(selected, str):
                        self.selected_name = selected
                    records = data.get('songs', {})
                    if isinstance(records, dict):
                        for filename, record in records.items():
                            if not isinstance(filename, str) or not isinstance(record, dict):
                                continue
                            try:
                                impact = float(record.get('impact_at_seconds', IMPACT_AT_SECONDS))
                                extra = float(record.get('extra_delay_seconds', 0))
                            except (ValueError, TypeError):
                                continue
                            if 0 < impact <= 600 and -MAX_EXTRA_DELAY_SECONDS <= extra <= MAX_EXTRA_DELAY_SECONDS:
                                self.settings[filename] = {
                                    'impact_at_seconds': impact,
                                    'extra_delay_seconds': extra,
                                }
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                print(f'Warning: could not read song_settings.json ({exc}); using defaults.')
        self.rescan()

    def _default_name(self) -> str | None:
        if not self.tracks:
            return None
        return next((p.name for p in self.tracks if 'helldivers' in p.name.casefold()), self.tracks[0].name)

    def rescan(self) -> None:
        """Refresh track list so newly copied MP3s become available with F10."""
        self.tracks = sorted(self.folder.glob('*.mp3'), key=lambda p: p.name.casefold())
        available = {p.name for p in self.tracks}
        changed = False
        if self.selected_name not in available:
            self.selected_name = self._default_name()
            changed = True
        for track in self.tracks:
            if track.name not in self.settings:
                self.settings[track.name] = {
                    'impact_at_seconds': IMPACT_AT_SECONDS,
                    'extra_delay_seconds': 0.0,
                }
                changed = True
        if self.is_migrating and self.selected_name:
            self.settings[self.selected_name]['extra_delay_seconds'] = _read_v6_delay()
            print(f'Imported v6 timing for {self.selected_name}: '
                  f"{self.settings[self.selected_name]['extra_delay_seconds']:+.1f}s")
            self.is_migrating = False
            changed = True
        if changed and self.selected_name:
            self.save()

    def save(self) -> None:
        """Write settings atomically to reduce risk of losing user's calibration."""
        data = {'selected_song': self.selected_name, 'songs': self.settings}
        temp_path = SONG_SETTINGS_FILE.with_suffix('.json.tmp')
        temp_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        temp_path.replace(SONG_SETTINGS_FILE)

    @property
    def current(self) -> Path | None:
        return next((p for p in self.tracks if p.name == self.selected_name), None)

    def params(self) -> tuple[float, float]:
        record = self.settings.get(self.selected_name or '', {})
        return (float(record.get('impact_at_seconds', IMPACT_AT_SECONDS)),
                float(record.get('extra_delay_seconds', 0)))

    def next_song(self) -> Path | None:
        self.rescan()
        if not self.tracks:
            return None
        names = [p.name for p in self.tracks]
        index = names.index(self.selected_name) if self.selected_name in names else -1
        self.selected_name = names[(index + 1) % len(names)]
        self.save()
        return self.current

    def tune(self, direction: int) -> float | None:
        if not self.current:
            return None
        record = self.settings[self.selected_name]
        record['extra_delay_seconds'] = round(max(-MAX_EXTRA_DELAY_SECONDS,
            min(MAX_EXTRA_DELAY_SECONDS, record['extra_delay_seconds']
                + direction * TUNING_STEP_SECONDS)), 2)
        self.save()
        return record['extra_delay_seconds']


# User-friendly music controls. Fade in starts as soon as playback begins.
FADE_IN_MS = 3500  # 3.5-second smooth fade in
FADE_OUT_MS = 800  # Short fade when F9 turns music OFF
MUSIC_VOLUME = 0.85  # 0.0 to 1.0

# Star Citizen puts the changing destination distance at different HUD heights.
# The original v9 70x20 Ironclad window is preserved as the FIRST candidate.
# These additional narrow windows cover the centered fighter distance in a
# 2560x1080 cockpit, as seen during QT in the Wolf. No game memory is accessed.
# Fractions scale automatically to monitor size; other HUD layouts may differ.
HUD_REGIONS = [
    ('Ironclad (original v9)', (1245 / 2560, 591 / 1080, 1315 / 2560, 611 / 1080)),
    ('Fighter high', (1190 / 2560, 455 / 1080, 1390 / 2560, 485 / 1080)),
    ('Fighter mid-high', (1190 / 2560, 478 / 1080, 1390 / 2560, 508 / 1080)),
    ('Fighter middle', (1190 / 2560, 501 / 1080, 1390 / 2560, 531 / 1080)),
    ('Fighter low', (1190 / 2560, 524 / 1080, 1390 / 2560, 554 / 1080)),
    # Based on the Wolf's real, original 2560x1080 screenshot. In v9.2 the
    # target distance straddled the boundary between 'middle' and 'low'.
    # This narrower rectangle fully contains the moving distance line.
    ('Wolf centered target', (1250 / 2560, 510 / 1080, 1325 / 2560, 539 / 1080)),
    # Polaris: exact position of the distance line in a genuine 2048x864
    # screenshot (a downscaled 2560x1080 capture), with the destination
    # NAME above it. Start below that label so OCR only sees the distance.
    ('Polaris distance only', (1225 / 2560, 596 / 1080, 1333 / 2560, 620 / 1080)),
    # Destination names may wrap or push the distance down by one or more
    # HUD text rows. This taller band still covers the original location, but
    # lets OCR locate a Gm/Mm/km value at another vertical position.
    ('Dynamic destination distance (vertical band)',
     (1200 / 2560, 560 / 1080, 1360 / 2560, 706 / 1080)),
]
WOLF_REGION_INDEX = 5
POLARIS_REGION_INDEX = 6
POLARIS_DYNAMIC_REGION_INDEX = len(HUD_REGIONS) - 1
# Legacy name retained for programs that use crop_hud directly.
HUD_RECT_FRACTION = HUD_REGIONS[0][1]


def make_hud_region(monitor: dict, fractions: tuple[float, float, float, float]) -> dict:
    x0, y0, x1, y1 = fractions
    return {
        'left': monitor['left'] + round(monitor['width'] * x0),
        'top': monitor['top'] + round(monitor['height'] * y0),
        'width': max(1, round(monitor['width'] * (x1 - x0))),
        'height': max(1, round(monitor['height'] * (y1 - y0))),
    }


def hud_distance_resolution_km(raw: str) -> float:
    """Resolution of the displayed HUD number, not physical distance precision.

    For example 76.5 Gm is rounded to 100,000 km; an apparent 0.1 Gm
    difference across consecutive samples is not a precise velocity sample.
    """
    match = re.search(r'(?<![A-Za-z0-9.])\d{1,4}(?:\.(\d{1,3}))?\s*(Gm|Mm|km)(?![A-Za-z0-9])',
                      raw.replace(',', '.'), re.IGNORECASE)
    if not match:
        return 10_000.0  # Conservative fallback for OCR-repaired readouts.
    scale = {'gm': 1_000_000.0, 'mm': 1_000.0, 'km': 1.0}[match.group(2).lower()]
    decimals = len(match.group(1) or '')
    return scale / (10 ** decimals)


def distance_step(previous: float, current: float, dt: float,
                  previous_raw: str = '', current_raw: str = '') -> tuple[str, float]:
    """Classify a jump between OCR reads without converting display rounding into bad speed.

    Returns ('moving'|'steady'|'bad', estimated speed km/s). Rejects a jump
    to a completely different marker; tolerates a single display quantum at
    either end of a measured interval. It never updates a tracking baseline
    with a reading classified 'bad'.
    """
    if dt <= 0:
        return 'bad', 0.0
    rounding = 1.2 * max(hud_distance_resolution_km(previous_raw),
                         hud_distance_resolution_km(current_raw))
    delta = previous - current
    # v1.3.4 incorrectly let the distance *increase* by 1,000 km even when
    # the HUD displayed precise km. A genuine 23.9km reading could be replaced
    # by 239km and 623km; the bogus value would corrupt the ETA/baseline.
    # Only tolerate a tiny reversal compatible with the displayed precision.
    # Small reverse jitter is ignored by run_detector, never committed.
    reverse_tolerance = min(10_000.0, max(0.5, rounding * 0.05))
    if delta < -reverse_tolerance:
        return 'bad', 0.0
    if delta > MAX_SANE_QUANTUM_RATE_KM_S * dt + rounding:
        return 'bad', 0.0
    if delta <= 0.0:
        return 'steady', 0.0
    speed = min(MAX_SANE_QUANTUM_RATE_KM_S, delta / dt)
    # A destination number can step by 0.01 or 0.1 Gm. Preserve legitimate
    # jumps shorter than a couple of seconds without accepting pure jitter.
    minimum_delta = max(250.0 * dt, min(rounding * .06, 6_000.0))
    return ('moving' if delta >= minimum_delta else 'steady'), speed


def detect_hud_region(grabber, regions: list[dict],
                      preferred_index: int | None = None,
                      candidate_history: dict | None = None,
                      reference_distance: float | None = None,
                      reference_raw: str = '',
                      reference_at: float = 0.0,
                      diagnostics: dict | None = None):
    """Ignore stationary background waypoints until an actual moving target is seen.

    When no position is locked, collect consecutive readings PER crop. A
    destination only becomes the active target after the displayed distance
    decreases at a credible quantum rate. This avoids picking an unrelated
    unchanging '82.6Gm' marker (seen in the Wolf troubleshooting log).

    Once locked, stick to that one location across short OCR dropouts; don't
    swap to another marker until the old lock has timed out in run_detector.
    """
    def read_index(idx: int, y_offset: int = 0, quick: bool = False):
        rect = dict(regions[idx])
        rect['top'] += y_offset
        shot = grabber.grab(rect)
        image = Image.frombytes('RGB', shot.size, shot.rgb)
        # Wolf centered target is narrow and its white text needs a psm6 pass.
        reading = ocr_distance(
            image, quick=quick, prefer_block=(idx == WOLF_REGION_INDEX),
            prefer_polaris=(idx in (POLARIS_REGION_INDEX, POLARIS_DYNAMIC_REGION_INDEX)),
            search_lines=(idx == POLARIS_DYNAMIC_REGION_INDEX))
        if reading is not None:
            if diagnostics is not None:
                diagnostics['distance_candidates'] = diagnostics.get('distance_candidates', 0) + 1
            return idx, reading[0], reading[1]
        return None

    if preferred_index is not None:
        # A tall crop can contain a SECOND waypoint, even while its first OCR
        # result is readable. Do not accept the first number blindly: compare
        # each candidate to the last trustworthy distance/time first.
        def agrees_with_current_target(hit):
            if hit is None:
                return False
            if reference_distance is None or reference_at <= 0:
                return True
            age = time.monotonic() - reference_at
            if age <= 0:
                return False
            quality, _ = distance_step(reference_distance, hit[1], age,
                                        reference_raw, hit[2])
            return quality != 'bad'

        # Most scans cost one OCR pass. Extra passes happen only when the first
        # read is missing or implausible. This matters for fast/short jumps.
        found = read_index(preferred_index)
        if agrees_with_current_target(found):
            return found
        # Long names may push the distance vertically; glints can also make
        # the main line read a nearby *wrong* marker. Try adjacent strips.
        for offset in (12, -12, 24, -24):
            found = read_index(preferred_index, offset, quick=True)
            if agrees_with_current_target(found):
                return found
        # The centered Polaris and tall dynamic regions cover the same target
        # in different positions. A VALID handoff retains the movement history.
        alternatives = (
            (POLARIS_DYNAMIC_REGION_INDEX, POLARIS_REGION_INDEX)
            if preferred_index == POLARIS_REGION_INDEX else
            (POLARIS_REGION_INDEX, POLARIS_DYNAMIC_REGION_INDEX)
            if preferred_index == POLARIS_DYNAMIC_REGION_INDEX else
            (POLARIS_REGION_INDEX, POLARIS_DYNAMIC_REGION_INDEX)
            if preferred_index in (0, WOLF_REGION_INDEX) else ()
        )
        for idx in alternatives:
            if idx == preferred_index:
                continue
            found = read_index(idx, quick=True)
            if agrees_with_current_target(found):
                return found
        # A bad result does NOT become the next baseline. Hold the confirmed
        # distance until a plausible number returns or the quiet timeout ends.
        return None

    if candidate_history is None:
        candidate_history = {}
    now = time.monotonic()
    plausible = []
    # Check all the potential center-HUD locations. Static markers are ignored.
    # Check the Wolf target crop early, but still support Ironclad and others.
    indices = [POLARIS_REGION_INDEX, POLARIS_DYNAMIC_REGION_INDEX, WOLF_REGION_INDEX] + [
        idx for idx in range(len(regions))
        if idx not in (POLARIS_REGION_INDEX, POLARIS_DYNAMIC_REGION_INDEX,
                       WOLF_REGION_INDEX)]
    for idx in indices:
        found = read_index(idx, quick=True)
        if found is None:
            continue
        _, distance, raw = found
        previous = candidate_history.get(idx)
        if previous is not None:
            last_distance, last_at, last_raw = previous
            dt = now - last_at
            if 0 < dt < 15:
                category, _ = distance_step(last_distance, distance, dt, last_raw, raw)
                if category == 'moving':
                    plausible.append((idx, distance, raw))
                elif category == 'bad':
                    # Never replace a good candidate with a single false OCR
                    # number. Discard only stale candidates after a real gap.
                    continue
            elif dt >= 15:
                candidate_history[idx] = (distance, now, raw)
                continue
        candidate_history[idx] = (distance, now, raw)
    # Bridge the same destination between two *nearby* centre crops. Without
    # this, Polaris and vertical-band candidates can alternate every frame and
    # never accumulate a decreasing pair in either individual history.
    center_indices = (POLARIS_REGION_INDEX, POLARIS_DYNAMIC_REGION_INDEX)
    center = candidate_history.get('_center_last')
    current_centers = [(idx, *candidate_history[idx]) for idx in center_indices
                       if idx in candidate_history and candidate_history[idx][1] == now]
    if not plausible and center is not None and current_centers:
        old_km, old_at, old_raw, old_idx = center
        for idx, new_km, new_at, new_raw in current_centers:
            if idx == old_idx or not (0 < new_at - old_at < 15):
                continue
            verdict, _ = distance_step(old_km, new_km, new_at - old_at, old_raw, new_raw)
            if verdict == 'moving':
                plausible.append((idx, new_km, new_raw))
                break
    if current_centers:
        # Prefer the center single-line readout to the wider band.
        idx, val, stamp, raw = sorted(current_centers, key=lambda x: x[0] != POLARIS_REGION_INDEX)[0]
        if center is None or distance_step(center[0], val, max(.001, stamp-center[1]), center[2], raw)[0] != 'bad':
            candidate_history['_center_last'] = (val, stamp, raw, idx)
    if plausible:
        # Prefer the exact centered readout if several are changing.
        idx, distance, raw = min(
            plausible, key=lambda hit: (hit[0] not in
                                        (POLARIS_REGION_INDEX, POLARIS_DYNAMIC_REGION_INDEX),
                                        hit[0] != WOLF_REGION_INDEX, hit[0]))
        candidate_history.clear()
        return idx, distance, raw
    return None

# A fast, large decrease in distance indicates active quantum travel, rather
# than a marker that remains visible while the ship is parked or cruising.
MIN_QUANTUM_RATE_KM_S = 250.0
MAX_SANE_QUANTUM_RATE_KM_S = 1_000_000.0  # OCR plausibility ceiling, not a physical light-speed limit; observed trip exceeded 580,000 km/s.
OCR_INTERVAL_SECONDS = 0.30
MISSING_RESET_SECONDS = 22.0  # Hold confirmed target across glare.
# A temporary HUD loss must not let the music play twice in the same jump.
# In the 2026-11-21 log the distance returned after ~10s missing, and
# the old post-cue reset had already rearmed the soundtrack after 4s.
POST_CUE_HUD_LOSS_SECONDS = 24.0


def should_release_hud_lock(now: float, last_seen: float, triggered: bool,
                            impact_due_at: float | None) -> bool:
    """Treat brief HUD loss after playback as the same quantum jump."""
    if not last_seen:
        return False
    if not triggered:
        return now - last_seen >= MISSING_RESET_SECONDS
    return (impact_due_at is not None and now >= impact_due_at + 2.5
            and now - last_seen >= POST_CUE_HUD_LOSS_SECONDS)


def should_release_stale_lock(now: float, last_motion_at: float,
                              category: str, triggered: bool) -> bool:
    """A cued jump must not rearm due to momentary OCR stagnation."""
    timeout = POST_CUE_HUD_LOSS_SECONDS if triggered else 14.0
    return (last_motion_at > 0 and now - last_motion_at > timeout
            and category != 'moving')


class MusicHotkeys:
    """Poll F9 / F10 on Windows without blocking OCR or injecting game input."""
    VK_F9 = 0x78
    VK_F10 = 0x79
    VK_SHIFT = 0x10
    VK_CTRL = 0x11
    VK_ALT = 0x12

    def __init__(self) -> None:
        if sys.platform != 'win32':
            raise RuntimeError('The keyboard shortcuts require Windows.')
        import ctypes
        user32 = ctypes.WinDLL('user32', use_last_error=True)
        self._get_key_state = user32.GetAsyncKeyState
        self._get_key_state.argtypes = [ctypes.c_int]
        self._get_key_state.restype = ctypes.c_short
        self._stop = Event()
        self._pending: SimpleQueue[str] = SimpleQueue()
        self._thread = Thread(target=self._watch, daemon=True, name='epic-arrival-hotkeys')

    def start(self) -> None:
        self._thread.start()

    def _watch(self) -> None:
        was_f9 = bool(self._get_key_state(self.VK_F9) & 0x8000)
        was_f10 = bool(self._get_key_state(self.VK_F10) & 0x8000)
        last_f9 = -1_000.0
        last_f10 = -1_000.0
        while not self._stop.is_set():
            f9 = bool(self._get_key_state(self.VK_F9) & 0x8000)
            f10 = bool(self._get_key_state(self.VK_F10) & 0x8000)
            now = time.monotonic()
            if f9 and not was_f9 and now - last_f9 >= 0.25:
                if self._get_key_state(self.VK_CTRL) & 0x8000:
                    self._pending.put('earlier')
                elif self._get_key_state(self.VK_SHIFT) & 0x8000:
                    self._pending.put('later')
                else:
                    self._pending.put('toggle')
                last_f9 = now
            if f10 and not was_f10 and now - last_f10 >= 0.25:
                # Alt+F10 controls the popup; it must NOT advance the song.
                self._pending.put('toggle_overlay' if self._get_key_state(self.VK_ALT) & 0x8000 else 'next_song')
                last_f10 = now
            was_f9, was_f10 = f9, f10
            self._stop.wait(0.02)

    def drain(self) -> list[str]:
        events = []
        while not self._pending.empty():
            events.append(self._pending.get_nowait())
        return events

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=1.0)


class TrackOverlay:
    """Temporary, optional track/music-status popup. Tk UI lives on its own thread.

    Never touches the game, injects input, or draws over the distance OCR box.
    The UI is best-effort: exclusive-fullscreen games may hide ordinary Windows
    topmost windows. Its absence must never interfere with audio timing.
    """
    HOLD_SECONDS = 3.0
    FADE_SECONDS = 0.45

    def __init__(self) -> None:
        self.enabled = self._read_enabled()
        self._messages = SimpleQueue()
        self._stop = Event()
        self._thread = Thread(target=self._run, daemon=True, name='epic-arrival-overlay')

    @staticmethod
    def _read_enabled() -> bool:
        try:
            data = json.loads(OVERLAY_SETTINGS_FILE.read_text(encoding='utf-8'))
            return data.get('enabled', True) is not False if isinstance(data, dict) else True
        except (FileNotFoundError, OSError, ValueError, TypeError):
            return True

    def start(self) -> None:
        self._thread.start()

    def toggle(self) -> bool:
        self.enabled = not self.enabled
        try:
            # The overlay setting is separate from song_settings.json and v6 tuning.
            target = OVERLAY_SETTINGS_FILE.with_suffix('.json.tmp')
            target.write_text(json.dumps({'enabled': self.enabled}, indent=2) + '\n', encoding='utf-8')
            target.replace(OVERLAY_SETTINGS_FILE)
        except OSError as exc:
            print(f'Warning: overlay preference could not be saved ({exc}).', flush=True)
        if self.enabled:
            self._messages.put(('show', 'OVERLAY ENABLED', 'Press F10 to select a track'))
        else:
            self._messages.put(('hide', '', ''))
        return self.enabled

    def show_track(self, library: SongLibrary) -> None:
        if not self.enabled:
            return
        song = library.current
        if not song:
            self._messages.put(('show', 'NO MP3 FILES', 'Copy MP3s into the music folder'))
            return
        filenames = [p.name for p in library.tracks]
        number = filenames.index(song.name) + 1
        # This is only a display label: the full filename is printed in console.
        title = song.stem
        if len(title) > 42:
            title = title[:39] + '...'
        self._messages.put(('show', f'TRACK {number} / {len(filenames)}', title))

    def show_music_status(self, enabled: bool) -> None:
        """Show a brief visual confirmation for an ordinary F9 press.

        Shift+F9 and Ctrl+F9 remain tuning shortcuts and do not call this.
        Alt+F10 disables/enables all optional popups, including this one.
        """
        if not self.enabled:
            return
        if enabled:
            self._messages.put(('show', 'MUSIC ON', 'Automatic arrivals armed'))
        else:
            self._messages.put(('show', 'MUSIC OFF', 'Automatic arrivals disabled'))

    def close(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _run(self) -> None:
        try:
            import tkinter as tk
            import ctypes
            root = tk.Tk()
            root.withdraw()
            root.overrideredirect(True)
            root.attributes('-topmost', True)
            root.configure(background='#0a151b')
            width, height = 420, 82
            # Primary monitor, where Star Citizen is normally running.
            sw = root.winfo_screenwidth()
            left = max(0, sw - width - 24)
            root.geometry(f'{width}x{height}+{left}+28')
            frame = tk.Frame(root, bg='#0a151b', highlightbackground='#385966',
                             highlightcolor='#385966', highlightthickness=1)
            frame.pack(fill='both', expand=True)
            bar = tk.Frame(frame, bg='#74c7e1', width=5)
            bar.pack(side='left', fill='y')
            body = tk.Frame(frame, bg='#0a151b', padx=15, pady=9)
            body.pack(side='left', fill='both', expand=True)
            label = tk.Label(body, text='EPIC ARRIVAL', anchor='w',
                             font=('Segoe UI', 10, 'bold'), fg='#74c7e1', bg='#0a151b')
            label.pack(fill='x')
            song_label = tk.Label(body, text='', anchor='w',
                                  font=('Segoe UI', 13, 'bold'), fg='#f0f7fa', bg='#0a151b')
            song_label.pack(fill='x', pady=(3, 0))
            until = 0.0
            visible = False

            def click_through() -> None:
                # Prevent popup stealing Star Citizen mouse clicks or focus.
                #  -20=GWL_EXSTYLE; TRANSPARENT=0x20; TOOLWINDOW=0x80;
                #  LAYERED=0x80000; NOACTIVATE=0x08000000.
                if sys.platform != 'win32':
                    return
                u = ctypes.WinDLL('user32', use_last_error=True)
                u.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
                u.GetAncestor.restype = ctypes.c_void_p
                u.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
                u.GetWindowLongW.restype = ctypes.c_long
                u.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
                u.SetWindowLongW.restype = ctypes.c_long
                hwnd = u.GetAncestor(root.winfo_id(), 2)  # GA_ROOT
                if hwnd:
                    style = u.GetWindowLongW(hwnd, -20)
                    u.SetWindowLongW(hwnd, -20, style | 0x20 | 0x80 | 0x80000 | 0x08000000)

            def tick() -> None:
                nonlocal until, visible
                if self._stop.is_set():
                    root.destroy()
                    return
                while not self._messages.empty():
                    action, heading, track = self._messages.get_nowait()
                    if action == 'hide':
                        root.withdraw()
                        visible = False
                        until = 0.0
                    elif action == 'show':
                        if heading == 'MUSIC ON':
                            accent = '#66dfaa'
                        elif heading == 'MUSIC OFF':
                            accent = '#edbc7a'
                        else:
                            accent = '#74c7e1'
                        bar.configure(bg=accent)
                        label.configure(text='OPERATION EPIC ARRIVAL  |  ' + heading, fg=accent)
                        song_label.configure(text=track)
                        until = time.monotonic() + self.HOLD_SECONDS + self.FADE_SECONDS
                        root.attributes('-alpha', 0.94)
                        root.deiconify()
                        root.lift()
                        click_through()
                        visible = True
                if visible:
                    remaining = until - time.monotonic()
                    if remaining <= 0:
                        root.withdraw()
                        visible = False
                    elif remaining < self.FADE_SECONDS:
                        root.attributes('-alpha', max(0.01, 0.94 * remaining / self.FADE_SECONDS))
                root.after(40, tick)

            root.after(40, tick)
            root.mainloop()
        except Exception as exc:
            print(f'Overlay unavailable ({exc}). Music and hotkeys will still work.', flush=True)


def test_hotkeys() -> None:
    watcher = MusicHotkeys()
    library = SongLibrary(BASE_FOLDER)
    watcher.start()
    enabled = True
    overlay = TrackOverlay()
    overlay.start()
    print('F9: music ON/OFF | F10: NEXT song | Alt+F10: popup ON/OFF | Shift+F9: impact LATER 1s | Ctrl+F9: impact EARLIER 1s')
    print('Current song:', library.selected_name or '(no MP3 found)')
    if library.current:
        print(f'Current extra delay: {library.params()[1]:+.1f}s (saved per song).')
    print('Ctrl+C to quit.')
    try:
        while True:
            for action in watcher.drain():
                if action == 'toggle':
                    enabled = not enabled
                    print('F9 detected: music', 'ON' if enabled else 'OFF', flush=True)
                    overlay.show_music_status(enabled)
                elif action == 'next_song':
                    song = library.next_song()
                    print('F10 detected: selected', song.name if song else '(no MP3s yet)', flush=True)
                    overlay.show_track(library)
                elif action == 'toggle_overlay':
                    print('Alt+F10: popup', 'ON' if overlay.toggle() else 'OFF', flush=True)
                else:
                    delay = library.tune(1 if action == 'later' else -1)
                    if delay is None:
                        print('Copy an MP3 into the folder before tuning.')
                    else:
                        print(f'{action.upper()}: {library.selected_name} extra delay {delay:+.1f}s (SAVED)', flush=True)
            time.sleep(0.05)
    except KeyboardInterrupt:
        print('\nHotkey test stopped.')
    finally:
        watcher.close()
        overlay.close()


def setup_tesseract() -> None:
    import os
    # The full Tesseract folder is shipped next to the portable EXE.
    # Also allow development with an existing system installation.
    bundled_dir = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
    for file in (
        Path(os.environ['FLIGHT_NEXUS_TESSERACT']) if os.environ.get('FLIGHT_NEXUS_TESSERACT') else Path('__no_external_tesseract__'),
        Path(__file__).resolve().parent / 'Tesseract-OCR' / 'tesseract.exe',
        BASE_FOLDER / 'Tesseract-OCR' / 'tesseract.exe',
        bundled_dir / 'Tesseract-OCR' / 'tesseract.exe',
        Path(r'C:\Program Files\Tesseract-OCR\tesseract.exe'),
        Path(r'C:\Program Files (x86)\Tesseract-OCR\tesseract.exe'),
    ):
        if file.is_file():
            pytesseract.pytesseract.tesseract_cmd = str(file)
            return
    try:
        pytesseract.get_tesseract_version()
    except Exception as exc:
        raise RuntimeError(
            'Tesseract OCR was not found. The portable folder needs a full '
            'Tesseract-OCR folder, including tesseract.exe and tessdata.'
        ) from exc


def estimate_eta(distance_km: float, extra_delay: float = 0.0, observed_speed: float | None = None) -> float | None:
    if distance_km < 0 or distance_km > CALIBRATION[-1][0]:
        return None  # Too far out for this single-jump calibration.
    for (d0, t0), (d1, t1) in zip(CALIBRATION, CALIBRATION[1:]):
        if d0 <= distance_km <= d1:
            fraction = (distance_km - d0) / max(1e-6, d1 - d0)
            calibrated = t0 + (t1 - t0) * fraction + ETA_ADJUSTMENT_SECONDS + extra_delay
            # Adapt to drive speed during the final approach. Farther out, ships
            # accelerate/decelerate differently, so instantaneous speed is not a
            # reliable prediction. Keep the original calibration as a fallback.
            if observed_speed is not None and observed_speed > MIN_QUANTUM_RATE_KM_S and distance_km < 120_000:
                velocity_eta = distance_km / observed_speed + extra_delay
                if 0 < velocity_eta < 90:
                    weight = 0.75 if distance_km < 30_000 else 0.45
                    return (1 - weight) * calibrated + weight * velocity_eta
            return calibrated
    return None


# A complete distance line, not a substring of arbitrary OCR output.  In v1.3.2
# the tall crop sometimes returned hundreds of random characters containing
# "4 mm" or "5 km". Matching those fragments produced false 2-5 thousand km
# targets even when the real HUD distance was many Gm away.
_DISTANCE_LINE = re.compile(
    r"(?P<number>[0-9]{1,4}(?:\s*[.,]\s*[0-9]{1,3})?)\s*(?P<unit>G\s*m|M\s*m|k\s*m)",
    re.IGNORECASE,
)
# Star Citizen HUD G often resembles a digit 6 at low capture resolution.
_POLARIS_G_REPAIR = re.compile(
    r"(?P<number>[0-9]{1,3}\s*[.,]\s*[0-9]{1,2})6\s*m", re.I)


def parse_distance_text(raw: str, *, allow_polaris_repair: bool = False) -> tuple[float, str] | None:
    """Recognize one mostly-clean distance *line*, never a fragment inside OCR noise.

    The old fullmatch parser rejected realistic OCR like ``M 928.9Mm`` or
    ``12 . 0 Gm``. Permit slight spacing and exactly one stray leading
    standalone glyph, but not multiple numbers or random multi-word text.
    The movement/state machine still verifies that the value decreases.
    """
    if not isinstance(raw, str) or not raw.strip() or len(raw) > 220:
        return None
    lines = [ln.strip() for ln in raw.replace(',', '.').splitlines() if ln.strip()]
    if len(lines) > 9:
        return None
    candidates = []
    for line in lines:
        if len(line) > 26:
            continue
        # OCR line edges may contain isolated punctuation. Never strip digits.
        line = line.strip(' |:;[]()<>~')
        texts = [line]
        # A single stray HUD glyph before the distance is common in Polaris.
        # Limit it to ONE separated letter: 'M 928.9Mm' is plausible but
        # '464 47 48.0Gm' and waypoint names are never accepted.
        orphan = re.fullmatch(r'[GMKgm k]\s+(.{3,20})', line)
        if orphan:
            texts.append(orphan.group(1).strip())
        for token in texts:
            found = _DISTANCE_LINE.fullmatch(token)
            repaired = False
            if found is None and allow_polaris_repair:
                found = _POLARIS_G_REPAIR.fullmatch(token)
                repaired = found is not None
            if found is None:
                continue
            try:
                numeral = re.sub(r'\s+', '', found.group('number'))
                value = float(numeral)
                unit = ('Gm' if repaired else re.sub(r'\s+', '', found.group('unit')))
                factor = {'gm': 1_000_000.0, 'mm': 1_000.0, 'km': 1.0}[unit.lower()]
            except (ValueError, KeyError, IndexError):
                continue
            value_km = value * factor
            if 0 < value_km < 1_000_000_000:
                candidates.append((value_km, f'{numeral}{unit}'))
            break
    if not candidates:
        return None
    # Do not randomly choose between two distinct waypoints in one crop.
    if any(item[0] != candidates[0][0] for item in candidates[1:]):
        return None
    return candidates[0]


def ocr_distance(image: Image.Image, quick: bool = False,
                 prefer_block: bool = False,
                 prefer_polaris: bool = False,
                 search_lines: bool = False) -> tuple[float, str] | None:
    """Read a clean distance without allowing random star-field text to match.

    The tall dynamic Polaris crop is scanned as one block first. If that block
    is noisy, use overlapping one-line strips instead; this still finds a HUD
    number shifted down by a long destination name, but rejects stray tokens.
    """
    whitelist = '-c tessedit_char_whitelist=0123456789.,GMkm'

    def extract(view: Image.Image, psm: int, *, repair: bool = False):
        raw = pytesseract.image_to_string(
            view, config=f'--psm {psm} {whitelist}').strip()
        return parse_distance_text(raw, allow_polaris_repair=repair)


    # EXPERIMENTAL v1.4.3: RapidOCR PRIMARY, Tesseract FALLBACK.
    # Keep the original Tesseract code beneath this block unchanged.
    try:
        from rapidocr_experimental import read as rapid_read
        rapid_result = rapid_read(image, parser=lambda line: parse_distance_text(
            line, allow_polaris_repair=(prefer_polaris or search_lines)))
        if rapid_result is not None:
            return rapid_result
    except Exception:
        pass
    base = ImageOps.grayscale(image).resize(
        (image.width * 6, image.height * 6), Image.Resampling.BICUBIC)

    if search_lines:
        # A PSM11 block may contain the long name and quantum glitter. Never
        # trust a distance-like substring inside its long raw output.
        enhanced = ImageOps.autocontrast(base, cutoff=1)
        found = extract(enhanced, 11, repair=True)
        if found is not None:
            return found
        # Search vertically using smaller single-line windows. Pixel positions
        # are expressed as fractions so this works on 2560x1080 and scaled HUDs.
        height = image.height
        strip_h = max(20, round(height * 0.28))
        available = max(0, height - strip_h)
        offsets = [round(available * fraction) for fraction in (0.0, 0.25, 0.5, 0.75, 1.0)]
        for y in dict.fromkeys(offsets):
            strip = image.crop((0, y, image.width, min(height, y + strip_h)))
            strip_view = ImageOps.autocontrast(
                ImageOps.grayscale(strip).resize(
                    (strip.width * 6, strip.height * 6), Image.Resampling.BICUBIC),
                cutoff=1)
            found = extract(strip_view, 7, repair=True)
            if found is not None:
                return found
            # Text is sometimes too thin for block thresholding. Use a second
            # high-contrast pass only at the position with visible ink.
            if not quick:
                found = extract(strip_view.point(lambda p: 255 if p >= 145 else 0), 7, repair=True)
                if found is not None:
                    return found
        return None

    if prefer_polaris:
        enhanced = ImageOps.autocontrast(base, cutoff=1)
        views = [enhanced, enhanced.point(lambda p: 255 if p >= 150 else 0)] if quick else [
            enhanced, enhanced.point(lambda p: 255 if p >= 115 else 0),
            enhanced.point(lambda p: 255 if p >= 175 else 0)]
        for view in views:
            found = extract(view, 7, repair=True)
            if found is not None:
                return found
        return None

    attempts = ([(180, 6), (160, 11), (210, 6)] if quick else
                [(180, 6), (160, 11), (210, 6), (None, 11)]) if prefer_block else (
                [(180, 7)] if quick else [(180, 7), (210, 7), (None, 7)])
    for threshold, psm in attempts:
        view = (base.point(lambda p: 255 if p >= threshold else 0)
                if threshold is not None else base)
        found = extract(view, psm)
        if found is not None:
            return found
    return None


def crop_hud(image: Image.Image, region_index: int = 0) -> Image.Image:
    a, b, c, d = HUD_REGIONS[region_index][1]
    return image.crop((
        round(image.width * a), round(image.height * b),
        round(image.width * c), round(image.height * d),
    ))




def main() -> None:
    parser = argparse.ArgumentParser(description='Star Citizen v9.3 motion-verified multi-HUD quantum travel cinematic music sync (experimental).')
    parser.add_argument('--dry-run', action='store_true', help='Read distance and estimate arrival, without audio.')
    parser.add_argument('--test-hotkey', action='store_true', help='Test F9 and F10 outside the game; no music or OCR.')
    parser.add_argument('--image', type=Path, help='Check OCR against a screenshot file, then exit.')
    parser.add_argument('--monitor', type=int, default=1, help='Display number, default primary monitor (1).')
    args = parser.parse_args()

    if args.test_hotkey:
        test_hotkeys()
        return

    setup_tesseract()
    if args.image:
        im = Image.open(args.image).convert('RGB')
        any_match = False
        for idx, (name, _) in enumerate(HUD_REGIONS):
            cropped = crop_hud(im, idx)
            hit = ocr_distance(cropped,
                               prefer_polaris=idx in (POLARIS_REGION_INDEX,
                                                      POLARIS_DYNAMIC_REGION_INDEX),
                               search_lines=idx == POLARIS_DYNAMIC_REGION_INDEX)
            print(f'[{idx}] {name}:', hit, 'ETA:', estimate_eta(hit[0]) if hit else None)
            cropped.resize((cropped.width * 4, cropped.height * 4)).save(f'hud_crop_{idx}.png')
            any_match |= (hit is not None)
        if not any_match:
            print('No distance found. The HUD may be in another position; see hud_crop files.')
        return

    library = SongLibrary(BASE_FOLDER)
    player = None
    loaded_song_name = None
    if not args.dry_run:
        from pygame import mixer
        player = mixer
        song = library.current
        if song is None:
            raise RuntimeError('No MP3 found. Copy your Helldivers MP3 into this folder.')
        player.init()
        player.music.load(str(song))
        player.music.set_volume(MUSIC_VOLUME)
        loaded_song_name = song.name
        print('Selected music:', song.name)

    print('Serenity Desktop tracking engine v1.3.7 (v1.3.4 monotonic guard) - Ctrl+C to stop.')
    impact, delay = library.params()
    print(f'Selected song cue at {impact:.1f}s, extra delay {delay:+.1f}s; base correction {ETA_ADJUSTMENT_SECONDS:+.1f}s.')
    print('Stay in first-person cockpit view until the music starts. The musical impact point is provisional.')
    print('Press F9 ANYTIME to switch automatic music ON or OFF; music fades in over', FADE_IN_MS / 1000, 'seconds.')
    print('Shift+F9 = impact 1s LATER | Ctrl+F9 = impact 1s EARLIER (saved per song; NEXT jump).')
    print('F10 = select NEXT MP3 (for next music trigger). Add MP3s anytime; F10 refreshes list.')
    print('Alt+F10 = toggle ALL temporary popups ON/OFF (saved; default ON).')
    print('F9 shows a temporary MUSIC ON/OFF popup (when overlays are enabled).')
    print('F9 OFF fades out current music. F9 ON arms music for the NEXT quantum jump.')

    music_enabled = True
    hotkey = MusicHotkeys() if not args.dry_run else None
    overlay = TrackOverlay() if not args.dry_run else None
    if overlay:
        overlay.start()
    if hotkey:
        hotkey.start()
    try:
        run_detector(args, player, hotkey, music_enabled, library, loaded_song_name, overlay)
    finally:
        if hotkey:
            hotkey.close()
        if overlay:
            overlay.close()
        if player is not None:
            player.music.stop()
            player.quit()


def run_detector(args, player, hotkey, music_enabled: bool, library: SongLibrary, loaded_song_name: str | None, overlay: TrackOverlay | None = None, stop_event=None, gui_commands=None, event_callback=None) -> None:
    music_volume = max(0.0, min(1.0, float(getattr(args, 'music_volume', MUSIC_VOLUME))))
    last_distance = None
    last_raw = ""
    last_seen = 0.0
    last_status = 0.0
    moving_count = 0
    triggered = False
    impact_due_at = None
    trigger_eta = None
    invalid_streak = 0
    smoothed_speed = None
    last_motion_at = 0.0
    # Both features are opt-in, and settings are independent of song timing.
    eta_mode = getattr(args, 'eta_mode', 'baseline')
    if eta_mode not in ('baseline', 'predictive'):
        eta_mode = 'baseline'
    predictor = PredictiveETAModel()
    flash_observer = None
    last_eta_comparison = 0.0
    # Freeze the selected song and cue when a jump begins. F10 and timing
    # adjustments made mid-jump apply to the NEXT jump, not this one.
    jump_song = None
    jump_impact_marker = IMPACT_AT_SECONDS
    jump_extra_delay = 0.0
    with mss.MSS() as sct:
        if not 1 <= args.monitor < len(sct.monitors):
            raise RuntimeError(f'Monitor {args.monitor} not available. Choose 1-{len(sct.monitors)-1}.')
        m = sct.monitors[args.monitor]
        print(f'EXPERIMENT SETTINGS: ETA {eta_mode.upper()} | flash diagnostic '
              f'{"ON" if getattr(args, "flash_enabled", False) else "OFF"}. '
              'Flash observation NEVER starts or stops music.')
        if getattr(args, 'flash_enabled', False):
            try:
                flash_observer = FlashExitObserver(args.monitor)
            except Exception as exc:
                print(f'Flash diagnostic unavailable (music scanner unaffected): {exc}')
        print('Monitoring display', args.monitor, m['width'], 'x', m['height'])
        regions = [make_hud_region(m, fractions) for _, fractions in HUD_REGIONS]
        print('Auto-searching HUD positions (stable lock + vertical motion recovery):')
        for (name, _), region in zip(HUD_REGIONS, regions):
            print('  ', name, region)
        preferred_region = None
        candidate_history = {}  # Track independent locations before locking.
        last_no_distance_log = 0.0
        controls = FastControls(
            hotkey=hotkey, gui_commands=gui_commands, library=library,
            player=player, overlay=overlay, event_callback=event_callback,
            logger=print, music_enabled=music_enabled,
            music_volume=music_volume, stop_event=stop_event,
            fade_out_ms=FADE_OUT_MS)
        controls.start()
        try:
            while stop_event is None or not stop_event.is_set():
                if flash_observer is not None:
                    for flash in flash_observer.drain():
                        if flash['type'] == 'flash_error':
                            print('FLASH DIAGNOSTIC ERROR:', flash['message'], flush=True)
                        else:
                            offset = (flash['at'] - impact_due_at) if impact_due_at is not None else None
                            msg = ('>>> VISUAL EXIT FLASH CANDIDATE (diagnostic ONLY): '
                                   f"brightness {flash['mean']:.1f}, "
                                   f"bright area {flash['bright_fraction']*100:.1f}%")
                            if offset is not None:
                                msg += f'; flash minus scheduled music climax {offset:+.1f}s'
                            print(msg, flush=True)
                            if event_callback:
                                event_callback({'type':'flash_candidate', 'offset':offset,
                                                'mean':flash['mean'],
                                                'bright_fraction':flash['bright_fraction']})
                if not controls.reset_requests.empty():
                    controls.reset_requests.get_nowait()
                    # Explicit GUI recovery. Never modify a song's timing.
                    last_distance = None
                    last_raw = ""
                    last_seen = 0.0
                    last_motion_at = 0.0
                    preferred_region = None
                    candidate_history.clear()
                    moving_count = invalid_streak = 0
                    smoothed_speed = None
                    predictor.reset()
                    if flash_observer: flash_observer.disarm()
                    triggered = False
                    impact_due_at = trigger_eta = None
                    jump_song = None
                    jump_impact_marker = IMPACT_AT_SECONDS
                    jump_extra_delay = 0.0
                    print('>>> HUD TRACKING RESET (music timing unchanged).', flush=True)
                    if event_callback: event_callback({'type': 'state', 'state': 'READY'})
                diagnostics = {}
                region_read = detect_hud_region(
                    sct, regions, preferred_region, candidate_history,
                    last_distance, last_raw, last_seen, diagnostics)
                if event_callback: event_callback({'type': 'scan_heartbeat'})
                now = time.monotonic()  # The reading was captured during this OCR pass.
                if region_read is None:
                    if now - last_no_distance_log > 10.0:
                        if diagnostics.get('distance_candidates'):
                            print('HUD: readable distance found, but no credible decrease '
                                  'confirmed (holding/rechecking quantum target).', flush=True)
                        else:
                            print('HUD: no clean destination distance read in scanned areas; '
                                  'check target position and first-person HUD.', flush=True)
                        last_no_distance_log = now
                        if event_callback: event_callback({'type': 'state', 'state': 'SEARCHING HUD'})
                    # Do not re-arm after a brief HUD loss mid-quantum.
                    # Only prolonged loss after the cue can end this jump.
                    if should_release_hud_lock(now, last_seen, triggered, impact_due_at):
                        if triggered:
                            # The exit time is approximate: the final readable HUD frame
                            # can precede actual quantum exit by a fraction of a second.
                            if impact_due_at is not None:
                                delta = (last_seen + OCR_INTERVAL_SECONDS * 0.5) - impact_due_at
                                early_late = ('early' if delta > 0 else 'late')
                                print(f'>>> APPROX. SYNC ERROR: music impact {abs(delta):.1f}s {early_late} vs HUD disappearance') if abs(delta) <= 4.0 else print('>>> SYNC DIAGNOSTIC UNRELIABLE: large HUD gap; timing calibration unchanged.')
                                print('    Measure across several jumps; HUD disappearance is not a guaranteed exit signal.')
                            print('HUD disappeared. Ready for next quantum jump.')
                            if event_callback: event_callback({'type': 'state', 'state': 'READY'})
                        triggered = False
                        impact_due_at = None
                        trigger_eta = None
                        moving_count = 0
                        invalid_streak = 0
                        smoothed_speed = None
                        predictor.reset()
                        if flash_observer: flash_observer.disarm()
                        last_distance = None
                        last_raw = ""
                        last_seen = 0
                        last_motion_at = 0.0
                        preferred_region = None
                        candidate_history.clear()
                        jump_song = None
                        jump_impact_marker = IMPACT_AT_SECONDS
                        jump_extra_delay = 0.0
                    time.sleep(OCR_INTERVAL_SECONDS)
                    continue

                region_index, distance, raw = region_read
                if preferred_region != region_index:
                    if preferred_region is not None and last_distance is not None and last_seen:
                        # A nearby capture region can contain the SAME target.
                        # Preserve tracking only if the measured motion agrees.
                        quality, _ = distance_step(last_distance, distance,
                            now - last_seen, last_raw, raw)
                        same_target = quality != 'bad'
                    else:
                        same_target = False
                    preferred_region = region_index
                    if same_target:
                        print(f'>>> HUD POSITION RECOVERED: {HUD_REGIONS[region_index][0]} '
                              '(continuing the same quantum lock).', flush=True)
                    else:
                        print(f'>>> HUD POSITION: {HUD_REGIONS[region_index][0]} '
                              f'(distance {raw}); tracking from here.', flush=True)
                        last_motion_at = now
                        last_distance = None
                        last_raw = ""
                        last_seen = 0.0
                        moving_count = 0
                        smoothed_speed = None
                        invalid_streak = 0
                        predictor.reset()
                        if flash_observer: flash_observer.disarm()
                speed = 0.0
                category = 'steady'
                if last_distance is not None and last_seen:
                    dt = now - last_seen
                    category, speed = distance_step(last_distance, distance, dt,
                                                    last_raw, raw)
                    if category == 'bad':
                        invalid_streak += 1
                        # Preserve the last credible read and quantum lock. A
                        # fleeting asteroid marker or OCR glitch is NOT a new
                        # baseline, even if it happens several times in a row.
                        if invalid_streak in (3, 10):
                            print(f'HUD: rejected {invalid_streak} inconsistent reads; '
                                  'holding last reliable quantum distance.', flush=True)
                        time.sleep(OCR_INTERVAL_SECONDS)
                        continue
                    if (category == 'moving' and
                            suspicious_near_arrival_leap(
                                last_distance, distance, dt,
                                smoothed_speed, moving_count)):
                        # An occasional OCR read drops leading HUD digits.
                        # Hold the previous credible distance and rescan;
                        # importantly, do not cue music from this sample.
                        invalid_streak += 1
                        print(f'HUD: SUSPECT NEAR-ARRIVAL OCR JUMP REJECTED: '
                              f'{last_raw} -> {raw} in {dt:.1f}s; '
                              'holding last reliable distance.', flush=True)
                        time.sleep(OCR_INTERVAL_SECONDS)
                        continue
                    if distance > last_distance:
                        # A small upward OCR jitter might fall inside the
                        # rounding tolerance, but a destination in quantum
                        # cannot get farther away. Keep the older, smaller
                        # and trusted distance/time as the next baseline.
                        time.sleep(OCR_INTERVAL_SECONDS)
                        continue
                    if category == 'moving':
                        last_motion_at = now
                        smoothed_speed = (speed if smoothed_speed is None
                                          else 0.7 * smoothed_speed + 0.3 * speed)
                        moving_count = min(moving_count + 1, 10)
                    elif category == 'steady' and moving_count > 0:
                        # Rounded values repeat while the ship is still in QT.
                        # Do not erase a confirmed movement streak immediately.
                        if now - last_motion_at > 6.0:
                            moving_count = max(moving_count - 1, 0)
                if should_release_stale_lock(now, last_motion_at, category, triggered):
                    print('>>> HUD STALE LOCK RELEASED: no credible quantum '
                          'movement for the required hold. Ready for a fresh jump.', flush=True)
                    last_distance = None
                    last_raw = ""
                    last_seen = 0.0
                    last_motion_at = 0.0
                    preferred_region = None
                    candidate_history.clear()
                    moving_count = invalid_streak = 0
                    smoothed_speed = None
                    predictor.reset()
                    if flash_observer: flash_observer.disarm()
                    triggered = False
                    impact_due_at = trigger_eta = None
                    jump_song = None
                    jump_impact_marker = IMPACT_AT_SECONDS
                    jump_extra_delay = 0.0
                    if event_callback: event_callback({'type': 'state', 'state': 'READY'})
                    time.sleep(OCR_INTERVAL_SECONDS)
                    continue
                last_distance, last_seen, last_raw = distance, now, raw
                invalid_streak = 0
                if moving_count >= 1 and jump_song is None:
                    with controls.lock:
                        jump_song = library.current
                        jump_impact_marker, jump_extra_delay = library.params()
                    if jump_song is not None:
                        if event_callback: event_callback({'type': 'state', 'state': 'TRACK LOCKED'})
                        print('>>> QUANTUM TRACK LOCKED:', jump_song.name,
                              f'(cue {jump_impact_marker:.1f}s; extra delay {jump_extra_delay:+.1f}s)',
                              flush=True)
                impact_marker = jump_impact_marker if jump_song is not None else library.params()[0]
                extra_delay = jump_extra_delay if jump_song is not None else library.params()[1]
                baseline_eta = estimate_eta(distance, extra_delay, smoothed_speed)
                if category == 'moving':
                    predictor.observe(distance, smoothed_speed, now)
                # The new mathematical model is anchored to the saved timing
                # calibration and cannot invent an ETA when the base model has none.
                prediction = predictor.forecast(
                    distance, baseline_eta, ETA_ADJUSTMENT_SECONDS + extra_delay)
                eta = (prediction.seconds if eta_mode == 'predictive' and prediction
                       else baseline_eta)
                if flash_observer and moving_count >= 2:
                    flash_observer.arm()
                if event_callback:
                    event_callback({'type': 'telemetry', 'distance': distance, 'eta': eta,
                                    'speed': smoothed_speed, 'moving': moving_count,
                                    'baseline_eta': baseline_eta,
                                    'experimental_eta': prediction.seconds if prediction else None})
                if now - last_eta_comparison >= 6 and baseline_eta is not None:
                    experimental = f'{prediction.seconds:.1f}s / {prediction.phase}' if prediction else 'not confident'
                    active_model = 'PREDICTIVE' if eta_mode == 'predictive' and prediction else 'BASELINE'
                    print(f'ETA MODEL COMPARISON: baseline {baseline_eta:.1f}s '
                          f'| predictive {experimental} | AUDIO uses {active_model}', flush=True)
                    last_eta_comparison = now

                if now - last_status > 1.5:
                    eta_text = f'{eta:.1f}s' if eta is not None else 'not calibrated'
                    rate_text = f'{smoothed_speed:,.0f} km/s' if smoothed_speed is not None else 'learning'
                    print(f'  HUD {raw:12} | {distance:,.0f} km | ETA {eta_text} | rate {rate_text} | moving={moving_count}')
                    last_status = now

                if (not triggered and moving_count >= 2 and eta is not None
                        and 0.3 < eta <= impact_marker):
                    triggered = True  # Only the HUD disappearing can rearm playback.
                    trigger_eta = eta
                    impact_due_at = now + eta
                    if args.dry_run:
                        print(f'>>> TEST TRIGGER: ETA {eta:.1f}s, impact at {impact_marker:.1f}s')
                    elif not controls.music_enabled:
                        print('>>> MUSIC SKIPPED: F9 has disabled music for this jump.')
                    else:
                        # If detection happens late, seek forward into the intro
                        # so the selected musical hit still lines up with ETA.
                        song = jump_song or library.current
                        if song is None:
                            print('>>> MUSIC SKIPPED: no MP3 selected.')
                            time.sleep(OCR_INTERVAL_SECONDS)
                            continue
                        if song.name != loaded_song_name:
                            try:
                                player.music.load(str(song))
                                player.music.set_volume(controls.music_volume)
                                loaded_song_name = song.name
                            except Exception as exc:
                                print(f'>>> MUSIC LOAD ERROR: {song.name}: {exc}')
                                time.sleep(OCR_INTERVAL_SECONDS)
                                continue
                        seek = max(0.0, impact_marker - eta)
                        try:
                            player.music.play(start=seek, fade_ms=FADE_IN_MS)
                        except Exception:
                            player.music.play(fade_ms=FADE_IN_MS)
                            print('MP3 seeking not supported; starting from the beginning.')
                        if event_callback: event_callback({'type': 'state', 'state': 'MUSIC PLAYING'})
                        print(f'>>> MUSIC STARTED: {song.name} with {FADE_IN_MS/1000:.1f}s fade-in; target impact in {eta:.1f}s (seek={seek:.1f}s)')
                time.sleep(OCR_INTERVAL_SECONDS)
        except KeyboardInterrupt:
            print('\nStopped.')
        finally:
            controls.close()
            if flash_observer:
                flash_observer.close()


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('\nERROR:', exc)
        print('Please share this error with Serenity.')
        input('Press Enter to close...')
        sys.exit(1)


def _drain_gui_commands(q):
    if q is None:
        return []
    result = []
    while len(result) < 32:
        try:
            result.append(q.get_nowait())
        except Exception as exc:
            from queue import Empty
            if isinstance(exc, Empty):
                break
            raise
    return result
