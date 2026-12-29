"""Offline, command-only microphone recognition. No microphone audio is saved or sent anywhere."""
from __future__ import annotations

import json
import math
import time
from array import array
import queue
import struct
import threading


def _rates_for_device(sd, device_index):
    """Try both Vosk-friendly 16k and the device's native rate (often 48k)."""
    details = sd.query_devices(device_index, 'input')
    if not details['max_input_channels']:
        raise RuntimeError('Selected device has no microphone/input channels.')
    native = int(details['default_samplerate'])
    rates = list(dict.fromkeys([16000, native, 48000, 44100]))
    return details, rates


def open_input(sd, device_index, callback=None):
    """Return an opened (not yet started) mono 16-bit input stream and its sample rate."""
    details, rates = _rates_for_device(sd, device_index)
    errors = []
    for rate in rates:
        try:
            stream = sd.RawInputStream(
                samplerate=rate, blocksize=0, device=device_index,
                dtype='int16', channels=1, callback=callback)
            return stream, rate, details['name']
        except Exception as exc:
            errors.append(f'{rate} Hz: {exc}')
    raise RuntimeError(
        f"Cannot open microphone '{details['name']}'. "
        + ' | '.join(errors[:3])
        + '. Make sure Windows allows desktop apps to use the microphone, '
          'and close other applications that exclusively lock the device.'
    )


def test_microphone(device_index):
    """Test opening/reading an input device without keeping microphone audio."""
    import sounddevice as sd
    stream, rate, name = open_input(sd, device_index)
    with stream:
        data, overflow = stream.read(max(1024, int(rate * 0.35)))
    # Transient measurement only; no samples stored after function returns.
    payload = bytes(data)
    count = len(payload) // 2
    if count:
        values = struct.unpack('<' + str(count) + 'h', payload[:count * 2])
        peak = max(abs(v) for v in values)
    else:
        peak = 0
    signal = 'Some input signal detected.' if peak > 100 else 'Very little input signal detected; check mic mute/gain if commands are not recognized.'
    return f"Opened '{name}' at {rate} Hz. {signal}" + (' Input overflow reported.' if overflow else '')


