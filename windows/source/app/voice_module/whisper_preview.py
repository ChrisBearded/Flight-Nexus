"""Local CPU speech-preview only. Audio stays in memory; no key output."""
import atexit,collections,io,json,os,queue,socket,subprocess,threading,time,urllib.request,urllib.error,uuid,wave
from pathlib import Path
import numpy as np
from voice_engine import open_input,apply_mic_gain,audio_levels
ROOT=Path(__file__).resolve().parents[2]
class Decoder:
    def __init__(self,language,audio_context=768,threads=4,priority=None):
        self.language=language
        if priority is None:priority=subprocess.BELOW_NORMAL_PRIORITY_CLASS
        with socket.socket() as s:
            s.bind(('127.0.0.1',0));self.port=s.getsockname()[1]
        exe=ROOT/'whisper'/'cpu'/'Release'/'whisper-server.exe'
        model=ROOT/'whisper'/'ggml-small-q5_1.bin'
        self.path='/'+uuid.uuid4().hex
        self.url=f'http://127.0.0.1:{self.port}'
        self.p=subprocess.Popen([str(exe),'-m',str(model),'-t',str(threads),'-ac',str(audio_context),'-ng','-l',language,'-nt','-sns','--host','127.0.0.1','--port',str(self.port),'--inference-path',self.path],cwd=str(exe.parent),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW|priority)
        atexit.register(self.close)
    def ready(self,stop):
        deadline=time.monotonic()+30
        while time.monotonic()<deadline and not stop.is_set():
            if self.p.poll() is not None:raise RuntimeError('Whisper server exited')
            try:
                urllib.request.urlopen(self.url+'/',timeout=.3).close();return
            except urllib.error.HTTPError:return
            except OSError:time.sleep(.15)
        raise RuntimeError('Whisper startup cancelled or timed out')
    def decode(self,wav):
        b=uuid.uuid4().hex; parts=[]
        for k,val in [('response_format','json'),('language',self.language),('temperature','0.0')]:
            parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{val}\r\n'.encode())
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="speech.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode()+wav+b'\r\n')
        body=b''.join(parts)+f'--{b}--\r\n'.encode()
        req=urllib.request.Request(self.url+self.path,data=body,headers={'Content-Type':'multipart/form-data; boundary='+b})
        with urllib.request.urlopen(req,timeout=40) as r: result=json.load(r)
        return result.get('text','').strip()
    def close(self):
        atexit.unregister(self.close)
        if self.p.poll() is None:
            self.p.terminate()
            try:self.p.wait(timeout=3)
            except subprocess.TimeoutExpired:self.p.kill();self.p.wait()
def exact_short_wake(text,names):
    # Require the independent Sherpa hit for this same segment at the caller.
    # Never accept a prefix, a fuzzy command, or a noise annotation.
    from serenity_core import normalize
    if not isinstance(text,str) or any(c in text for c in '[]{}'):return False
    values=names if isinstance(names,list) else [names]
    allowed={normalize(x) for x in values if isinstance(x,str)}
    phrase=normalize(text)
    return bool(phrase and (phrase in allowed or (phrase.startswith('hey ') and phrase[4:] in allowed)))

def fast_command_exact(phrase,wake,kind,hit,cfg):
    # Fast inference is only accepted for full exact configured aliases.
    # The ordinary UI router still enforces all focus, mode and confirmation rules.
    from serenity_core import normalize,all_commands,aliases_for
    from whisper_live_gate import verified_phrase
    from wake_only_gate import verified_candidate
    from dynamic_chain import wake_body
    if not isinstance(phrase,str) or any(c in phrase for c in '[]{}'):return False
    if kind=='wake' and (not hit or not verified_candidate(phrase,wake)):return False
    checked=verified_phrase(cfg,phrase,fast_match=hit)
    if not checked:return False
    body=wake_body(cfg,checked)
    if body=='':return hit
    if body is None:
        if kind!='command':return False
        body=normalize(checked)
    # Keep confirmations, free-form chains and advanced controls on the full model.
    return any(body in aliases_for(cfg,cid) for cid,_,_ in all_commands(cfg))

def decode_candidate(dec,wake_dec,fast,seconds,sid,wav,wake,emit,kind='legacy'):
    hit=bool(fast and fast.has_hit(sid))
    if wake_dec and ((seconds<=1.4 and hit) or (kind in ('wake','command') and seconds<=3.2)):
        start=time.perf_counter()
        try:
            phrase=wake_dec.decode(wav)
            accepted=hit and exact_short_wake(phrase,wake)
            if not accepted and kind in ('wake','command'):
                cfg=json.loads(Path(os.environ['FLIGHT_NEXUS_VOICE_SETTINGS']).read_text(encoding='utf-8-sig'))
                accepted=fast_command_exact(phrase,wake,kind,hit,cfg)
            if accepted:
                emit('log',f'FAST EXACT: segment {sid}; {time.perf_counter()-start:.3f}s decode')
                return phrase
            emit('log',f'FAST EXACT inconclusive: segment {sid}; full decoder fallback')
        except Exception as e:emit('log','Fast decoder fallback: '+str(e))
    return dec.decode(wav)

