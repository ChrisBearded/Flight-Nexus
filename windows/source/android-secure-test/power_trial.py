import ctypes as c
from ctypes import wintypes as w
import time,json,re,threading
from pathlib import Path
from shield_trial import BODY, INPUT, KEY, game_focused
BINDINGS={
 'weapons_plus':(0x74,False),'weapons_minus':(0x74,True),'weapons_toggle':(0x50,False),
 'thrusters_plus':(0x75,False),'thrusters_minus':(0x75,True),'thrusters_toggle':(0x49,False),
 'shield_plus':(0x76,False),'shield_minus':(0x76,True),'shield_toggle':(0x4F,False),
}
class PowerTrial:
 def __init__(self,profile,host,peer,clock=time.time,focused=game_focused,sender=None):
  self.path=Path(profile)/'mfd_power_trial.json'
  self.legacy=Path(profile)/'mfd_shield_trial.json'
  self.host=str(host);self.peer=str(peer or '');self.clock=clock;self.started=clock()
  self.focused=focused;self.sender=sender or send_power_tap;self.lock=threading.Lock()
  self.current=None;self.last=0;self.count=0
 def _arm(self,target,source,device):
  if target!=self.host or not self.peer or source!=self.peer or self.legacy.exists():return None
  try:
   a=json.loads(self.path.read_text(encoding='utf-8'));now=self.clock()
   if not re.fullmatch(r'[0-9a-f]{32}',a['id']) or not re.fullmatch(r'[0-9a-f]{32}',device):return None
   if a['peer']!=source or a['device']!=device or not self.started<=a['created']<=now<a['expires']<=a['created']+60:return None
   if a['id']!=self.current:self.current=a['id'];self.count=0
   return a if self.count<12 else None
  except (OSError,ValueError,TypeError,KeyError):return None
 def available(self,target,source,device):
  with self.lock:return self._arm(target,source,device) is not None
 def handle(self,target,source,device,action):
  with self.lock:
   if action not in BINDINGS or not self._arm(target,source,device):return 'Power test not armed for this device'
   if self.clock()-self.last<.65:return 'Wait before another tap'
   if not self.focused():return 'Star Citizen must be in focus'
   self.last=self.clock();self.count+=1
   try:return 'Tap sent; check cockpit' if self.sender(action) else 'Windows did not accept the tap'
   except OSError:return 'Windows did not accept the tap'

def send_power_tap(action):
    if action not in BINDINGS or not game_focused():return False
    vk,with_alt=BINDINGS[action]
    u=c.WinDLL("user32",use_last_error=True)
    u.GetAsyncKeyState.argtypes=(c.c_int,);u.GetAsyncKeyState.restype=c.c_short
    if any(u.GetAsyncKeyState(v)&0x8000 for v in (0x10,0x11,0x12,0x5B,0x5C,vk)):return False
    u.SendInput.argtypes=(w.UINT,c.POINTER(INPUT),c.c_int);u.SendInput.restype=w.UINT
    u.MapVirtualKeyW.argtypes=(w.UINT,w.UINT);u.MapVirtualKeyW.restype=w.UINT
    f7=u.MapVirtualKeyW(vk,0);alt=u.MapVirtualKeyW(0xA4,0)
    if not f7 or not alt or not game_focused():return False
    steps=[(f7,False),(f7,True)]
    if with_alt:steps=[(alt,False),*steps,(alt,True)]
    def event(scan,up):
        return INPUT(1,BODY(key=KEY(0,scan,8|(2 if up else 0),0,0)))
    buffer=(INPUT*len(steps))(*(event(scan,up) for scan,up in steps))
    n=u.SendInput(len(steps),buffer,c.sizeof(INPUT))
    if 0<n<len(steps):
        held=set()
        for scan,up in steps[:n]:
            if up:held.discard(scan)
            else:held.add(scan)
        for scan in held:
            release=event(scan,True);u.SendInput(1,c.byref(release),c.sizeof(INPUT))
    return n==len(steps)
