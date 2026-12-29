"""Keep a managed Flight Deck helper tied to the exact Windows parent."""
import ctypes as c
from ctypes import wintypes as w
import os
import threading

_k = c.WinDLL('kernel32', use_last_error=True)
def _api(name, result, *args):
    fn = getattr(_k, name)
    fn.argtypes, fn.restype = args, result
    return fn
_current = _api('GetCurrentProcess', w.HANDLE)
_times = _api('GetProcessTimes', w.BOOL, w.HANDLE, *([c.POINTER(w.FILETIME)] * 4))
_open = _api('OpenProcess', w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
_wait = _api('WaitForSingleObject', w.DWORD, w.HANDLE, w.DWORD)
_close = _api('CloseHandle', w.BOOL, w.HANDLE)

def _created(handle):
    a, b, d, e = (w.FILETIME() for _ in range(4))
    if not _times(handle, c.byref(a), c.byref(b), c.byref(d), c.byref(e)):
        raise c.WinError(c.get_last_error())
    return (a.dwHighDateTime << 32) | a.dwLowDateTime

def watch_owner(pid, created):
    if pid <= 0 or created <= 0 or pid != os.getppid():
        raise RuntimeError('Flight Deck owner does not match its launcher.')
    handle = _open(0x00100000 | 0x1000, False, pid)
    if not handle:
        raise c.WinError(c.get_last_error())
    try:
        if _created(handle) != created or _wait(handle, 0) != 258:
            raise RuntimeError('Flight Nexus already exited.')
        def guard():
            try:
                _wait(handle, 0xffffffff)
            finally:
                _close(handle)
            # The owner is gone, so release the sockets even if a command is blocked.
            os._exit(0)
        threading.Thread(target=guard, name='FlightDeckOwnerGuard', daemon=True).start()
    except BaseException:
        _close(handle)
        raise
