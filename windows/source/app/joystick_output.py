"""Local-only vJoy button output prototype. No driver installation or game access."""
import ctypes as C
import os
from pathlib import Path
import threading
import time

class VJoy:
    def __init__(self, dll_path):
        # Require an explicit absolute SDK DLL path, never search the working directory.
        path = Path(dll_path)
        if not path.is_absolute() or path.name.lower() != "vjoyinterface.dll" or not path.is_file():
            raise OSError("vJoy SDK DLL not installed/configured")
        d = self.dll = C.CDLL(str(path))
        for name, args, result in (
            ("vJoyEnabled", [], C.c_int),
            ("GetVJDStatus", [C.c_uint], C.c_int),
            ("GetVJDButtonNumber", [C.c_uint], C.c_int),
            ("AcquireVJD", [C.c_uint], C.c_int),
            ("RelinquishVJD", [C.c_uint], None),
            ("SetBtn", [C.c_int, C.c_uint, C.c_ubyte], C.c_int),
        ):
            f = getattr(d, name)
            f.argtypes, f.restype = args, result
        if not d.vJoyEnabled():
            raise OSError("vJoy driver unavailable")
    def count(self, device):
        return self.dll.GetVJDButtonNumber(device)
    def acquire(self, device):
        return self.dll.GetVJDStatus(device) == 1 and bool(self.dll.AcquireVJD(device))
    def set_button(self, device, button, down):
        return bool(self.dll.SetBtn(int(down), device, button))
    def release(self, device):
        self.dll.RelinquishVJD(device)

class ButtonOutput:
    """Only one bounded tap per explicit request; fail closed; no queue."""
    def __init__(self, backend, focused, enabled, sleep=time.sleep):
        self.backend, self.focused, self.enabled = backend, focused, enabled
        self.sleep, self.lock = sleep, threading.Lock()
        self.fault = False
    def tap(self, device, button, hold=.08):
        if hold not in (.08,.55):return False
        if type(device) is not int or type(button) is not int:
            return False
        if not (1 <= device <= 16 and 1 <= button <= 128):
            return False
        if not self.lock.acquire(False):
            return False
        acquired = attempted = sent = released = False
        try:
            if self.fault or not self.enabled() or not self.focused():
                return False
            if button > self.backend.count(device) or not self.backend.acquire(device):
                return False
            acquired = True
            if not self.enabled() or not self.focused():
                return False
            attempted = True
            sent = self.backend.set_button(device, button, True)
            if sent:
                self.sleep(hold)
        except Exception:
            sent = False
        finally:
            if attempted:
                try:
                    released = self.backend.set_button(device, button, False)
                except Exception:
                    released = False
                if not released:
                    self.fault = True
            if acquired:
                try:
                    self.backend.release(device)
                except Exception:
                    self.fault = True
            self.lock.release()
        return bool(sent and released and not self.fault)
