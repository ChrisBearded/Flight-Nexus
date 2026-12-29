import ctypes,sys,time,threading,atexit
from windows_keys import INPUT,build_key_event_specs,make_keyboard_input,parse_hold_binding,validate_win32_input_layout

def key_sender(binding,method):
    keys=parse_hold_binding(binding)
    if sys.platform!="win32":raise RuntimeError("Windows required.")
    from ctypes import wintypes
    validate_win32_input_layout()
    u=ctypes.WinDLL("user32",use_last_error=True)
    u.MapVirtualKeyW.argtypes=(wintypes.UINT,wintypes.UINT)
    u.MapVirtualKeyW.restype=wintypes.UINT
    u.SendInput.argtypes=(wintypes.UINT,ctypes.POINTER(INPUT),ctypes.c_int)
    u.SendInput.restype=wintypes.UINT
    vk,scan,flags,_=build_key_event_specs(keys,method,lambda k:u.MapVirtualKeyW(k,4))[0]
    def send(up):
        inp=make_keyboard_input(vk,scan,flags,up)
        if u.SendInput(1,ctypes.byref(inp),ctypes.sizeof(inp))!=1:
            raise OSError("Windows rejected key "+("release" if up else "press"))
    return send

class HoldController:
    """One continuous hold; shared output lock excludes other keyboard senders.
    Key-up is attempted even when focus has moved. Watchdog runs off the UI thread.
    """
    def __init__(self,lock,notify=lambda msg:None,sender=key_sender,clock=time.monotonic):
        self.lock=lock;self.notify=notify;self.sender=sender;self.clock=clock
        self.guard=threading.RLock();self.job=None
        atexit.register(self.stop_all)
    def active(self):
        with self.guard:return self.job[0] if self.job else None
    def start(self,cid,binding,method,allowed):
        with self.guard:
            if self.job or not allowed() or not self.lock.acquire(blocking=False):return False
            try:
                send=self.sender(binding,method)
                if not allowed():self.lock.release();return False
                send(False)
            except Exception:
                self.lock.release();raise
            self.job=(cid,send)
            deadline=self.clock()+300
        def watch():
            try:
                while True:
                    with self.guard:
                        if not self.job or self.job[1] is not send:return
                        if not allowed() or self.clock()>=deadline:
                            if self.stop_all():return
                    time.sleep(.1)
            except Exception:self.stop_all()
        threading.Thread(target=watch,daemon=True,name="flight-nexus-hold-watchdog").start()
        return True
    def stop(self,cid):
        with self.guard:
            if not self.job or self.job[0]!=cid:return False
            return self.stop_all()
    def stop_all(self):
        with self.guard:
            if not self.job:return False
            cid,send=self.job
            for _ in range(3):
                try:send(True);break
                except Exception:time.sleep(.025)
            else:
                self.notify("HOLD RELEASE FAILED: press and release the physical key; retry Stop Movement.")
                return False
            self.job=None
            self.lock.release()
            self.notify("HOLD RELEASED: "+cid)
            return True
