"""Local-only optional UI click tones. Never use the warhorn mixer or cable."""
from pathlib import Path
import queue
import threading

def hover_color(bg, fg, active=None):
    if active:
        return active
    target = '#EFC17B' if fg.upper() == '#EFC17B' else '#76DCEB'
    rgb = [round(int(bg[i:i+2],16)*.66 + int(target[i:i+2],16)*.34) for i in (1,3,5)]
    return '#' + ''.join(f'{v:02x}' for v in rgb)

def local_output(sd):
    """Fail silent unless WASAPI default is an identifiable physical playback endpoint."""
    for api in sd.query_hostapis():
        if api['name'] != 'Windows WASAPI':
            continue
        idx = api['default_output_device']
        if idx < 0:
            return None
        d = sd.query_devices(idx)
        name = d['name'].casefold()
        if any(x in name for x in ('cable','virtual','streaming','voicemeeter','loopback','remote','vb-audio','sonar','broadcast')):
            return None
        if d['max_output_channels'] and any(x in name for x in ('headphone','headset','speaker','audio','monitor')):
            return idx
    return None

def render_ui_sound(rate, confirm=False):
    """Original cockpit control sound: mechanical transient, FM chirps, resonant tail."""
    import numpy as np
    duration = .235 if confirm else .128
    t = np.arange(round(rate*duration), dtype=np.float64)/rate
    rng = np.random.default_rng(2416 if confirm else 1416)
    def burst(start, attack, decay, f0, f1, sweep, fm=0., mod=1.7):
        x = np.maximum(t-start, 0)
        # Integrated exponential frequency sweep for continuous phase.
        phase = 2*np.pi*(f1*x+(f0-f1)*sweep*(-np.expm1(-x/sweep)))
        env = np.minimum(x/attack,1)*np.exp(-x/decay)*(t>=start)
        return np.sin(phase + fm*np.sin(2*np.pi*f0*mod*x))*env
    noise = rng.standard_normal(t.size)
    high = np.concatenate(([0.],np.diff(noise)))
    high /= max(np.max(np.abs(high)),1e-9)
    mechanical = high*np.minimum(t/.0007,1)*np.exp(-t/.004)
    body = burst(0,.0008,.013,380,155,.009,.22)
    metallic = burst(.002,.001,.016,2300,1150,.008,.85,1.41)
    if confirm:
        # Two offset harmonic acknowledgements; short and purposeful, not a melody.
        chirp = .47*burst(.020,.003,.035,560,820,.019,.55) + .31*burst(.070,.004,.042,870,1180,.019,.42)
        resonant = .12*burst(.073,.006,.042,1560,1430,.027,.24)
        tail = .13*burst(.014,.003,.053,235,190,.025,.3)
    else:
        chirp = .46*burst(.011,.0018,.020,1770,945,.012,.67)
        resonant = .21*burst(.027,.0015,.018,1150,1440,.010,.32)
        tail = .09*burst(.033,.003,.025,610,470,.016,.17)
    signal = .34*mechanical+.28*body+.34*metallic+chirp+resonant+tail
    # Slightly saturated tactile attack, quiet end with no discontinuity.
    signal = np.tanh(signal*1.2)
    signal *= np.minimum((duration-t)/.010,1)
    peak = max(float(np.max(np.abs(signal))), 1e-9)
    return (signal/peak*(.25 if confirm else .22)).astype('float32')


SOUND_FILES = {'click':'click.wav','start':'start.wav','stop':'stop.wav'}

def action_name(action):
    if action is True:
        return 'start'
    return action if isinstance(action,str) and action in SOUND_FILES else 'click'

def load_ui_sound(folder, rate, action, fallback_folder=None):
    """Read the exact user-provided file from persistent storage, or use stock sound."""
    import numpy as np
    import soundfile as sf
    name = action_name(action)
    path = Path(folder) / SOUND_FILES[name] if folder is not None else None
    if path is not None and not path.is_file():
        for ext in ('.mp3', '.ogg', '.flac'):
            candidate = path.with_suffix(ext)
            if candidate.is_file():
                path = candidate
                break
    if path is not None and path.is_file():
        try:
            info = sf.info(str(path))
            if not 0 < info.duration <= 10 or info.channels not in (1,2):
                raise ValueError('Unexpected interface audio duration or channel count')
            samples, source_rate = sf.read(str(path), dtype='float32', always_2d=True)
            if not np.isfinite(samples).all():
                raise ValueError('Invalid audio samples')
            if source_rate != rate:
                x = np.arange(round(len(samples)*rate/source_rate))*source_rate/rate
                samples = np.column_stack([np.interp(x,np.arange(len(samples)),ch) for ch in samples.T])
            if samples.shape[1] == 1:
                samples = np.repeat(samples,2,axis=1)
            return np.clip(samples,-1,1).astype('float32')
        except (OSError, RuntimeError, ValueError):
            pass
    if fallback_folder is not None and Path(fallback_folder) != Path(folder or '.'):
        return load_ui_sound(fallback_folder, rate, action)
    fallback = render_ui_sound(rate, name != 'click')
    return np.repeat(fallback[:,None],2,axis=1)

class InterfaceSounds:
    def __init__(self, folder=None, fallback_folder=None):
        self.fallback_folder = fallback_folder
        self.folder = Path(folder) if folder is not None else None
        self.jobs = queue.Queue(maxsize=1)
        self.worker = None
        self._sounds = {}

    def play(self, volume, confirm=False):
        if not volume:
            return
        action = action_name(confirm)
        job = (max(0.,min(1.,volume)), action)
        # Keep the most recent action rather than queueing obsolete button sounds.
        try:
            self.jobs.put_nowait(job)
        except queue.Full:
            try:
                self.jobs.get_nowait()
            except queue.Empty:
                pass
            try:
                self.jobs.put_nowait(job)
            except queue.Full:
                pass
        if self.worker is None:
            self.worker = threading.Thread(target=self._run, daemon=True)
            self.worker.start()

    def _run(self):
        while True:
            volume, action = self.jobs.get()
            try:
                import sounddevice as sd
                idx = local_output(sd)
                if idx is None:
                    continue
                dev = sd.query_devices(idx)
                rate = int(dev['default_samplerate'])
                key = (rate, action)
                if key not in self._sounds:
                    self._sounds[key] = load_ui_sound(self.folder, rate, action, self.fallback_folder)
                wave = self._sounds[key]*volume
                channels = 2 if dev['max_output_channels'] >= 2 else 1
                if channels == 1:
                    wave = wave.mean(axis=1,keepdims=True)
                with sd.OutputStream(device=idx,samplerate=rate,channels=channels,dtype='float32') as stream:
                    for start in range(0,len(wave),max(1,rate//50)):
                        if not self.jobs.empty():
                            break
                        stream.write(wave[start:start+max(1,rate//50)])
            except Exception:
                pass  # Cosmetic audio must never interrupt application controls.
