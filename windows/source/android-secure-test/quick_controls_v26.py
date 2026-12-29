import ctypes as c, json, threading, time
from ctypes import wintypes as w
from pathlib import Path
from shield_trial import BODY, INPUT, KEY, game_focused

# Approved exact actions only. No arbitrary key codes travel from the device.
# Scan-code based injection mirrors the verified existing power test sender.
SCAN={'F1':0x3b,'TAB':0x0f,'R':0x13,'N':0x31,'K':0x25,'L':0x26,'C':0x2e,'B':0x30,'-':0x0c}
QUICK={
 'Flight Ready':('R','ralt',.08),
 'Landing Gear':('N',None,.08),
 'VTOL':('K',None,.08),
 'Lights':('L',None,.08),
 'Doors':('-',None,.08),
 'Call ATC':('N','lalt',.08),
 'SCM / NAV':('B',None,.55),
 'Decoupled':('C',None,.08),
 'Cruise':('C','lalt',.08),
 'Navigation':('F1',None,.08),
 'Scanner':('TAB',None,.08),
 'Mining Mode':None,'Mining Module 1':None,'Mining Module 2':None,'Mining Module 3':None,'Mining Laser Switch':None,'Salvage Mode':None,'Salvage Fracture':None,'Salvage Disintegration':None,'Salvage Gimbal':None,'Salvage Cycle Modifiers':None,'Shield Raise Front':None,'Shield Raise Rear':None,'Shield Raise Left':None,'Shield Raise Right':None,'Shield Raise Top':None,'Shield Raise Bottom':None,'Shield Balance':None
}
class QuickControls:
 def __init__(self,home,peer,clock=time.monotonic,sender=None):
  self.home=str(home); self.peer=str(peer or '');self.clock=clock
  self.sender=sender or send;self.last=0.;self.lock=threading.Lock()
 def handle(self,target,source,action):
  with self.lock:
   if action=='Quantum':return 'Quantum disabled: NAV mode verification required'
   if action not in QUICK:return 'Unknown quick control'
   if target!=self.home or source!=self.peer or not self.peer:
    return 'Local paired device required; Tailscale remains display-only'
   now=self.clock()
   if now-self.last<.7:return 'Wait before another tap'
   if not game_focused():return 'Star Citizen must be in focus'
   self.last=now
   try:return 'Key sent; verify in cockpit' if self.sender(action) else 'Windows did not accept the key'
   except OSError:return 'Windows did not accept the key'

def send(action):
 if action not in QUICK or QUICK[action] is None or not game_focused():return False
 key,modifier,hold=QUICK[action]
 u=c.WinDLL('user32',use_last_error=True)
 u.GetAsyncKeyState.argtypes=(c.c_int,);u.GetAsyncKeyState.restype=c.c_short
 # Avoid injecting into an active keyboard/mouse combination.
 if any(u.GetAsyncKeyState(v)&0x8000 for v in (0x10,0x11,0x12,0x5b,0x5c)):
  return False
 u.SendInput.argtypes=(w.UINT,c.POINTER(INPUT),c.c_int);u.SendInput.restype=w.UINT
 scans=[(SCAN[key],False)]
 # Extended right ALT and left ALT scancodes.
 modscan=0x38
 def event(scan,up,extended=False):
  flags=8|(2 if up else 0)|(1 if extended else 0)
  return INPUT(1,BODY(key=KEY(0,scan,flags,0,0)))
 def one(scan,up,extended=False):
  x=event(scan,up,extended)
  return u.SendInput(1,c.byref(x),c.sizeof(INPUT))==1
 extended=modifier=='ralt'
 if not game_focused():return False
 held=[]
 try:
  if modifier:
   if not one(modscan,False,extended):return False
   held.append((modscan,extended))
  if not one(SCAN[key],False):return False
  held.append((SCAN[key],False))
  # For SCM/NAV, long press is intentional, never more than 550 ms.
  time.sleep(hold)
  if not game_focused():return False
  return True
 finally:
  for scan,ext in reversed(held):one(scan,True,ext)
