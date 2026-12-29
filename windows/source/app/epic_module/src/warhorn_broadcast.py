"""Optional local-device audio mixer for Serenity's VOIP Warhorn.

This module ONLY writes audio to a user-selected Windows playback device.
It does not interact with the game, send keystrokes, change Windows defaults,
or guarantee any particular game's VOIP behavior. Keep a virtual audio cable
configured separately as the game's microphone input.
"""
from __future__ import annotations

from collections import deque
from pathlib import Path
import threading
import re

DEFAULT_BROADCAST = {
    'enabled': False,
    'output_device': '',
    'microphone_device': '',
    'microphone_passthrough': False,
    'horn_volume': 0.75,
    'microphone_volume': 0.85,
    'auto_ptt': False,
}


def normalize_broadcast_settings(raw: object) -> dict:
    values = raw if isinstance(raw, dict) else {}
    result = dict(DEFAULT_BROADCAST)
    for k in ('output_device', 'microphone_device'):
        if isinstance(values.get(k), str):
            result[k] = values[k].strip()[:250]
    result['enabled'] = values.get('enabled') is True
    result['microphone_passthrough'] = values.get('microphone_passthrough') is True
    result['auto_ptt'] = values.get('auto_ptt') is True
    for key in ('horn_volume', 'microphone_volume'):
        try:
            val = float(values.get(key, result[key]))
            if val == val and abs(val) < 100:
                result[key] = max(0., min(1., val))
        except (ValueError, TypeError, OverflowError):
            pass
    return result


def _libraries():
    try:
        import numpy as np
        import sounddevice as sd
        import soundfile as sf
        return np, sd, sf
    except ImportError as exc:
        raise RuntimeError('Proximity broadcast requires sounddevice, soundfile and numpy. Rebuild the app with the updated requirements.') from exc


def available_devices(kind: str) -> list[str]:
    """Return named devices for UI choice. Nothing is routed automatically."""
    if kind not in ('input', 'output'):
        raise ValueError('Unknown audio device type')
    _, sd, _ = _libraries()
    devices = sd.query_devices()
    channel_key = 'max_input_channels' if kind == 'input' else 'max_output_channels'
    return [f'{i}: {d["name"]}' for i, d in enumerate(devices) if d[channel_key] > 0]


def resolve_device(value: str, kind: str, sd) -> int:
    if kind not in ('input', 'output'):
        raise ValueError('Unknown audio device type')
    if not value:
        raise ValueError('Select a ' + kind + ' audio device first.')
    devices = sd.query_devices()
    channel_key = 'max_input_channels' if kind == 'input' else 'max_output_channels'
    m = re.fullmatch(r'(\d+): (.+)', value)
    if not m:
        raise ValueError('Select a device from the list (do not type its name).')
    idx, name = int(m.group(1)), m.group(2)
    if idx < len(devices) and devices[idx]['name'] == name and devices[idx][channel_key] > 0:
        return idx
    # Windows/PortAudio device indices change across restarts and driver updates.
    # The same endpoint can appear under multiple host APIs; prefer its WASAPI
    # identity if the saved number is now stale, rather than failing as ambiguous.
    found = [i for i, d in enumerate(devices) if d['name'] == name and d[channel_key] > 0]
    if len(found) == 1:
        return found[0]
    wasapi = [i for i in found
              if sd.query_hostapis(devices[i]['hostapi'])['name'] == 'Windows WASAPI']
    if len(wasapi) == 1:
        return wasapi[0]
    raise ValueError('Device no longer available or ambiguous. Reopen the device picker.')


def _sound_mono_resampled(path: Path, sample_rate: int, np, sf):
    samples, native_rate = sf.read(str(path), dtype='float32', always_2d=True)
    if samples.size == 0 or native_rate <= 0:
        raise ValueError('The selected sound effect has no usable audio.')
    if samples.shape[0] > native_rate * 600:
        raise ValueError('Effects longer than ten minutes are not supported in broadcast mode.')
    mono = np.mean(samples, axis=1, dtype=np.float32)
    if native_rate != sample_rate:
        # Linear resampling is sufficient for this optional VOIP sound effect;
        # avoids requiring FFmpeg or large extra DSP dependencies.
        new_length = max(1, round(len(mono) * sample_rate / native_rate))
        x_old = np.arange(len(mono), dtype=np.float64)
        x_new = np.arange(new_length, dtype=np.float64) * native_rate / sample_rate
        mono = np.interp(x_new, x_old, mono).astype(np.float32)
    return np.clip(mono, -1., 1.)


