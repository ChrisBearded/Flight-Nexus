"""Opt-in, session-limited, local manual peripheral QA. No queued actions."""
import ipaddress,threading,time
from shield_trial import game_focused
from quick_controls_v26 import QUICK,send
from universal_bindings import DUAL_PARTIAL
from power_control_v26 import BINDINGS,send_power_tap
from emergency_control_v30 import send_self_destruct_key,PENDING_SECONDS
from on_foot_context import ACTIONS as FOOT_ACTIONS
ALLOWED=frozenset(QUICK) | FOOT_ACTIONS | frozenset(("Skyline","Launch Decoy","Launch Noise","Rear View","Decoy Burst Decrease","Decoy Burst Increase")) | frozenset(f"Camera {kind} {slot}" for kind in ("Save","Recall") for slot in range(1,10))
POWER=frozenset(BINDINGS)
class ManualCockpit:
    def __init__(self,home,network,labels,focused=game_focused,sender=send,clock=time.monotonic,power_sender=send_power_tap,emergency_sender=send_self_destruct_key,automatic=None,camera_sender=send):
        self.home=str(home);self.network=ipaddress.IPv4Network(network);self.labels=labels
        self.focused=focused;self.sender=sender;self.clock=clock;self.power_sender=power_sender;self.emergency_sender=emergency_sender
        self.automatic=automatic;self.camera_sender=camera_sender
        self.emergency_device=None;self.emergency_started=None
        self.lock=threading.Lock();self.device=None;self.active=set();self.last=-100.
    def arm(self,active):
        with self.lock:
            self.device=None
            labels=set(self.labels())
            if len(labels)!=1 or set(active)!=labels:return False
            self.device=next(iter(labels))
            self.last=-100.
            return True
    def disarm(self):
        with self.lock:self.device=None;self.active.clear()
    def observe_active(self,active):
        with self.lock:
            if self.automatic is not None:
                self.active=set(active) & set(self.labels())
            elif self.device is not None and set(active)!={self.device}:self.device=None
    def _ready(self,target,source,device):
        try:
            authorized=(device in self.active and device in self.automatic()) if self.automatic is not None else (device==self.device)
            return bool(authorized and device in set(self.labels())
                        and str(target)==self.home
                        and str(source)!=self.home and ipaddress.IPv4Address(source) in self.network
                        and self.focused())
        except (ValueError,OSError):return False
    def ready(self,target,source,device):
        if not self.lock.acquire(False):return False
        try:return self._ready(target,source,device)
        finally:self.lock.release()
    def pending(self,device):
        return self.emergency_device==device and self.emergency_started is not None and 0<=self.clock()-self.emergency_started<=PENDING_SECONDS
    def handle(self,target,source,device,action,kind='quick'):
        allowed=ALLOWED if kind=='quick' else POWER if kind=='power' else frozenset(('start','cancel')) if kind=='emergency' else frozenset()
        if action not in allowed:return 'Not available in this manual QA'
        if not self.lock.acquire(False):return 'Busy; press again manually'
        try:
            if not self._ready(target,source,device):return 'Controls locked; Star Citizen must be in focus and cockpit controls enabled'
            now=self.clock()
            if now-self.last<.8:return 'Wait before another tap'
            if kind=='emergency':
                pending=self.pending(device)
                if action=='start' and self.emergency_device is not None and self.pending(self.emergency_device):return 'Flight Deck previously sent start; verify game'
                if action=='cancel' and not pending:return 'No recent Flight Deck countdown; cancel manually in game'
            self.last=now
            if not self.focused():return 'Controls locked'
            try:
                sender=(self.camera_sender if action=="External View" else self.sender) if kind=='quick' else self.power_sender if kind=='power' else self.emergency_sender
                ok=sender(action)
                if kind=='quick' and ok==DUAL_PARTIAL:return DUAL_PARTIAL
                if kind=='quick' and action.startswith('Camera ') and ok=='Camera binding changed':return 'Game keybind changed or unset for this slot. Restore the numpad binding in Star Citizen.'
                if not ok:return 'Input not confirmed; check game before retrying'
                if kind=='power':return 'Tap sent; check cockpit'
                if kind=='emergency':
                    if action=='start':
                        self.emergency_device=device;self.emergency_started=self.clock()
                        return 'Self-destruct input sent; VERIFY IN GAME'
                    self.emergency_device=None;self.emergency_started=None
                    return 'Cancel input sent; VERIFY IN GAME'
                return 'Key sent; verify in game' if action in FOOT_ACTIONS else 'Key sent; verify in cockpit'
            except OSError:return 'Input not confirmed; check game before retrying'
        finally:self.lock.release()
