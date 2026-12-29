"""Star Citizen self-destruct input: signed paired home device, explicit arm/hold confirmation.

No Game input is generated on Tailscale; no generic key injection endpoint.
No game telemetry exists, so returned acknowledgements refer to INPUT ONLY.
"""
import ctypes as ct
import re
import threading
import time
from ctypes import wintypes
from shield_trial import BODY, INPUT, KEY, game_focused

BACKSPACE_SCAN=0x0E
BACKSPACE_VK=0x08
HOLD_SECONDS=1.45
PENDING_SECONDS=90.0

def send_self_destruct_key(_action):
    """One verified default Backspace HOLD; same key toggles in-game sequence."""
    if not game_focused():
        return False
    user32=ct.WinDLL('user32',use_last_error=True)
    user32.GetAsyncKeyState.argtypes=(ct.c_int,)
    user32.GetAsyncKeyState.restype=ct.c_short
    # Do not inject while user holds modifiers or Backspace.
    if any(user32.GetAsyncKeyState(code)&0x8000 for code in
           (0x10,0x11,0x12,0x5b,0x5c,BACKSPACE_VK)):
        return False
    user32.SendInput.argtypes=(wintypes.UINT,ct.POINTER(INPUT),ct.c_int)
    user32.SendInput.restype=wintypes.UINT
    def stroke(up):
        event=INPUT(1,BODY(key=KEY(0,BACKSPACE_SCAN,8|(2 if up else 0),0,0)))
        return user32.SendInput(1,ct.byref(event),ct.sizeof(INPUT))==1
    if not game_focused() or not stroke(False):
        return False
    try:
        # The bind is HOLD in Star Citizen 4.10.2. Never run longer than requested.
        time.sleep(HOLD_SECONDS)
        return game_focused()
    finally:
        stroke(True)

class EmergencyControls:
    def __init__(self,home,peer,clock=None,focused=None,sender=None):
        self.home=str(home); self.peer=str(peer or '')
        self.clock=clock or time.monotonic
        self.focused=focused or game_focused
        self.sender=sender or send_self_destruct_key
        self.lock=threading.Lock()
        self.device=None
        self.started=0.0
        self.busy=False
        self.last=0.0
    def available(self,target,source,device):
        return (str(target)==self.home and str(source)==self.peer and bool(self.peer) and
                isinstance(device,str) and re.fullmatch('[a-f0-9]{32}',device) is not None)
    def pending(self,device):
        with self.lock:
            if device!=self.device:return False
            return self.started>0 and 0<=self.clock()-self.started<=PENDING_SECONDS
    def handle(self,target,source,device,action):
        if action not in ('start','cancel'):
            return 'Invalid self-destruct command'
        if not self.available(target,source,device):
            return 'Home Wi-Fi paired control required'
        with self.lock:
            now=self.clock()
            if self.busy:return 'Another self-destruct command is pending'
            active=self.started>0 and self.device==device and 0<=now-self.started<=PENDING_SECONDS
            if action=='start' and active:return 'Flight Deck previously sent start; verify game'
            if action=='cancel' and not active:return 'No recent Flight Deck countdown; cancel manually in game'
            if now-self.last<.8:return 'Wait before another command'
            if not self.focused():return 'Star Citizen must be focused and pilot seated'
            self.busy=True
            try:
                success=bool(self.sender(action))
                if not success:return 'Input not confirmed; check game before retrying'
                self.last=self.clock()
                if action=='start':
                    self.device=device;self.started=self.last
                    return 'Self-destruct input sent; VERIFY IN GAME'
                self.started=0.;self.device=None
                return 'Cancel input sent; VERIFY IN GAME'
            except OSError:
                return 'Windows did not accept self-destruct input'
            finally:
                self.busy=False
