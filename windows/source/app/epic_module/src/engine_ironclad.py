"""Operation Epic Arrival v9 - optional popup plus tunable multi-song Star Citizen quantum-exit music sync.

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
SONG_SETTINGS_FILE = BASE_FOLDER / 'song_settings_ironclad.json'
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

# Distance text at native 2560 x 1080 is approximately x=1245:1315,
# y=591:611. Values below scale with display resolution.
HUD_RECT_FRACTION = (1245 / 2560, 591 / 1080, 1315 / 2560, 611 / 1080)

# A fast, large decrease in distance indicates active quantum travel, rather
# than a marker that remains visible while the ship is parked or cruising.
MIN_QUANTUM_RATE_KM_S = 250.0
MAX_SANE_QUANTUM_RATE_KM_S = 1_000_000.0  # OCR plausibility ceiling, not a physical light-speed limit; observed trip exceeded 580,000 km/s.
OCR_INTERVAL_SECONDS = 0.30
MISSING_RESET_SECONDS = 2.5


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
    """Temporary, optional track-name popup. Tk UI lives on its own thread.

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
        if not self.enabled:
            return
        self._messages.put(('show', 'MUSIC ON' if enabled else 'MUSIC OFF',
                            'Automatic arrivals armed' if enabled else 'Automatic arrivals disabled'))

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
                        accent = '#66dfaa' if heading == 'MUSIC ON' else ('#edbc7a' if heading == 'MUSIC OFF' else '#74c7e1')
                        bar.configure(bg=accent)
                        label.configure(fg=accent)
                        label.configure(text='OPERATION EPIC ARRIVAL  |  ' + heading)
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


_last_idle_fallback_at = 0.0


def ocr_distance(image: Image.Image, *, tracking: bool = False) -> tuple[float, str] | None:
    """Read the tiny distance line; throttle expensive fallback only while idle."""
    global _last_idle_fallback_at

    # EXPERIMENTAL v1.4.3: RapidOCR PRIMARY, Tesseract FALLBACK.
    # Keep original working Tesseract logic intact beneath this block.
    try:
        from rapidocr_experimental import read as rapid_read
        rapid_result = rapid_read(image)
        if rapid_result is not None:
            return rapid_result
    except Exception:
        pass
    # Best-effort backup OCR operates on a daemon thread, never blocking the cue loop.
    from ocr_async_fallback import read as fallback_read
    return fallback_read(image, tracking=tracking)


def crop_hud(image: Image.Image) -> Image.Image:
    a, b, c, d = HUD_RECT_FRACTION
    return image.crop((
        round(image.width * a), round(image.height * b),
        round(image.width * c), round(image.height * d),
    ))




def main() -> None:
    parser = argparse.ArgumentParser(description='Star Citizen v9 adaptive quantum travel cinematic music sync (experimental).')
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
        cropped = crop_hud(im)
        hit = ocr_distance(cropped)
        print('Detected:', hit, 'ETA:', estimate_eta(hit[0]) if hit else None)
        cropped.resize((cropped.width * 8, cropped.height * 8)).save('hud_crop.png')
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

    print('Operation Epic Arrival v9 (EXPERIMENTAL adaptive ETA) - Ctrl+C to stop.')
    impact, delay = library.params()
    print(f'Selected song cue at {impact:.1f}s, extra delay {delay:+.1f}s; base correction {ETA_ADJUSTMENT_SECONDS:+.1f}s.')
    print('Stay in first-person cockpit view until the music starts. The musical impact point is provisional.')
    print('Press F9 ANYTIME to switch automatic music ON or OFF; music fades in over', FADE_IN_MS / 1000, 'seconds.')
    print('Shift+F9 = impact 1s LATER | Ctrl+F9 = impact 1s EARLIER (saved per song; NEXT jump).')
    print('F10 = select NEXT MP3 (for next music trigger). Add MP3s anytime; F10 refreshes list.')
    print('Alt+F10 = toggle the temporary track popup ON/OFF (saved; default ON).')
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

def hud_dropout_timeout(distance, moving, triggered):
    return 20.0 if not triggered and moving > 0 and distance is not None and distance > 1_260_000 else MISSING_RESET_SECONDS


class BaselineConfirmation:
    def __init__(self):
        self.reset()

    def reset(self):
        self.previous = None
        self.count = 0

    def add(self, distance, raw, now):
        if self.previous is None:
            self.count = 1
        else:
            d, r, t = self.previous
            kind, _ = distance_step(d, distance, now-t, r, raw)
            self.count = self.count + 1 if 0 < now-t <= 4 and kind != 'bad' else 1
        self.previous = (distance, raw, now)
        return self.count >= 3


