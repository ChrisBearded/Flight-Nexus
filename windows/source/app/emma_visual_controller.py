"""Passive visual state; no microphone, routing, input or game actions."""
from pathlib import Path
import time
import os
from emma_phase_state import FILE, new_turn, publish_phase, add_phase

_turns = {}
_local_lifts = {}
def _emit(profile, phase, turn=None, style="violet", deck=True):
    key = str(profile)
    if not key:
        return
    now=time.monotonic()
    current=_turns.get(key)
    if turn is None:
        turn=current[0] if current and current[4]==style and now-current[2]<8 else new_turn()
    try:
        if deck and os.environ.get("FLIGHT_NEXUS_EMMA_DECK")=="1":publish_phase(profile,turn,phase,style=style)
        started=current[3] if current and current[0]==turn and current[1]==phase else now
        _turns[key]=(turn,phase,now,started,style)
    except (ValueError,OSError):
        return

def wake(profile, style, desktop_only=False):
    if not profile or style not in ('violet','gunblue'):
        return
    key=str(profile)
    if desktop_only:
        v=_turns.get(key)
        if v and v[4]==style and v[1]=='wake' and time.monotonic()-v[3]<6.5:
            return
    t=new_turn()
    _emit(profile,'wake',t,style,deck=not desktop_only)
    v=_turns.get(key)
    if v and v[0]==t:
        _local_lifts[key]=(t,v[3])

def reply(profile, present, style):
    if not profile:
        return
    key=str(profile)
    current=_turns.get(key)
    if present:
        if style in ('violet','gunblue'):
            _emit(profile,'reply',style=style)
        else:
            _turns.pop(key,None)
            _local_lifts.pop(key,None)
        if style not in ('violet','gunblue') and os.environ.get("FLIGHT_NEXUS_EMMA_DECK")=="1":
            try:(Path(profile)/FILE).unlink(missing_ok=True)
            except OSError:pass
    elif current and current[1]=='reply':
        _emit(profile,'exit',current[0],current[4])

def desktop_lift_seconds(style):
    return 1.48 if style=='violet' else 1.15

def current_visual(profile, now=None, with_style=False):
    # Local visual state is in memory; no disk reads on the Tk paint loop.
    if not profile:return None
    now=time.monotonic() if now is None else now
    v=_turns.get(str(profile))
    if not v:return None
    turn,phase,last,started,style=v
    limit={'wake':6.5,'listening':7.0,'reply':1.25,'exit':1.25}[phase]
    lift=_local_lifts.get(str(profile))
    if lift and lift[0]==turn and phase in ('reply','exit'):
        _,when=lift
        # Keep the visible upturn even if reply audio has already begun.
        finish=when+desktop_lift_seconds(style)
        if now<finish:
            result=(turn,'wake',max(0.,now-when))
            return (*result,style) if with_style else result
        if phase=='exit' and started<finish:
            last=started=finish
        elif phase=='reply':
            # Preserve the listening loop clock across wake-to-reply.
            started=finish
    if now-last>limit:return None
    result=(turn,phase,max(0.,now-started))
    return (*result,style) if with_style else result
