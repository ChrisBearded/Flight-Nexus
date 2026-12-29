
"""Staged Hybrid handoff adapter. No microphone, key synthesis or game imports."""
from dataclasses import dataclass
import time

@dataclass(frozen=True)
class Match:
    session: object
    revision: int
    end: float
    engine: str
    text: str

class Handoff:
    def __init__(self,session,short_result,chain_result,split,dispatch_single,dispatch_chain,clock=time.monotonic):
        self.session=session
        self.short_result=short_result
        self.chain_result=chain_result
        self.split=split
        self.dispatch_single=dispatch_single
        self.dispatch_chain=dispatch_chain
        self.clock=clock
        self.last_consumed=-1

    def consume(self,m,current_revision,*,listening,test_mode):
        """Candidate stage is explicitly dry-run only. Call only on the UI thread."""
        if not test_mode or not listening or m.session is not self.session:
            return 'locked'
        if m.revision!=current_revision or m.revision<=self.last_consumed:
            return 'stale'
        if m.engine not in ('Vosk','Whisper'):
            return 'unverified'
        age=self.clock()-m.end
        if not 0 <= age <= (1.50 if m.engine=='Vosk' else 2.50):
            return 'expired'
        if m.engine=='Vosk':
            action=self.short_result(m.text)
            body=self.split(m.text)
            if not action or not body or action[0] not in ('action','hold_start','hold_stop'):
                return 'unverified'
            self.last_consumed=m.revision
            self.dispatch_single(action[0],action[1],body)
        else:
            plan=self.chain_result(m.text)
            if not plan or len(plan)<2 or any(kind!='action' for kind,_,_ in plan):
                return 'unverified'
            self.last_consumed=m.revision
            self.dispatch_chain(tuple(plan))
        return 'accepted'



def light_trial_eligible(match, session, revision, now, armed_until, used, test_ui, test_saved,
                         focused, busy, binding, enabled, short_result, split):
    return (not used and not test_ui and not test_saved and focused and not busy and enabled
            and binding.strip().casefold()=='l'
            and match.session is session and match.revision==revision
            and match.engine=='Vosk' and 0<=now-match.end<=1.5 and now<=armed_until
            and split(match.text)=='lights on' and short_result(match.text)==('action','lights_on'))


DOOR_TRIAL_ID='custom_81bcd3d52aaf'
LIVE_SEQUENCE=(('action','engines_on','engines on'),('action',DOOR_TRIAL_ID,'open doors'))
LIVE_BINDINGS=(('engines_on','i'),(DOOR_TRIAL_ID,'-'))

def sequence_trial_plan(match, session, revision, now, armed_until, used, safe, chain_result):
    if (used or not safe or match.session is not session or match.revision!=revision
            or match.engine!='Whisper' or not 0<=now-match.end<=2.5 or now>armed_until):
        return None
    plan=chain_result(match.text)
    return LIVE_SEQUENCE if plan and tuple(plan)==LIVE_SEQUENCE else None


HOLD_TRIAL_ID='custom_329fce17b75f'

def hold_trial_request(match,session,revision,now,short_result,split):
    if (match.session is not session or match.revision!=revision or match.engine!='Vosk'
            or not 0<=now-match.end<=1.5):
        return None
    exact=split(match.text)
    action=short_result(match.text)
    if exact=='engage afterburner' and action==('hold_start',HOLD_TRIAL_ID):
        return 'start'
    if exact=='disengage afterburner' and action==('hold_stop',HOLD_TRIAL_ID):
        return 'stop'
    return None

def hold_trial_safe(*,now,deadline,focused,mode,session_valid,muted,test_mode,enabled,binding):
    return (now<deadline and focused and mode=='hybrid-hold-trial' and session_valid
            and not muted and not test_mode and enabled and binding.strip().casefold()=='shift')


def unified_result(match, session, revision, consumed, now, short_result, chain_result, split):
    if (match.session is not session or match.revision!=revision
            or match.revision<=consumed or match.engine not in ('Vosk','Whisper')):
        return None
    if not 0<=now-match.end<=(1.5 if match.engine=='Vosk' else 2.5):
        return None
    if match.engine=='Whisper':
        plan=chain_result(match.text)
        if plan and 2<=len(plan)<=4 and all(kind=='action' or (kind=='confirm' and cid in ('engines_off','power_off')) for kind,cid,_ in plan):
            return 'chain',tuple(plan)
        return None
    item=short_result(match.text); alias=split(match.text)
    if item and item[0]=='confirmation_reply' and not alias:alias=' '.join(match.text.lower().split())
    return (item[0],(item[1],alias)) if item and alias else None
