"""Wake-only authorization for English Whisper. No audio or key output."""
import time
from serenity_core import normalize
from whisper_live_gate import verified_phrase

def verified_candidate(text,names):
    names=list(names or [])
    if not names:return False
    checked=verified_phrase({'wake_word':names[0],'wake_aliases':names[1:]},text,fast_match=True)
    if not checked:return False
    phrase=normalize(checked)
    if phrase.startswith('hey '):phrase=phrase[4:]
    wake=normalize(names[0])
    return phrase==wake or phrase.startswith(wake+' ')

def route_kind(deadline,now,hit):
    if deadline>now:return 'command'
    return 'wake' if hit else None

def wait_hit(fast,sid,stop,seconds=.48):
    deadline=time.monotonic()+seconds
    while not stop.is_set():
        if fast.has_hit(sid):return True
        if fast.closed.is_set() or fast.p.poll() is not None:return False
        if time.monotonic()>=deadline:return False
        stop.wait(.015)
    return False