def wav_bytes(pcm,rate):
    x=np.frombuffer(pcm,dtype='<i2')
    if rate!=16000:
        n=int(len(x)*16000/rate)
        x=np.interp(np.arange(n)*rate/16000,np.arange(len(x)),x).astype('<i2')
    out=io.BytesIO()
    with wave.open(out,'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(x.tobytes())
    return out.getvalue()
def run(listener,device,pause,language,wake=None):
    stop=listener.stop_event
    def emit(tag,value):
        listener.events.put((tag,value))
        if tag in ('log','heard','listener_error','status','fast_wake'):
            try:
                with (Path(os.environ['FLIGHT_NEXUS_VOICE_SETTINGS']).parent/'whisper-engine.log').open('a',encoding='utf-8') as f:f.write(time.strftime('%H:%M:%S')+' '+tag+' '+str(value)+'\n')
            except OSError:pass
    dec=None;thread=None;fast=None;wake_dec=None
    gated=bool(wake and language=='en')
    listener.wake_gate_state=(0,0.)
    listener.wake_gate_enabled=gated
    try:
        emit('status','LOADING MODEL')
        from whisper_vad import Silero,Segments
        vad=Silero()
        dec=Decoder(language);dec.ready(stop)
        if stop.is_set():return
        if wake and language=='en':
            try:
                from fast_wake_bridge import FastWake
                fast=FastWake(wake,emit,stop)
            except Exception as e:raise RuntimeError('Wake detector unavailable: '+str(e)) from e
            if fast:
                if not fast.ready.wait(12) or fast.error or fast.closed.is_set() or fast.p.poll() is not None:
                    raise RuntimeError('Wake detector did not initialize; microphone remains inactive.')
                try:
                    wake_dec=Decoder(language,audio_context=256,threads=6,priority=subprocess.NORMAL_PRIORITY_CLASS);wake_dec.ready(stop)
                    emit('log','FAST EXACT: short commands use existing quick verifier; full decoder retained for fallback.')
                except Exception as e:
                    if wake_dec:wake_dec.close()
                    wake_dec=None
                    emit('log','Short wake verifier unavailable; full decoder retained: '+str(e))
        import sounddevice as sd
        samples=queue.Queue(maxsize=150);jobs=queue.Queue(maxsize=2)
        def callback(indata,frames,timestamp,status):
            if not stop.is_set():
                try:samples.put_nowait(bytes(indata))
                except queue.Full:pass
        details=sd.query_devices(device,'input')
        choices=[device]
        if 'AudioRelay' in details['name']:
            choices += [i for i,x in enumerate(sd.query_devices()) if i!=device and x['max_input_channels'] and x['name']==details['name'] and sd.query_hostapis(x['hostapi'])['name']=='Windows DirectSound']
        mic=None;errors=[]
        for idx in choices:
            info=sd.query_devices(idx,'input')
            for rate in dict.fromkeys([int(info['default_samplerate']),48000,16000,44100]):
                for channels in (1,2):
                    if channels>info['max_input_channels']:continue
                    def capture(indata,frames,timestamp,status,ch=channels):
                        if ch==1:callback(indata,frames,timestamp,status)
                        else:
                            mono=np.frombuffer(indata,dtype='<i2').reshape(-1,2).astype(np.int32).mean(axis=1).astype('<i2')
                            callback(mono.tobytes(),frames,timestamp,status)
                    candidate=None
                    try:
                        candidate=sd.RawInputStream(device=idx,samplerate=rate,channels=channels,dtype='int16',callback=capture)
                        candidate.start()
                        mic=candidate;name=info['name'];break
                    except Exception as e:
                        errors.append(str(e))
                        if candidate:candidate.close()
                if mic:break
            if mic:break
        if mic is None:raise RuntimeError('Cannot start microphone: '+' | '.join(errors[-3:]))
        emit('log',f'WHISPER: {name} at {rate} Hz; CPU 4 threads; language {language}; Silero VAD (CPU, one thread).')
        from wake_only_gate import route_kind,wait_hit,verified_candidate
        def decode_loop():
            while not stop.is_set():
                try:payload,seconds,sid=jobs.get(timeout=.15)
                except queue.Empty:continue
                kind='legacy'
                if gated:
                    _,deadline=listener.wake_gate_state
                    kind=route_kind(deadline,time.monotonic(),fast.has_hit(sid))
                    if kind is None and wait_hit(fast,sid,stop):
                        kind='wake'
                    if kind is None:continue
                    if stop.is_set():break
                    if kind=='command' and listener.wake_gate_state[1]<=time.monotonic():
                        kind='wake' if fast.has_hit(sid) else None
                        if kind is None:continue
                start=time.perf_counter()
                try:
                    phrase=decode_candidate(dec,wake_dec,fast,seconds,sid,wav_bytes(payload,rate),wake,emit,kind=kind)
                    if stop.is_set():break
                    elapsed=time.perf_counter()-start
                    emit('log',f'WHISPER timing: {seconds:.2f}s audio / {elapsed:.2f}s decode')
                    if kind=='wake' and not verified_candidate(phrase,wake):
                        emit('wake_rejected',sid)
                        emit('log','WAKE GATE: candidate rejected; no transcript routed.')
                        continue
                    if phrase and phrase.strip(' []().!?') and not phrase.startswith('['):
                        emit('heard',[phrase.lower(),[],sid])
                        if gated:
                            # Wait for authoritative UI routing before allowing a buffered follow-up.
                            until=time.monotonic()+3.
                            while listener.wake_gate_state[0]<sid and time.monotonic()<until and not stop.is_set():stop.wait(.015)
                            if listener.wake_gate_state[0]<sid:
                                listener.wake_gate_state=(sid,0.)
                    else:
                        if gated:emit('wake_rejected',sid)
                        emit('log',f'WHISPER segment {sid}: empty or non-speech transcript')
                except Exception as e:
                    if not stop.is_set():
                        if gated:emit('wake_rejected',sid)
                        emit('log','WHISPER decode error: '+str(e))
        thread=threading.Thread(target=decode_loop,daemon=True);thread.start()
        segments=Segments(rate,pause);meter=0.;peak=-90.;pending=b'';sid=0
        emit('log',f'VAD endpoint: {segments.endpoint:.2f}s of silence')
        emit('log','VAD sensitivity: onset 0.42, continuation 0.25, minimum voiced 96ms; discarded-segment diagnostics enabled.')
        from contextlib import closing
        with closing(mic):
            emit('status','LISTENING')
            if gated:emit('log','WAKE GATE: keyword-only standby; ordinary speech is not sent to Whisper.')
            while not stop.is_set():
                if gated and (fast.closed.is_set() or fast.p.poll() is not None):raise RuntimeError('Wake detector stopped. Mute and restart listening; no full-speech fallback.')
                try:payload=samples.get(timeout=.15)
                except queue.Empty:continue
                pending+=apply_mic_gain(payload,listener.gain_db)
                frame_bytes=max(2,round(rate*.032)*2)
                while len(pending)>=frame_bytes and not stop.is_set():
                    frame,pending=pending[:frame_bytes],pending[frame_bytes:];dt=len(frame)/2/rate
                    rms,p=audio_levels(frame);peak=max(peak,p);now=time.monotonic()
                    if now>=meter:emit('mic_level',[rms,peak]);meter=now+.1;peak=-90.
                    was_active=bool(segments.buf)
                    result=segments.push(frame,vad.probability(frame))
                    if not was_active and segments.buf:
                        sid+=1
                        if fast:
                            for initial in segments.buf:fast.feed(sid,initial)
                    elif was_active and fast:fast.feed(sid,frame)
                    if not gated and was_active and not segments.buf and not result and segments.last_drop:
                        voiced,total,reason=segments.last_drop
                        emit('log',f'VAD discarded segment {sid}: {voiced:.3f}s voiced / {total:.2f}s total; {reason}')
                    if result:
                        payload,seconds,reason,quiet=result
                        if not gated or fast.has_hit(sid) or listener.wake_gate_state[1]>now:
                            emit('log',f'VAD segment {sid}: {seconds:.2f}s audio; {reason}; trailing silence {quiet:.2f}s')
                        try:jobs.put_nowait((payload,seconds,sid))
                        except queue.Full:
                            if not gated or fast.has_hit(sid):emit('log','WHISPER busy: phrase skipped; wait for result.')
    except Exception as e:
        if not stop.is_set():emit('listener_error','Whisper: '+str(e))
    finally:
        if fast:fast.close()
        if wake_dec:wake_dec.close()
        if dec:dec.close()
        if thread:thread.join(timeout=1)
        listener.wake_gate_enabled=False;listener.wake_gate_state=(0,0.)
        emit('status','MUTED')
