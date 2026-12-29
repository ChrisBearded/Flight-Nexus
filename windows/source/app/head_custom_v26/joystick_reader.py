"""Read-only legacy Windows joystick availability (no driver changes or game input).
This MAY NOT enumerate every DirectInput device; fall back to in-app Recenter.
"""
import ctypes as C
from ctypes import wintypes as W

class JOYINFOEX(C.Structure):
    _fields_ = [("dwSize", W.DWORD), ("dwFlags", W.DWORD),
                ("dwXpos", W.DWORD), ("dwYpos", W.DWORD),
                ("dwZpos", W.DWORD), ("dwRpos", W.DWORD),
                ("dwUpos", W.DWORD), ("dwVpos", W.DWORD),
                ("dwButtons", W.DWORD), ("dwButtonNumber", W.DWORD),
                ("dwPOV", W.DWORD), ("dwReserved1", W.DWORD),
                ("dwReserved2", W.DWORD)]

class JOYCAPSW(C.Structure):
    _fields_ = [("wMid", W.WORD), ("wPid", W.WORD), ("szPname", W.WCHAR * 32),
                ("wXmin", W.UINT), ("wXmax", W.UINT),
                ("wYmin", W.UINT), ("wYmax", W.UINT),
                ("wZmin", W.UINT), ("wZmax", W.UINT),
                ("wNumButtons", W.UINT), ("wPeriodMin", W.UINT), ("wPeriodMax", W.UINT),
                ("wRmin", W.UINT), ("wRmax", W.UINT),
                ("wUmin", W.UINT), ("wUmax", W.UINT),
                ("wVmin", W.UINT), ("wVmax", W.UINT),
                ("wCaps", W.UINT), ("wMaxAxes", W.UINT),
                ("wNumAxes", W.UINT), ("wMaxButtons", W.UINT),
                ("szRegKey", W.WCHAR * 32), ("szOEMVxD", W.WCHAR * 260)]

def devices():
    if not hasattr(C, "windll"):
        return []
    winmm = C.windll.winmm
    found = []
    for idx in range(min(32, winmm.joyGetNumDevs())):
        cap = JOYCAPSW()
        if winmm.joyGetDevCapsW(idx, C.byref(cap), C.sizeof(cap)) == 0:
            found.append((idx, cap.szPname, cap.wNumButtons))
    return found

def buttons(device_index):
    info = JOYINFOEX()
    info.dwSize = C.sizeof(info)
    info.dwFlags = 0x80  # JOY_RETURNBUTTONS
    if C.windll.winmm.joyGetPosEx(int(device_index), C.byref(info)) != 0:
        return None
    return int(info.dwButtons)

def physical_button_pressed(buttons_bitmask, physical_number):
    if buttons_bitmask is None or not 1 <= physical_number <= 32:
        return False
    return bool(buttons_bitmask & (1 << (physical_number - 1)))

if __name__ == "__main__":
    print("Read-only joystick inventory:", devices())
    for index, name, button_count in devices():
        print("ID", index, "Name", name, "Buttons", button_count,
              "Button 15 current state:", physical_button_pressed(buttons(index), 15))
