"""Home-network only power controls for V25. No arbitrary device-supplied keycodes."""
import re, ctypes as c, time
from ctypes import wintypes as w
from power_trial import PowerTrial as PreviousPowerTrial, BINDINGS
BINDINGS["ship_toggle"]=(0x55,False) # U - master ship power
from shield_trial import BODY, INPUT, KEY, game_focused

def send_power_tap(action):
    if action not in BINDINGS or not game_focused(): return False
    vk,with_alt=BINDINGS[action]
    u=c.WinDLL("user32",use_last_error=True)
    u.GetAsyncKeyState.argtypes=(c.c_int,)
    u.GetAsyncKeyState.restype=c.c_short
    if any(u.GetAsyncKeyState(v)&0x8000 for v in (0x10,0x11,0x12,0x5B,0x5C,vk)): return False
    u.SendInput.argtypes=(w.UINT,c.POINTER(INPUT),c.c_int)
    u.SendInput.restype=w.UINT
    u.MapVirtualKeyW.argtypes=(w.UINT,w.UINT)
    u.MapVirtualKeyW.restype=w.UINT
    scan=u.MapVirtualKeyW(vk,0)
    alt=u.MapVirtualKeyW(0xA4,0)
    if not scan or (with_alt and not alt): return False
    def step(code,up):
        event=INPUT(1,BODY(key=KEY(0,code,8|(2 if up else 0),0,0)))
        return u.SendInput(1,c.byref(event),c.sizeof(INPUT))==1
    held=[]
    try:
        if not game_focused(): return False
        if with_alt:
            if not step(alt,False): return False
            held.append(alt)
        if not step(scan,False): return False
        held.append(scan)
        time.sleep(.085)
        return game_focused()
    finally:
        for key in reversed(held): step(key,True)

class PowerTrial(PreviousPowerTrial):
    def __init__(self,*args,**kwargs):
        kwargs.setdefault("sender",send_power_tap)
        super().__init__(*args,**kwargs)
    def _arm(self,target,source,device):
        # The bridge has already verified this device's signed, paired TLS session.
        # Allow only the explicitly configured Galaxy on the same private home route.
        if target!=self.host or not self.peer or source!=self.peer: return None
        if not isinstance(device,str) or not re.fullmatch(r"[0-9a-f]{32}",device): return None
        return {"id":"paired-home-device"}
