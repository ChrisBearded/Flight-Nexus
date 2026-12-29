"""Read-only Windows idle sampler, used only by opt-in owner preview."""
import ctypes as C
from ctypes import wintypes as W
from time import monotonic
import json, os, threading, time
from idle_estimate import Estimate, Stick

def session_is_live(profile):
    try:
        with (profile/'flightdeck_all_states_preview.json').open(encoding='utf-8') as f:
            raw=f.read(8193)
        if len(raw)>8192:return False
        data=json.loads(raw)
        stamp=data.get('t')
        return data.get('v')==3 and type(stamp) is int and 0<=time.time()*1000-stamp<=2500 and data.get('actor') in ('on_foot','seated','eva')
    except (ValueError,OSError,AttributeError):return False

class RDevice(C.Structure):
    _fields_=[('page',W.USHORT),('usage',W.USHORT),('flags',W.DWORD),('target',W.HWND)]
class Header(C.Structure):
    _fields_=[('kind',W.DWORD),('size',W.DWORD),('device',W.HANDLE),('word',W.WPARAM)]
class Joy(C.Structure):
    _fields_=[(key,W.DWORD) for key in ('size','flags','x','y','z','r','u','v','buttons','button_number','pov','reserved1','reserved2')]
LRESULT=C.c_ssize_t
WNDPROC=C.WINFUNCTYPE(LRESULT,W.HWND,W.UINT,W.WPARAM,W.LPARAM) if os.name=='nt' else None

def input_edge(packet):
    h=C.sizeof(Header)
    if len(packet)<h+16:return None
    header=Header.from_buffer_copy(packet)
    if header.size!=len(packet) or not header.device:return None
    device=int(header.device)
    if header.kind==1:
        vkey=int.from_bytes(packet[h+6:h+8],'little')
        if vkey in {0,0xff,9,16,17,18,20,27,91,92,144,145,160,161,162,163,164,165}:
            return None
        flags=int.from_bytes(packet[h+2:h+4],'little')
        return (device,1,vkey),not (flags&1)
    if header.kind==0 and len(packet)>=h+24:
        buttons=int.from_bytes(packet[h+4:h+6],'little')
        for bit in (0,2,4,6,8):
            if buttons&(1<<bit):return (device,0,bit),True
            if buttons&(1<<(bit+1)):return (device,0,bit),False
    return None

class InputGate:
    def __init__(self):
        self.down=set()
        self.quiet_until=0.
    def focus_changed(self,now):
        self.down.clear()
        self.quiet_until=now+.65
    def packet(self,packet,now):
        edge=input_edge(packet)
        if edge is None:return False
        key,down=edge
        if not down:
            self.down.discard(key)
            return False
        fresh=key not in self.down
        if len(self.down)<512:self.down.add(key)
        return fresh and now>=self.quiet_until