def audio_levels(payload):
    """Calculate transient PCM levels in dBFS; never retain audio."""
    samples = array('h')
    samples.frombytes(payload[:len(payload)//2*2])
    if not samples:
        return -90.0, -90.0
    rms = math.sqrt(sum(v*v for v in samples) / len(samples)) / 32768
    peak = max(abs(v) for v in samples) / 32768
    return tuple(round(max(-90.0, 20*math.log10(max(x, 1e-9))), 1)
                 for x in (rms, peak))


def apply_mic_gain(payload, db):
    """Local PCM gain with saturation; zero gain leaves input untouched."""
    db=max(0.0,min(12.0,float(db)))
    if not db:return payload
    samples=array('h')
    samples.frombytes(payload[:len(payload)//2*2])
    factor=10**(db/20)
    return array('h',(max(-32768,min(32767,round(v*factor))) for v in samples)).tobytes()


def make_recognizer(factory, model, rate, phrases):
    """None selects model-wide vocabulary; a list preserves fixed grammar."""
    return factory(model, rate) if phrases is None else factory(model, rate, json.dumps(phrases))


class OfflineListener:
    def __init__(self, event_queue):
        self.events = event_queue
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.gain_db=0.0

    def start(self, model_dir: str, device_index: int | None, phrases: list[str] | None, pause_tolerance=None, mic_gain_db=0):
        if self.thread is not None and self.thread.is_alive():
            return False
        self.gain_db=mic_gain_db
        self.stop_event.clear()
        self.thread = threading.Thread(
            target=self._run, args=(model_dir, device_index, phrases, pause_tolerance, mic_gain_db),
            name='serenity-listener', daemon=True)
        self.thread.start()
        return True

    def start_sherpa(self,device,pause,gain,hotwords):
        if self.thread and self.thread.is_alive():return False
        from sherpa_bridge import run
        self.set_gain(gain);self.stop_event.clear()
        self.thread=threading.Thread(target=run,args=(self,device,pause,hotwords),daemon=True,name='sherpa-bridge')
        self.thread.start()
        return True

    def start_whisper(self,device,pause,gain,language,wake=None):
        if self.thread and self.thread.is_alive():return False
        from whisper_preview import run
        self.set_gain(gain);self.stop_event.clear()
        self.thread=threading.Thread(target=run,args=(self,device,pause,language,wake),daemon=True,name='whisper-preview')
        self.thread.start();return True

    def set_gain(self,db):
        self.gain_db=max(0.0,min(12.0,float(db)))

    def start_calibration(self,device_index,db):
        if self.thread is not None and self.thread.is_alive():return False
        self.set_gain(db)
        self.stop_event.clear()
        self.thread=threading.Thread(target=self._calibrate,args=(device_index,),name='serenity-calibration',daemon=True)
        self.thread.start()
        return True

    def _calibrate(self,device_index):
        try:
            import sounddevice as sd
            samples=queue.Queue(maxsize=60)
            def callback(indata,frames,timestamp,status):
                if not self.stop_event.is_set():
                    try:samples.put_nowait(bytes(indata))
                    except queue.Full:pass
            stream,rate,name=open_input(sd,device_index,callback)
            with stream:
                self.events.put(('status','CALIBRATING'))
                peak_window=-90.;next_meter=0.
                while not self.stop_event.is_set():
                    try:payload=samples.get(timeout=.15)
                    except queue.Empty:continue
                    rms,peak=audio_levels(apply_mic_gain(payload,self.gain_db))
                    peak_window=max(peak_window,peak)
                    now=time.monotonic()
                    if now>=next_meter:
                        self.events.put(('mic_level',(rms,peak_window)))
                        next_meter=now+.10;peak_window=-90.
            self.events.put(('status','MUTED'))
        except Exception as exc:
            if not self.stop_event.is_set():self.events.put(('listener_error',str(exc)))

    def stop(self):
        self.stop_event.set()

    def _run(self, model_dir: str, device_index: int | None, phrases: list[str], pause_tolerance=None, mic_gain_db=0):
        try:
            import sounddevice as sd
            from vosk import Model, KaldiRecognizer, SetLogLevel
            SetLogLevel(-1)
            self.events.put(('status', 'LOADING MODEL'))
            model = Model(model_dir)
            if self.stop_event.is_set():
                return
            self.events.put(('status', 'OPENING MIC'))
            samples: queue.Queue[bytes] = queue.Queue(maxsize=60)
            def callback(indata, frames, timestamp, status):
                if self.stop_event.is_set():
                    return
                try:
                    samples.put_nowait(bytes(indata))
                except queue.Full:
                    pass
            stream, rate, device_name = open_input(sd, device_index, callback)
            self.events.put(('log', f'Using microphone: {device_name} at {rate} Hz'))
            rec = make_recognizer(KaldiRecognizer, model, rate, phrases)
            if phrases is not None and hasattr(model, 'vosk_model_find_word'):
                words = set(' '.join(phrases).split()) - {'[unk]'}
                missing = sorted(w for w in words if model.vosk_model_find_word(w) < 0)
                if missing:
                    self.events.put(('log', 'VOCABULARY WARNING: model may not know: ' + ', '.join(missing)))
            rec.SetWords(True)
            from dynamic_chain import SpeechBuffer
            buffer=SpeechBuffer(pause_tolerance) if pause_tolerance is not None else None
            collecting=False
            with stream:
                self.events.put(('status', 'LISTENING'))
                previous_partial = ''
                next_meter = 0.0
                peak_window=-90.
                while not self.stop_event.is_set():
                    try:
                        payload = samples.get(timeout=0.15)
                    except queue.Empty:
                        continue
                    now = time.monotonic()
                    if buffer is not None:
                        rms,peak=audio_levels(payload)
                    payload = apply_mic_gain(payload,self.gain_db)
                    meter_rms,meter_peak=audio_levels(payload)
                    peak_window=max(peak_window,meter_peak)
                    if now >= next_meter:
                        self.events.put(('mic_level',(meter_rms,peak_window)))
                        next_meter=now+.10;peak_window=-90.
                    # Preserve the original listener path when chaining is disabled.
                    if rec.AcceptWaveform(payload):
                        result = json.loads(rec.Result())
                        phrase = result.get('text', '').strip()
                        previous_partial = ''
                        if phrase:
                            if buffer is None:
                                self.events.put(('heard', (phrase, result.get('result', []))))
                            else:
                                buffer.final(phrase,result.get('result', []),now)
                                if not collecting:
                                    collecting=True;self.events.put(('chain_collecting',True))
                    else:
                        phrase = json.loads(rec.PartialResult()).get('partial', '').strip()
                        if phrase and phrase != previous_partial:
                            previous_partial = phrase
                            self.events.put(('partial', phrase))
                            if buffer is not None:
                                buffer.activity(now)
                                if not collecting:
                                    collecting=True;self.events.put(('chain_collecting',True))
                    if buffer is not None:
                        # Signal activity extends a started utterance even if a
                        # partial transcript has not changed yet. Long noisy
                        # sessions are discarded, never executed as a prefix.
                        if buffer.started is not None and rms > -42:
                            buffer.activity(now)
                        if buffer.expired(now):
                            buffer.reset();rec.Reset();previous_partial=''
                            collecting=False;self.events.put(('chain_collecting',False))
                            self.events.put(('log','CHAIN DISCARDED: Speech exceeded the listening limit.'))
                        elif buffer.ready(now):
                            # Finish any residual decoder segment, then reset for the next utterance.
                            if previous_partial:
                                result=json.loads(rec.FinalResult())
                                buffer.final(result.get('text','').strip(),result.get('result',[]),now)
                            text,words=buffer.flush()
                            rec.Reset();previous_partial=''
                            collecting=False;self.events.put(('chain_collecting',False))
                            if text and not self.stop_event.is_set():
                                self.events.put(('heard',(text,words)))
            self.events.put(('status', 'MUTED'))
        except Exception as exc:
            if not self.stop_event.is_set():
                self.events.put(('listener_error', str(exc)))
