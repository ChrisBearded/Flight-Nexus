"""Local no-game-input hybrid preview; no audio files are written."""
import os,sys,json,queue,threading,time,collections,math,re
from contextlib import closing
from pathlib import Path
import tkinter as tk
from tkinter import ttk
P=Path(__file__).resolve().parent
ROOT=Path(__file__).resolve().parents[2]
import sounddevice as sd
from vosk import Model,KaldiRecognizer,SetLogLevel
from voice_engine import _rates_for_device,apply_mic_gain,audio_levels
import hybrid_decoder as w
import serenity_core as core
from dynamic_chain import catalogue,parse
from whisper_live_gate import wake_names
from hybrid_handoff import Match
norm=core.normalize
CONFIRM_WORDS={'confirm','confirm shutdown','cancel','never mind'}
def configure(config):
    global CFG,WAKES,GRAM_WAKES,CAT,SHORT
    CFG=config
    WAKES=tuple(sorted({norm(x) for x in wake_names(CFG) if norm(x)},key=len,reverse=True))
    GRAM_WAKES=tuple('cortona' if x=='cortana' else x for x in WAKES)
    CAT=catalogue(CFG)
    SHORT={x:('confirmation_reply',x) for x in CONFIRM_WORDS}
    SHORT['cancel sequence']=('cancel_sequence','cancel sequence')
    for k,choices in CAT.items():
        ids={(kind,cid) for kind,cid,a in choices}
        if len(ids)!=1:continue
        kind,cid=next(iter(ids))
        if not core.command_enabled(CFG,cid):continue
        phrase=' '.join(k)
        if phrase not in SHORT:SHORT[phrase]=(kind,cid)
        if 'mobiglas' in phrase.replace(' ',''):
            for proxy in ('mobi glass','moby glass'):
                SHORT[re.sub(r'mobi\s*glass?',proxy,phrase)]=(kind,cid)

def split(text):
    words=norm(core.cortana_transcript(CFG,text) or '').split()
    if words[:1]==['hey']:words=words[1:]
    for wake in WAKES:
        key=wake.split()
        if words[:len(key)]==key:return ' '.join(words[len(key):])
    return None

def short_result(raw):
    if '[unk]' in raw.lower():return None
    body=split(raw)
    if body is None and norm(raw) in CONFIRM_WORDS:body=norm(raw)
    return SHORT.get(body)

def chain_result(raw):
    if '[unk]' in raw.lower():return None
    body=split(raw)
    if not body or not body.startswith('sequence '):return None
    body=re.sub(r'\b(?:moby|mobi)\s+glass\b|\bmobiglass\b','mobiglas',body[9:])
    try: items=parse(CFG,body,limit=4)
    except ValueError:return None
    if not 2<=len(items)<=4 or any((k!='action' and not (k=='confirm' and c in ('engines_off','power_off'))) or not core.command_enabled(CFG,c) for k,c,a in items):
        return None
    return items

class Sink:
    def __init__(self):self.held=set()
    def perform(self,action):
        k,c=action
        if k=='hold_start':
            if c in self.held:return None
            self.held.add(c);return 'SIM: Left Shift down | one engage reply'
        if k=='hold_stop':
            if c not in self.held:return None
            self.held.remove(c);return 'SIM: Left Shift up | one disengage reply'
        if k=='action':return 'SIM: '+c
        return None

def fresh(revision,submitted,ended,now):
    return revision==submitted and 0<=now-ended<=2.5

def _hybrid_deadline(continuous,now):
    return None if continuous else now+600

def _hybrid_can_listen(stop,expires,now):
    return not stop.is_set() and (expires is None or now<expires)

