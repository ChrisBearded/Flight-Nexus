"""Opt-in soundtrack mirror. Only the selected Discord cable receives music.
No changes to game detection, pygame playback, or Windows default devices."""
from collections import deque
from pathlib import Path
import math
import threading
import time
from warhorn_broadcast import IndependentBroadcast, normalize_broadcast_settings, _libraries

def normalize_discord_settings(raw):
    cfg = normalize_broadcast_settings(raw)
    raw = raw if isinstance(raw, dict) else {}
    cfg['auto_ptt'] = False
    cfg['warhorn_enabled'] = raw.get('warhorn_enabled', True) is True
    cfg['soundtrack_enabled'] = raw.get('soundtrack_enabled') is True
    try:
        v = float(raw.get('soundtrack_volume', .4))
        cfg['soundtrack_volume'] = max(0., min(1., v)) if math.isfinite(v) else .4
    except (TypeError, ValueError, OverflowError):
        cfg['soundtrack_volume'] = .4
    return cfg

class DiscordBroadcast(IndependentBroadcast):
    CHUNK = 4096
    MAX_CHUNKS = 8
    def __init__(self, report=None):
        super().__init__()
        self._music_generation = 0
        self._music_queue = deque()
        self._music_clock = None
        self._music_seek = 0
        self._music_pos = 0
        self._music_end = None
        self._music_fade_in = 0
        self._music_fade_out = None
        self._music_cfg = normalize_discord_settings({})
        self._report = report or (lambda message: None)

    def start(self, settings):
        cfg = normalize_discord_settings(settings)
        self.stop_music()
        self._music_cfg = cfg
        super().start(cfg)

    def play(self, path, loop=False):
        if self._music_cfg['warhorn_enabled']:
            super().play(path, loop)

    def stop_music(self):
        with self._lock:
            self._music_generation += 1
            self._music_queue.clear()
            self._music_clock = None
            self._music_end = None
            self._music_fade_out = None

    def close(self):
        self.stop_music()
        super().close()

    def start_music(self, path, seek=0., fade_ms=0, started=None):
        self.stop_music()
        if not self.active or not self._music_cfg['soundtrack_enabled']:
            return
        if not path:
            return
        with self._lock:
            generation = self._music_generation
            self._music_clock = time.monotonic() if started is None else started
            self._music_seek = max(0, round(float(seek)*self.RATE))
            self._music_pos = self._music_seek
            self._music_fade_in = max(0, round(float(fade_ms)*self.RATE/1000))
        threading.Thread(target=self._decode, args=(generation,Path(path)),
                         daemon=True, name='nexus-discord-music').start()

    def fade_music(self, ms):
        with self._lock:
            if self._music_clock is not None:
                length = max(0, round(float(ms)*self.RATE/1000))
                self._music_fade_out = (self._music_pos, length)

    def _decode(self, generation, path):
        try:
            np, _, sf = _libraries()
            with sf.SoundFile(str(path)) as src:
                rate = src.samplerate
                total = int(src.frames*self.RATE/rate)
                with self._lock:
                    if generation != self._music_generation: return
                    cursor = self._music_seek
                    self._music_end = total
                while cursor < total:
                    with self._lock:
                        if generation != self._music_generation or self._music_clock is None: return
                        cursor = max(cursor, self._music_pos)
                        full = len(self._music_queue) >= self.MAX_CHUNKS
                    if cursor >= total: break
                    if full:
                        time.sleep(.008)
                        continue
                    n = min(self.CHUNK,total-cursor)
                    indexes = (cursor+np.arange(n,dtype=np.float64))*rate/self.RATE
                    first = int(indexes[0]); last = min(src.frames,int(indexes[-1])+2)
                    src.seek(first)
                    data = src.read(last-first,dtype='float32',always_2d=True)
                    if not len(data): break
                    mono = np.mean(data,axis=1,dtype=np.float32)
                    out = np.interp(indexes-first,np.arange(len(mono)),mono).astype(np.float32)
                    with self._lock:
                        if generation != self._music_generation or self._music_clock is None: return
                        self._music_queue.append((cursor,out))
                    cursor += n
        except Exception as exc:
            with self._lock:
                if generation != self._music_generation: return
                self.stop_music()
            self._report('DISCORD SOUNDTRACK: decoder unavailable: '+str(exc))

    def _mix_extra(self, mono, frames, np):
        # Called inside the existing audio callback lock. No disk I/O here.
        if self._music_clock is None: return
        elapsed = max(0.,time.monotonic()-self._music_clock)
        position = max(self._music_pos,self._music_seek+round(elapsed*self.RATE))
        end = position+frames
        while self._music_queue and self._music_queue[0][0]+len(self._music_queue[0][1]) <= position:
            self._music_queue.popleft()
        gain = self._music_cfg['soundtrack_volume']
        for first, data in self._music_queue:
            if first >= end: break
            a=max(first,position); b=min(first+len(data),end)
            if b<=a: continue
            envelope=gain
            idx=np.arange(a,b,dtype=np.float32)
            if self._music_fade_in:
                envelope=envelope*np.clip((idx-self._music_seek)/self._music_fade_in,0.,1.)
            if self._music_fade_out is not None:
                fade_start, length=self._music_fade_out
                envelope=envelope*np.clip(1.-(idx-fade_start)/max(1,length),0.,1.)
            mono[a-position:b-position] += data[a-first:b-first]*envelope
        self._music_pos=end
        if ((self._music_end is not None and end>=self._music_end) or
            (self._music_fade_out is not None and end>=sum(self._music_fade_out))):
            self.stop_music()

class MusicMirror:
    """Forward actual successful pygame operations; mirror failures cannot alter local playback."""
    def __init__(self, music, route, report):
        self.local=music
        self.route=route
        self.report=report
        self.path=None
    def _mirror(self, fn, *args):
        try: fn(*args)
        except Exception as exc: self.report('DISCORD SOUNDTRACK: '+str(exc))
    def load(self, filename, *args, **kwargs):
        result=self.local.load(filename,*args,**kwargs)
        self.path=filename
        self._mirror(self.route.stop_music)
        return result
    def play(self, *args, **kwargs):
        result=self.local.play(*args,**kwargs)
        started=time.monotonic()
        seek=kwargs.get('start',args[1] if len(args)>1 else 0.)
        fade=kwargs.get('fade_ms',args[2] if len(args)>2 else 0)
        self._mirror(self.route.start_music,self.path,seek,fade,started)
        return result
    def stop(self):
        self._mirror(self.route.stop_music)
        return self.local.stop()
    def fadeout(self, ms):
        self._mirror(self.route.fade_music,ms)
        try: return self.local.fadeout(ms)
        finally: self._mirror(self.route.stop_music)
    def __getattr__(self,name):
        return getattr(self.local,name)

class MixerMirror:
    def __init__(self, mixer, route, report):
        self.local=mixer
        self.music=MusicMirror(mixer.music,route,report)
    def __getattr__(self,name):
        return getattr(self.local,name)