def run_detector(args, player, hotkey, music_enabled: bool, library: SongLibrary, loaded_song_name: str | None, overlay: TrackOverlay | None = None, stop_event=None, gui_commands=None, event_callback=None) -> None:
    music_volume = max(0.0, min(1.0, float(getattr(args, 'music_volume', MUSIC_VOLUME))))
    baseline_confirmation = BaselineConfirmation()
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
    # Freeze the selected song and cue when a jump begins. F10 and timing
    # adjustments made mid-jump apply to the NEXT jump, not this one.
    jump_song = None
    jump_impact_marker = IMPACT_AT_SECONDS
    jump_extra_delay = 0.0
    with mss.MSS() as sct:
        if not 1 <= args.monitor < len(sct.monitors):
            raise RuntimeError(f'Monitor {args.monitor} not available. Choose 1-{len(sct.monitors)-1}.')
        m = sct.monitors[args.monitor]
        print('Monitoring display', args.monitor, m['width'], 'x', m['height'])
        x0, y0, x1, y1 = HUD_RECT_FRACTION
        region = {
            'left': m['left'] + round(m['width'] * x0),
            'top': m['top'] + round(m['height'] * y0),
            'width': round(m['width'] * (x1 - x0)),
            'height': round(m['height'] * (y1 - y0)),
        }
        print('HUD text capture region:', region)
        try:
            while stop_event is None or not stop_event.is_set():
                if hotkey is not None or gui_commands is not None:
                    actions = (hotkey.drain() if hotkey is not None else []) + _drain_gui_commands(gui_commands)
                    for action in actions:
                        if isinstance(action, tuple) and len(action) == 2 and action[0] == 'music_volume':
                            music_volume = max(0.0, min(1.0, float(action[1])))
                            if player is not None:
                                player.music.set_volume(music_volume)
                            continue
                        if action == 'toggle':
                            music_enabled = not music_enabled
                            if not music_enabled and player is not None and player.music.get_busy():
                                player.music.fadeout(FADE_OUT_MS)
                            print('>>> F9: automatic soundtrack', 'ON (next jump)' if music_enabled else 'OFF', flush=True)
                            if event_callback: event_callback({'type': 'music', 'enabled': music_enabled})
                            if overlay: overlay.show_music_status(music_enabled)
                        elif isinstance(action, str) and action.startswith('select_song:'):
                            requested = action[len('select_song:'):]
                            library.rescan()
                            if requested in [track.name for track in library.tracks]:
                                library.selected_name = requested
                                library.save()
                                print('>>> GUI: selected track', requested, '(next jump)', flush=True)
                                if overlay:
                                    overlay.show_track(library)
                                if event_callback:
                                    event_callback({'type': 'song', 'name': requested})
                            else:
                                print('>>> GUI: selected MP3 not found:', requested, flush=True)
                        elif action == 'next_song':
                            song = library.next_song()
                            if event_callback: event_callback({'type': 'song', 'name': song.name if song else ''})
                            if song is not None:
                                impact, delay = library.params()
                                print(f'>>> F10: NEXT TRACK selected {song.name} '
                                      f'(cue {impact:.1f}s, extra delay {delay:+.1f}s). '
                                      'Used on the next jump (current jump stays locked).', flush=True)
                            else:
                                print('>>> F10: no MP3s found in this folder.', flush=True)
                            if overlay:
                                overlay.show_track(library)
                        elif action == 'toggle_overlay':
                            if overlay:
                                overlay_state = overlay.toggle()
                                if event_callback: event_callback({'type': 'overlay', 'enabled': overlay_state})
                                print('>>> Alt+F10: track popup', 'ON' if overlay_state else 'OFF', flush=True)
                        elif action == 'reset_tracking':
                            baseline_confirmation.reset()
                            last_distance = None
                            last_seen = 0.0
                            moving_count = invalid_streak = 0
                            triggered = False
                            impact_due_at = trigger_eta = None
                            smoothed_speed = None
                            jump_song = None
                            jump_impact_marker = IMPACT_AT_SECONDS
                            jump_extra_delay = 0.0
                            print('>>> HUD TRACKING RESET (music timing unchanged).', flush=True)
                            if event_callback: event_callback({'type': 'state', 'state': 'READY'})
                        else:
                            delay = library.tune(1 if action == 'later' else -1)
                            if delay is None:
                                print('>>> TIMING: no MP3 selected.', flush=True)
                            else:
                                if event_callback: event_callback({'type': 'tuning', 'delay': delay})
                                print(f'>>> TIMING SAVED: {library.selected_name} '
                                      f'extra delay {delay:+.1f}s (NEXT jump)', flush=True)
                now = time.monotonic()
                shot = sct.grab(region)
                im = Image.frombytes('RGB', shot.size, shot.rgb)
                detected = ocr_distance(im, tracking=(moving_count > 0 or jump_song is not None))
                if event_callback: event_callback({'type': 'scan_heartbeat'})
                if detected is None:
                    if last_seen and now - last_seen >= hud_dropout_timeout(last_distance, moving_count, triggered):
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
                        baseline_confirmation.reset()
                        if not triggered and event_callback:
                            event_callback({'type': 'state', 'state': 'SEARCHING HUD'})
                        triggered = False
                        impact_due_at = None
                        trigger_eta = None
                        moving_count = 0
                        invalid_streak = 0
                        smoothed_speed = None
                        last_distance = None
                        last_seen = 0
                        jump_song = None
                        jump_impact_marker = IMPACT_AT_SECONDS
                        jump_extra_delay = 0.0
                    time.sleep(OCR_INTERVAL_SECONDS)
                    continue

                distance, raw = detected
                speed = 0.0
                if last_distance is not None and last_seen:
                    dt = now - last_seen
                    step, speed = distance_step(last_distance, distance, dt, last_raw, raw)
                    # A single OCR error can make distance jump dramatically.
                    # Ignore impossible jumps rather than rearming the music.
                    if step == 'bad':
                        invalid_streak += 1
                        # OCR can initially misread a Gm marker as Mm.
                        # Recover if a run of readings contradicts that bad baseline;
                        # NEVER rearm once a music trigger has occurred.
                        confirmed = baseline_confirmation.add(distance, raw, now)
                        if not triggered and moving_count == 0 and jump_song is None and confirmed and now - last_seen > 1.5:
                            print('OCR acquisition baseline replaced after 3 consistent readings.')
                            last_distance, last_seen, last_raw = distance, now, raw
                            invalid_streak = 0
                            smoothed_speed = None
                            baseline_confirmation.reset()
                        elif not triggered and now - last_seen > 20:
                            # A bounded hold avoids retaining a stale target forever.
                            print('OCR tracking expired after 20s without a credible reading; reacquiring.')
                            last_distance, last_seen = None, 0.0
                            moving_count = invalid_streak = 0
                            smoothed_speed = None
                            jump_song = None
                            baseline_confirmation.reset()
                            if event_callback:
                                event_callback({'type': 'state', 'state': 'SEARCHING HUD'})
                        elif invalid_streak == 1:
                            print(f'OCR suspect reading ignored: {raw!r}; retaining {last_distance:,.0f} km.')
                        time.sleep(OCR_INTERVAL_SECONDS)
                        continue
                    baseline_confirmation.reset()
                    if MIN_QUANTUM_RATE_KM_S <= speed <= MAX_SANE_QUANTUM_RATE_KM_S:
                        smoothed_speed = speed if smoothed_speed is None else (0.7 * smoothed_speed + 0.3 * speed)
                        moving_count = min(moving_count + 1, 10)
                    elif speed < MIN_QUANTUM_RATE_KM_S:
                        if dt < 2.5 and moving_count > 0 and distance == last_distance:
                            # Retain the timestamp of the last distance change.
                            # The next step then measures speed over the whole interval.
                            if event_callback:
                                event_callback({'type': 'telemetry', 'distance': distance,
                                                'eta': estimate_eta(distance, jump_extra_delay, smoothed_speed),
                                                'speed': smoothed_speed, 'moving': moving_count})
                            time.sleep(OCR_INTERVAL_SECONDS)
                            continue
                        moving_count = max(moving_count - 1, 0)
                if last_distance is None:
                    if not baseline_confirmation.add(distance, raw, now):
                        time.sleep(OCR_INTERVAL_SECONDS)
                        continue
                    baseline_confirmation.reset()
                last_distance, last_seen, last_raw = distance, now, raw
                invalid_streak = 0
                if moving_count >= 1 and jump_song is None:
                    jump_song = library.current
                    jump_impact_marker, jump_extra_delay = library.params()
                    if jump_song is not None:
                        if event_callback: event_callback({'type': 'state', 'state': 'TRACK LOCKED'})
                        print('>>> QUANTUM TRACK LOCKED:', jump_song.name,
                              f'(cue {jump_impact_marker:.1f}s; extra delay {jump_extra_delay:+.1f}s)',
                              flush=True)
                impact_marker = jump_impact_marker if jump_song is not None else library.params()[0]
                extra_delay = jump_extra_delay if jump_song is not None else library.params()[1]
                eta = estimate_eta(distance, extra_delay, smoothed_speed)
                if event_callback: event_callback({'type': 'telemetry', 'distance': distance, 'eta': eta, 'speed': smoothed_speed, 'moving': moving_count})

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
                    elif not music_enabled:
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
                                player.music.set_volume(music_volume)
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