def run(stop,events,device,gain,session,listener,*,continuous=False):
    samples=queue.Queue(48); jobs=queue.Queue(1); results=queue.Queue()
    def show(x):events.put(('log',x))
    def status(x):
        if x.startswith('Listening'):events.put(('status','LISTENING'))
        elif x.startswith('Stopped'):events.put(('status','MUTED'))
        else:show(x)
    def callback(data,frames,timestamp,flags):
        try:
            lag=max(0.,min(.5,timestamp.currentTime-timestamp.inputBufferAdcTime-frames/rate))
            samples.put_nowait((bytes(data),time.monotonic()-lag,bool(flags)))
        except queue.Full:overflow.set()
    overflow=threading.Event()
    decoder=None; chain_worker=None
    try:
        status('Loading Vosk and Whisper. Mic is still closed.')
        SetLogLevel(-1); path=ROOT/'models'/'vosk-model-small-en-us-0.15'
        model=Model(str(path))
        decoder=w.Decoder('en',threads=2,model_override=w.FAST_MODEL)
        decoder.ready(stop)
        def chain_loop():
            while not stop.is_set():
                try:sid,end,pcm,Hz=jobs.get(timeout=.1)
                except queue.Empty:continue
                if stop.is_set():break
                err=None
                try:raw=decoder.decode(w.wav_bytes(pcm,Hz),timeout=2.0)
                except Exception as exc:
                    raw=''
                    err='timed out' if isinstance(exc,TimeoutError) or 'timed out' in str(exc).lower() else type(exc).__name__
                results.put((sid,end,raw,err))
        chain_worker=threading.Thread(target=chain_loop,daemon=True)
        chain_worker.start()
        grammar={'[unk]',*CONFIRM_WORDS}
        for wake in GRAM_WAKES:
            grammar.update(wake+' '+phrase for phrase in SHORT)
            grammar.update((wake+' sequence',wake+' sequence [unk]',wake+' [unk]'))
            grammar.update(wake+' sequence '+phrase for phrase in SHORT)
        selected=sd.query_devices(device,'input')
        endpoints=[(i,x) for i,x in enumerate(sd.query_devices())
                   if x['max_input_channels'] and x['name'].casefold()==selected['name'].casefold()]
        hosts=sd.query_hostapis()
        prefer={'MME':0,'Windows DirectSound':1,'Windows WASAPI':2,'Windows WDM-KS':3}
        endpoints.sort(key=lambda pair:(prefer.get(hosts[pair[1]['hostapi']]['name'],4),pair[0]!=device))
        attempted=[]
        stream=None
        for i,details in endpoints:
            _,rates=_rates_for_device(sd,i)
            driver=hosts[details['hostapi']]['name']
            native=int(details['default_samplerate'])
            # The standalone test uses 16 kHz first; also support native format.
            for rate in dict.fromkeys((16000,native,*rates)):
                if stop.is_set():return
                candidate=None
                try:
                    candidate=sd.RawInputStream(samplerate=rate,device=i,dtype='int16',channels=1,callback=callback)
                    rec=KaldiRecognizer(model,rate,json.dumps(sorted(grammar)));rec.SetWords(True)
                    candidate.start()
                    stream=candidate
                    show(f'Microphone started at {rate} Hz through {driver}.')
                    break
                except Exception as exc:
                    if candidate is not None:
                        try:candidate.close()
                        except Exception:pass
                    attempted.append(f'{driver} {rate} Hz: {exc}')
                    while True:
                        try:samples.get_nowait()
                        except queue.Empty:break
                    overflow.clear()
            if stream is not None:break
        if stream is None:raise RuntimeError('Cannot start selected mic: '+' | '.join(attempted[:4]))
        gain=float(gain)
        next_meter=0.; gated=False
        sid=0; onset=0.; last=0.; clip=[]; parts=[]; words=[]; sink=Sink(); floor=-65.; discard=False; before=collections.deque(maxlen=8)
        def collect(result):
            data=json.loads(result);parts.append(data.get('text',''));words.extend(data.get('result',[]))
        with closing(stream):
            status('Listening. Say the wake phrase and command together. No game inputs.')
            expires=_hybrid_deadline(continuous,time.monotonic())
            for body in ('power on','landing gear down only','sequence power on then landing gear down only'):
                show('Try: '+WAKES[0]+', '+body)
            while _hybrid_can_listen(stop,expires,time.monotonic()):
                capture=(not getattr(listener,'ship_audio_gate',False))
                if not capture or gated:
                    if not gated:
                        clip=[];parts=[];words=[];onset=0.;rec.Reset();sid+=1;before.clear()
                    while True:
                        try:samples.get_nowait()
                        except queue.Empty:break
                    overflow.clear()
                    gated=not capture
                    if not capture:
                        time.sleep(.025)
                        continue
                # Never wait for Whisper on the microphone thread.
                try:
                    while True:
                        token,end,text,err=results.get_nowait()
                        elapsed=time.monotonic()-end
                        prefix=f'Whisper {elapsed:.2f}s: '
                        if err:show(prefix+'decoder '+err+'. No action.')
                        elif token!=sid:show(prefix+'new speech interrupted the result. Heard: '+repr(text))
                        elif not fresh(sid,token,end,time.monotonic()):show(prefix+'result arrived too late. Heard: '+repr(text))
                        else:
                            actions=chain_result(text)
                            if actions:
                                events.put(('hybrid_handoff',(Match(session,token,end,'Whisper',text),lambda:sid)))
                                events.put(('hybrid_feedback','Recognized sequence: '+text))
                                show(prefix+text+' | SIM sequence: '+', '.join(a for k,c,a in actions))
                            else:show(prefix+'not an exact sequence. Heard: '+repr(text))
                except queue.Empty:pass
                try:raw,t,flags=samples.get(timeout=.05)
                except queue.Empty:continue
                if flags or overflow.is_set():
                    overflow.clear(); clip=[];parts=[];words=[];onset=0.;rec.Reset();sid+=1;before.clear();discard=True;last=t
                    continue
                level,peak=audio_levels(raw)
                if t>=next_meter:
                    events.put(('mic_level',(round(min(0.,level+gain),1),round(min(0.,peak+gain),1))))
                    next_meter=t+.10
                threshold=max(-55.,min(-38.,floor+9.))
                active=level>=threshold
                if discard:
                    if active:last=t
                    elif t-last>=.5:discard=False
                    continue
                if not onset:
                    if not active:
                        floor=.97*floor+.03*level
                        before.append(raw)
                        continue
                    sid+=1;onset=t;last=t
                    clip=[apply_mic_gain(x,gain) for x in before];before.clear()
                    for frag in clip:
                        if rec.AcceptWaveform(frag):collect(rec.Result())
                if active:last=t
                chunk=apply_mic_gain(raw,gain);clip.append(chunk)
                if rec.AcceptWaveform(chunk):collect(rec.Result())
                if t-onset>12:
                    show('Speech too long; no action.');clip=[];parts=[];words=[];onset=0.;rec.Reset();discard=True
                    continue
                if t-last<.50:continue
                partial=json.loads(rec.PartialResult()).get('partial','')
                hint=' '.join(x for x in [*parts,partial] if x).strip().split(' [unk]',1)[0]
                unfinished=split(hint)
                if unfinished in ('','sequence') and t-last<1.25:continue
                if unfinished and unfinished.startswith('sequence ') and t-last<.72:continue
                collect(rec.FinalResult()); final=' '.join(x for x in parts if x).strip()
                gate=core.wake_audio_allowed(CFG,final.split(' [unk]',1)[0],words,float(CFG.get('wake_confidence',60))/100)
                action=short_result(final) if gate else None
                if action and action[0]=='confirmation_reply' and split(final) is None:
                    if not getattr(listener,'hybrid_confirm_active',False) or not words or min(float(x.get('conf',0)) for x in words)<max(.65,float(CFG.get('wake_confidence',60))/100):
                        action=None
                body=split(final.split(' [unk]',1)[0]) if gate else None
                elapsed=time.monotonic()-last
                if body and (body=='sequence' or body.startswith('sequence ')):
                    try:jobs.put_nowait((sid,last,b''.join(clip),rate));show('Explicit sequence queued for Whisper. No early action.')
                    except queue.Full:show('Whisper busy. Sequence not run.')
                elif action and elapsed<=1.50:
                    result=sink.perform(action)
                    if result is None and action[0] not in ('hold_start','hold_stop'):result='SIM: '+action[0]+' '+action[1]
                    if result:result=result.replace('Left Shift','Configured hold key')
                    events.put(('hybrid_handoff',(Match(session,sid,last,'Vosk',final),lambda:sid)))
                    events.put(('hybrid_feedback','Recognized: '+(core.cortana_transcript(CFG,final) or final)))
                    show(f'Vosk {elapsed:.2f}s: '+final+' | '+(result or 'No duplicate transition'))
                elif final:show('No exact command: '+final)
                clip=[];parts=[];words=[];onset=0.;rec.Reset()
    except Exception as e:show('Preview error: '+str(e))
    finally:
        stop.set()
        if decoder:decoder.close()
        if chain_worker:chain_worker.join(.5)
        status('Stopped. Microphone is closed.')



def start_test(listener,config,device,gain,*,continuous=False):
    import copy
    configure(copy.deepcopy(config))
    listener.stop_event.clear()
    listener.ship_audio_gate=False
    session=object()
    listener.thread=threading.Thread(target=run,args=(listener.stop_event,listener.events,device,gain,session,listener),kwargs={'continuous':continuous},name='hybrid-no-input',daemon=True)
    listener.thread.start()
    return session