class WarhornBroadcast:
    """Mix user microphone and warhorn to a selected virtual playback device.

    Separate PortAudio device from pygame's normal local SFX / music mixer.
    The microphone is NEVER opened unless the user explicitly enables passthrough.
    No game input or game-VOIP configuration is altered.
    """

    RATE = 48000
    BLOCK = 1024

    def __init__(self):
        self._lock = threading.RLock()
        self._input = None
        self._output = None
        self._sound = None
        self._pos = 0
        self._loop = False
        self._cfg = dict(DEFAULT_BROADCAST)
        self._mic_fifo = deque()
        self._mic_offset = 0
        self._mic_samples = 0
        self._np = None
        self._last_error = ''

    @property
    def active(self) -> bool:
        with self._lock:
            return self._output is not None

    @property
    def last_error(self) -> str:
        return self._last_error

    def start(self, settings: dict):
        cfg = normalize_broadcast_settings(settings)
        self.close()
        if not cfg['enabled']:
            self._cfg = cfg
            return
        np, sd, _ = _libraries()
        output = resolve_device(cfg['output_device'], 'output', sd)
        microphone = (resolve_device(cfg['microphone_device'], 'input', sd)
                      if cfg['microphone_passthrough'] else None)
        self._np = np
        self._cfg = cfg
        self._last_error = ''
        try:
            device = sd.query_devices(output)
            channels = 2 if device['max_output_channels'] >= 2 else 1
            sd.check_output_settings(device=output, channels=channels,
                                     samplerate=self.RATE, dtype='float32')
            self._output = sd.OutputStream(device=output, channels=channels,
                                            samplerate=self.RATE, blocksize=self.BLOCK,
                                            dtype='float32', callback=self._output_callback)
            self._output.start()
            if microphone is not None:
                sd.check_input_settings(device=microphone, channels=1,
                                        samplerate=self.RATE, dtype='float32')
                self._input = sd.InputStream(device=microphone, channels=1,
                                             samplerate=self.RATE, blocksize=self.BLOCK,
                                             dtype='float32', callback=self._input_callback)
                self._input.start()
        except Exception as exc:
            self._last_error = str(exc)
            self.close()
            raise RuntimeError('Could not open the selected audio devices: ' + str(exc)) from exc

    def _input_callback(self, indata, frames, time_info, status):
        try:
            block = indata[:, 0].copy()
            with self._lock:
                self._mic_fifo.append(block)
                self._mic_samples += len(block)
                # Bounded latency. Never let old mic data accumulate over dropouts.
                while self._mic_samples > self.RATE // 4 and self._mic_fifo:
                    old = self._mic_fifo.popleft()
                    consumed = self._mic_offset
                    self._mic_offset = 0
                    self._mic_samples -= len(old) - consumed
        except Exception:
            pass

    def _output_callback(self, outdata, frames, time_info, status):
        np = self._np
        outdata.fill(0)
        try:
            with self._lock:
                mono = np.zeros(frames, dtype=np.float32)
                # Microphone stays routed independently of horn playback.
                if self._cfg['microphone_passthrough']:
                    offset = 0
                    while offset < frames and self._mic_fifo:
                        first = self._mic_fifo[0]
                        n = min(frames - offset, len(first) - self._mic_offset)
                        mono[offset:offset+n] += first[self._mic_offset:self._mic_offset+n] * self._cfg['microphone_volume']
                        offset += n
                        self._mic_offset += n
                        self._mic_samples -= n
                        if self._mic_offset == len(first):
                            self._mic_fifo.popleft()
                            self._mic_offset = 0
                if self._sound is not None:
                    dst = 0
                    while dst < frames and self._sound is not None:
                        remaining = len(self._sound) - self._pos
                        if remaining <= 0:
                            if self._loop:
                                self._pos = 0
                                continue
                            self._sound = None
                            break
                        n = min(frames - dst, remaining)
                        mono[dst:dst+n] += self._sound[self._pos:self._pos+n] * self._cfg['horn_volume']
                        self._pos += n
                        dst += n
                        if self._pos >= len(self._sound) and not self._loop:
                            self._sound = None
                self._mix_extra(mono, frames, np)
                np.clip(mono, -0.95, 0.95, out=mono)
                outdata[:] = mono[:, None]
        except Exception:
            outdata.fill(0)

    def _mix_extra(self, mono, frames, np):
        pass

    def play(self, path: Path, loop: bool = False) -> None:
        if not self.active:
            return
        np, _, sf = _libraries()
        samples = _sound_mono_resampled(Path(path), self.RATE, np, sf)
        with self._lock:
            self._sound = samples
            self._pos = 0
            self._loop = bool(loop)

    def stop_sound(self):
        with self._lock:
            self._sound = None
            self._pos = 0

    def close(self):
        # Stop streams outside the callback's state lock to avoid deadlocks.
        inp, out = self._input, self._output
        self._input, self._output = None, None
        for stream in (inp, out):
            if stream is not None:
                try:
                    stream.stop()
                    stream.close()
                except Exception:
                    pass
        with self._lock:
            self._sound = None
            self._mic_fifo.clear()
            self._mic_samples = 0
            self._mic_offset = 0
            self._np = None

class IndependentBroadcast(WarhornBroadcast):
    def __init__(self):
        super().__init__()
        self.peer = None

    def start(self, settings):
        cfg = normalize_broadcast_settings(settings)
        if cfg['enabled'] and self.peer is not None and self.peer.active:
            def endpoint(value):
                return value.split(': ', 1)[-1].strip().casefold()
            if endpoint(cfg['output_device']) == endpoint(self.peer._cfg['output_device']):
                raise ValueError('Use different virtual cables for simultaneous game and Discord broadcasts, or turn off the other route.')
        super().start(cfg)
