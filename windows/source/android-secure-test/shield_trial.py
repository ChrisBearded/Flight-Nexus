"""Opt-in, one-shot local input proof for Star Citizen only."""
from pathlib import Path
import ctypes as c
from ctypes import wintypes as w
import ipaddress,json,os,re,threading,time

ACTIONS={"shield_plus":"plus","shield_minus":"minus"}
class ShieldTrial:
    def __init__(self,profile,local,peer=None,epoch=time.time,focused=None,sender=None):
        self.path=Path(profile)/"mfd_shield_trial.json"
        self.log=Path(profile)/"mfd_shield_trial_result.json"
        self.local=str(local);self.peer=str(peer) if peer else ""
        self.epoch=epoch;self.started=epoch();self.focused=focused or game_focused;self.sender=sender or send_shield_tap
        self.lock=threading.Lock();self.consumed={};self.last_action=0.
    def _armed(self,bind,source):
        if not self.peer or bind!=self.local or source!=self.peer or source==bind:return None
        try:
            data=json.loads(self.path.read_text(encoding="utf-8"))
            ident=data["id"];created=float(data["created"]);remaining=float(data["expires"])-self.epoch()
            if not re.fullmatch(r"[a-f0-9]{32}",ident) or data.get("peer")!=self.peer:return None
            if created < self.started or not 0 < remaining <= 60 or not 0 <= self.epoch()-created < 60:return None
            return ident
        except (OSError,ValueError,TypeError,AttributeError,KeyError):return None
    def available(self,bind,source):
        with self.lock:
            ident=self._armed(bind,source);stage=self.consumed.get(ident,0)
            return ("shield_plus" if stage==0 else "shield_minus") if ident and stage<2 else ""
    def reply(self,result,action,ident=None):
        try:
            tmp=self.log.with_suffix(".tmp")
            tmp.write_text(json.dumps({"result":result,"action":action,"arm":ident}),encoding="utf-8");tmp.replace(self.log)
        except OSError:pass
        return result
    def handle(self,bind,source,action):
        with self.lock:
            ident=self._armed(bind,source)
            if not ident or action not in ACTIONS:return "Not armed on local Wi-Fi"
            stage=self.consumed.get(ident,0)
            if stage>=2 or action!=("shield_plus" if stage==0 else "shield_minus"):return "Tap not allowed in this trial step"
            if self.epoch()-self.last_action<.65:return "Wait before undoing"
            if not self.focused():return self.reply("Star Citizen must be in focus",action,ident)
            self.consumed[ident]=stage+1
            self.last_action=self.epoch()
            try:ok=self.sender(action)
            except OSError:ok=False
            return self.reply("Submitted to Windows" if ok else "Windows did not accept the tap",action,ident)

def game_focused():
    if os.name!="nt":return False
    u=c.WinDLL("user32",use_last_error=True); k=c.WinDLL("kernel32",use_last_error=True)
    u.GetForegroundWindow.restype=w.HWND
    u.GetWindowThreadProcessId.argtypes=(w.HWND,c.POINTER(w.DWORD))
    k.OpenProcess.argtypes=(w.DWORD,w.BOOL,w.DWORD); k.OpenProcess.restype=w.HANDLE
    k.QueryFullProcessImageNameW.argtypes=(w.HANDLE,w.DWORD,w.LPWSTR,c.POINTER(w.DWORD))
    k.CloseHandle.argtypes=(w.HANDLE,)
    hwnd=u.GetForegroundWindow()
    if not hwnd:return False
    pid=w.DWORD();u.GetWindowThreadProcessId(hwnd,c.byref(pid))
    if not pid.value:return False
    handle=k.OpenProcess(0x1000,False,pid.value)
    if not handle:return False
    try:
        name=c.create_unicode_buffer(2048);n=w.DWORD(len(name))
        return bool(k.QueryFullProcessImageNameW(handle,0,name,c.byref(n)) and Path(name.value).name.casefold()=="starcitizen.exe")
    finally:k.CloseHandle(handle)

class KEY(c.Structure):
    _fields_=[("vk",w.WORD),("scan",w.WORD),("flags",w.DWORD),("time",w.DWORD),("extra",w.WPARAM)]
class MOUSE(c.Structure):
    _fields_=[("dx",w.LONG),("dy",w.LONG),("data",w.DWORD),("flags",w.DWORD),("time",w.DWORD),("extra",w.WPARAM)]
class BODY(c.Union):_fields_=[("key",KEY),("mouse",MOUSE)]
class INPUT(c.Structure):_fields_=[("kind",w.DWORD),("body",BODY)]

def send_shield_tap(action):
    if action not in ACTIONS or not game_focused():return False
    u=c.WinDLL("user32",use_last_error=True)
    u.GetAsyncKeyState.argtypes=(c.c_int,);u.GetAsyncKeyState.restype=c.c_short
    if any(u.GetAsyncKeyState(v)&0x8000 for v in (0x10,0x11,0x12,0x5B,0x5C,0x76)):return False
    u.SendInput.argtypes=(w.UINT,c.POINTER(INPUT),c.c_int);u.SendInput.restype=w.UINT
    u.MapVirtualKeyW.argtypes=(w.UINT,w.UINT);u.MapVirtualKeyW.restype=w.UINT
    f7=u.MapVirtualKeyW(0x76,0);alt=u.MapVirtualKeyW(0xA4,0)
    if not f7 or not alt or not game_focused():return False
    steps=[(f7,False),(f7,True)]
    if action=="shield_minus":steps=[(alt,False),*steps,(alt,True)]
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