class Sampler:
    def __init__(self, session, focused):
        self.focused=focused
        self.session=session
        self.clock=Estimate()
        self.lock=threading.Lock()
        self.ready=threading.Event()
        self.hwnd=None;self.thread=None;self.ok=False
    def payload(self):
        if not self.ok:return None
        with self.lock:return self.clock.payload()
    def start(self):
        if os.name!='nt':return self.close
        self.thread=threading.Thread(target=self._run,name='fd-owner-idle',daemon=True)
        self.thread.start()
        self.ready.wait(2)
        return self.close
    def close(self):
        hwnd=self.hwnd
        if hwnd:self.post(hwnd,0x0010,0,0)
        if self.thread:self.thread.join(2)
    def _run(self):
        try:self._windows()
        except Exception:self.ready.set()
        finally:self.ok=False;self.hwnd=None

    def _windows(self):
        u=C.WinDLL('user32',use_last_error=True);winmm=C.WinDLL('winmm')
        def api(dll,name,typ,*args):
            f=getattr(dll,name);f.restype=typ;f.argtypes=args;return f
        create=api(u,'CreateWindowExW',W.HWND,W.DWORD,W.LPCWSTR,W.LPCWSTR,W.DWORD,C.c_int,C.c_int,C.c_int,C.c_int,W.HWND,W.HMENU,W.HINSTANCE,W.LPVOID)
        destroy=api(u,'DestroyWindow',W.BOOL,W.HWND)
        post_quit=api(u,'PostQuitMessage',None,C.c_int)
        self.post=api(u,'PostMessageW',W.BOOL,W.HWND,W.UINT,W.WPARAM,W.LPARAM)
        setproc=api(u,'SetWindowLongPtrW',C.c_void_p,W.HWND,C.c_int,C.c_void_p)
        call=api(u,'CallWindowProcW',LRESULT,C.c_void_p,W.HWND,W.UINT,W.WPARAM,W.LPARAM)
        register=api(u,'RegisterRawInputDevices',W.BOOL,C.POINTER(RDevice),W.UINT,W.UINT)
        raw=api(u,'GetRawInputData',W.UINT,W.HANDLE,W.UINT,W.LPVOID,C.POINTER(W.UINT),W.UINT)
        set_timer=api(u,'SetTimer',C.c_size_t,W.HWND,C.c_size_t,W.UINT,C.c_void_p)
        get=api(u,'GetMessageW',C.c_int,C.POINTER(W.MSG),W.HWND,W.UINT,W.UINT)
        dispatch=api(u,'DispatchMessageW',LRESULT,C.POINTER(W.MSG))
        front=api(u,'GetForegroundWindow',W.HWND)
        joy=api(winmm,'joyGetPosEx',W.UINT,W.UINT,C.POINTER(Joy))
        count=api(winmm,'joyGetNumDevs',W.UINT)()
        preallocated=C.create_string_buffer(128)
        window=None;focused=False;live=False;front_handle=None
        next_session=0.;next_inventory=0.;ids=[];gate=InputGate()
        old=None
        def callback(h,msg,w,l):
            nonlocal focused,live,front_handle,next_session,next_inventory,ids
            try:
                if msg==0x0010:
                    destroy(h);return 0
                if msg==0x0002:
                    post_quit(0);return 0
                if msg==0x0113:
                    now=monotonic()
                    if now>=next_session:
                        live=self.session();next_session=now+.75
                    hwnd=front()
                    if hwnd!=front_handle:
                        front_handle=hwnd;focused=bool(hwnd and self.focused());gate.focus_changed(now)
                    samples=[]
                    if focused and live:
                        scan=now>=next_inventory
                        for idx in (range(min(count,16)) if scan else ids):
                            j=Joy();j.size=C.sizeof(Joy);j.flags=0x00ff
                            if joy(idx,C.byref(j))==0:
                                samples.append((idx,Stick((j.x,j.y,j.z,j.r,j.u,j.v),j.buttons,j.pov)))
                        if scan:
                            ids=[i for i,_ in samples];next_inventory=now+5
                    with self.lock:self.clock.tick(now,session=live,focused=focused,sticks=samples)
                    return 0
                if msg==0x00ff and live and focused and front()==front_handle:
                    size=W.UINT(len(preallocated))
                    got=raw(l,0x10000003,preallocated,C.byref(size),C.sizeof(Header))
                    if 0<got<=len(preallocated) and gate.packet(preallocated.raw[:got],monotonic()):
                        with self.lock:
                            self.clock.latest=monotonic();self.clock.epoch+=1
            except (ValueError,OSError,TypeError):
                pass
            return call(old,h,msg,w,l) if old else 0
        fn=WNDPROC(callback)
        h=create(0,'STATIC','Flight Deck idle estimate',0,0,0,0,0,W.HWND(-3),None,None,None)
        if not h:raise C.WinError(C.get_last_error())
        self.hwnd=h
        old=setproc(h,-4,C.cast(fn,C.c_void_p))
        if not old:destroy(h);raise C.WinError(C.get_last_error())
        devices=(RDevice*2)(RDevice(1,2,0x100,h),RDevice(1,6,0x100,h))
        try:
            if not register(devices,2,C.sizeof(RDevice)) or not set_timer(h,1,100,None):
                raise C.WinError(C.get_last_error())
            self.ok=True;self.ready.set()
            message=W.MSG()
            while get(C.byref(message),None,0,0)>0:dispatch(C.byref(message))
        finally:
            self.ok=False
            removals=(RDevice*2)(RDevice(1,2,1,None),RDevice(1,6,1,None))
            register(removals,2,C.sizeof(RDevice))
            if self.hwnd:destroy(h)
