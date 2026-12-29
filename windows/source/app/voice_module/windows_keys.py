"""Windows SendInput keyboard driver with scancode support and focus diagnostics.

This sends ordinary key down/up events to the foreground app. It does not
interact with game memory, inject into a process, or bypass input restrictions.
"""
from __future__ import annotations
import sys
import time
import ctypes

SPECIAL = {
    "SPACE": 0x20, "TAB": 0x09, "ENTER": 0x0D, "ESC": 0x1B,
    "ESCAPE": 0x1B, "BACKSPACE": 0x08, "DELETE": 0x2E,
    "INSERT": 0x2D, "HOME": 0x24, "END": 0x23,
    "PAGEUP": 0x21, "PAGEDOWN": 0x22,
    "UP": 0x26, "DOWN": 0x28, "LEFT": 0x25, "RIGHT": 0x27,
    "CAPSLOCK": 0x14, "NUMLOCK": 0x90, "SCROLLLOCK": 0x91,
    "BACKSLASH": 0xDC, "SEMICOLON": 0xBA, "APOSTROPHE": 0xDE,
    "COMMA": 0xBC, "PERIOD": 0xBE, "SLASH": 0xBF,
    "MINUS": 0xBD, "EQUALS": 0xBB, "BACKTICK": 0xC0,
    "[": 0xDB, "]": 0xDD, "\\": 0xDC, ";": 0xBA,
    "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF,
    "-": 0xBD, "=": 0xBB, "`": 0xC0,
}
MODIFIERS = {"CTRL": 0x11, "CONTROL": 0x11, "ALT": 0x12, "SHIFT": 0x10}
SIDED_MODIFIERS = {"LEFT SHIFT":0xA0,"RIGHT SHIFT":0xA1,"LEFT CTRL":0xA2,"RIGHT CTRL":0xA3,"LEFT ALT":0xA4,"RIGHT ALT":0xA5}
SIDED_ALIASES = {"LSHIFT":"LEFT SHIFT","RSHIFT":"RIGHT SHIFT","LCTRL":"LEFT CTRL","RCTRL":"RIGHT CTRL","LALT":"LEFT ALT","RALT":"RIGHT ALT","LEFT CONTROL":"LEFT CTRL","RIGHT CONTROL":"RIGHT CTRL"}
# Physical E0-prefixed keys, including navigation cluster and NumLock.
EXTENDED_VKS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x90}


def parse_hotkey(value: str) -> list[int]:
    tokens = [x.strip().upper() for x in value.split("+")]
    if not tokens or not all(tokens):
        raise ValueError("Assign a valid hotkey (examples: Tab, Shift, Alt, Ctrl+G).")
    result = []
    for i, part in enumerate(tokens):
        part=SIDED_ALIASES.get(part,part)
        if part in SIDED_MODIFIERS:
            if len(tokens)!=1:raise ValueError("Left/right modifiers must be assigned alone; use Ctrl, Alt or Shift for shortcuts.")
            result.append(SIDED_MODIFIERS[part])
        elif part in MODIFIERS:
            result.append(MODIFIERS[part])
        elif len(part) == 1 and part.isascii() and part.isalnum():
            result.append(ord(part))
        elif part in SPECIAL:
            result.append(SPECIAL[part])
        elif part.startswith("F") and part[1:].isdigit() and 1 <= int(part[1:]) <= 24:
            result.append(0x70 + int(part[1:]) - 1)
        elif part.startswith("NUM") and part[3:].isdigit() and 0 <= int(part[3:]) <= 9:
            result.append(0x60 + int(part[3:]))
        else:
            raise ValueError(f"Unknown key '{part}'. Example: Ctrl+Alt+G, N, F4, Num8")
        if i < len(tokens) - 1 and result[-1] not in MODIFIERS.values():
            raise ValueError("Only Ctrl, Alt, and Shift may precede the main key.")
    # Standalone Shift, Ctrl or Alt is intentional: certain Star Citizen
    # actions use a modifier key by itself, without a second key.
    if len(result) > 1 and result[-1] in MODIFIERS.values():
        raise ValueError("Only a single modifier may be used alone; combined hotkeys need a main key.")
    if len(set(result)) != len(result):
        raise ValueError("Duplicate key in hotkey.")
    return result

def parse_hold_binding(value: str) -> list[int]:
    # One physical letter/number or modifier only. No chord, mouse or toggles.
    keys=parse_hotkey(value.strip())
    if len(keys)!=1 or not (0x30<=keys[0]<=0x39 or 0x41<=keys[0]<=0x5A or keys[0] in MODIFIERS.values() or keys[0] in SIDED_MODIFIERS.values()):
        raise ValueError("Continuous hold requires one letter, number, Shift, Ctrl or Alt key.")
    return keys


# Mouse bindings are intentionally independent from keyboard scan codes.
# Never automate a mouse click unless the Star Citizen window is foreground.
MOUSE_FLAGS = {
    "Mouse Left":   (0x0002, 0x0004, 0),
    "Mouse Right":  (0x0008, 0x0010, 0),
    "Mouse Middle": (0x0020, 0x0040, 0),
    "Mouse X1":     (0x0080, 0x0100, 1),
    "Mouse X2":     (0x0080, 0x0100, 2),
}
_MOUSE_NAMES = {
    "mouseleft":"Mouse Left", "leftclick":"Mouse Left", "lmb":"Mouse Left",
    "mouse1":"Mouse Left", "mouseright":"Mouse Right", "rightclick":"Mouse Right",
    "rmb":"Mouse Right", "mouse2":"Mouse Right", "mousemiddle":"Mouse Middle",
    "middleclick":"Mouse Middle", "mmb":"Mouse Middle", "mouse3":"Mouse Middle",
    "mousex1":"Mouse X1", "mouse4":"Mouse X1", "mousex2":"Mouse X2",
    "mouse5":"Mouse X2",
}


def mouse_binding(value: str) -> str | None:
    if not isinstance(value,str):
        return None
    return _MOUSE_NAMES.get(value.strip().lower().replace(" ","").replace("-","").replace("_",""))


def is_mouse_binding(value: str) -> bool:
    return mouse_binding(value) is not None


def parse_action_binding(value: str):
    """Validate either a normal keyboard hotkey or an allowed mouse button."""
    mouse=mouse_binding(value)
    return mouse if mouse is not None else parse_hotkey(value)


def focused_window_title() -> str:
    if sys.platform != "win32":
        return ""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    hwnd = user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(1024)
    user32.GetWindowTextW(hwnd, buf, 1024)
    return buf.value


def focused_process_name() -> str:
    if sys.platform != "win32":
        return ""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
    if not pid.value:
        return ""
    handle = kernel32.OpenProcess(0x1000, False, pid.value)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(2048)
        size = wintypes.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value.replace('\\', '/').split('/')[-1]
        return ""
    finally:
        kernel32.CloseHandle(handle)


def is_star_citizen_focused() -> bool:
    name = focused_window_title().lower().replace(" ", "")
    if "starcitizen" in name:
        return True
    try:
        return "starcitizen" in focused_process_name().lower().replace(" ", "")
    except OSError:
        return False


def input_block_reason(command: str, binding: str, test_mode: bool,
                       game_only: bool, in_game: bool) -> str | None:
    """Pure helper: surface the specific reason a recognized command is blocked."""
    if test_mode:
        return "TEST MODE ON: Recognition only; keys are deliberately disabled. Uncheck TEST MODE and save settings."
    if game_only and not in_game:
        return "GAME NOT FOCUSED: Activate Star Citizen, or disable the game-only restriction for a safe desktop test."
    if not binding.strip():
        return f"NO KEYBIND: Assign and save a keyboard shortcut for '{command}'."
    return None


def build_key_event_specs(keys: list[int], method: str, map_vk=None) -> list[tuple[int, int, int, bool]]:
    """(vk, scancode, flags, key-up) specs; pure and testable off Windows."""
    if method not in ('scancode', 'virtual'):
        raise ValueError(f'Unsupported keyboard method: {method}')
    specs = []
    for key in keys:
        if method == 'scancode':
            if map_vk is None:
                raise ValueError('Scan-code conversion is unavailable.')
            mapped = int(map_vk(key))
            if not mapped:
                raise ValueError(f'Windows could not map key 0x{key:02X} to a hardware scan code.')
            scan = mapped & 0xFF
            extended = (mapped >> 8) == 0xE0 or key in EXTENDED_VKS
            flags = 0x0008 | (0x0001 if extended else 0)  # SCANCODE | EXTENDEDKEY
            specs.append((0, scan, flags, False))
        else:
            specs.append((key, 0, 0, False))
    return specs


# Win32 INPUT is a tagged union of mouse, keyboard and hardware input.
# ALL THREE union branches must be present: on Windows x64 MOUSEINPUT is
# 32 bytes, making INPUT 40 bytes (28 on x86). If only KEYBDINPUT is
# declared, ctypes builds a 32-byte INPUT and SendInput returns error 87.
WORD = ctypes.c_uint16
DWORD = ctypes.c_uint32
LONG = ctypes.c_int32
ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", LONG), ("dy", LONG), ("mouseData", DWORD),
                ("dwFlags", DWORD), ("time", DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", WORD), ("wScan", WORD), ("dwFlags", DWORD),
                ("time", DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", DWORD), ("wParamL", WORD), ("wParamH", WORD)]


class INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", DWORD), ("u", INPUT_UNION)]


def validate_win32_input_layout() -> None:
    # Windows ABI is independent of the Python platform doing static testing.
    expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
    if ctypes.sizeof(INPUT) != expected:
        raise RuntimeError(
            f'Invalid Win32 INPUT layout: {ctypes.sizeof(INPUT)} bytes; expected {expected}. '
            'Keyboard simulation cannot start until the structure matches Windows.')


def make_keyboard_input(vk: int, scan: int, flags: int, up: bool) -> INPUT:
    return INPUT(type=1, u=INPUT_UNION(ki=KEYBDINPUT(
        vk, scan, flags | (0x0002 if up else 0), 0, 0)))


def mouse_event_spec(name: str, up: bool) -> tuple[int,int]:
    """Pure mapping to MOUSEINPUT flags and X-button code."""
    canonical = mouse_binding(name)
    if canonical is None:
        raise ValueError("Unknown mouse button. Choose Mouse Left/Right/Middle/X1/X2.")
    down_flags, up_flags, data = MOUSE_FLAGS[canonical]
    return (up_flags if up else down_flags), data


def make_mouse_input(name: str, up: bool) -> INPUT:
    flags, data = mouse_event_spec(name,up)
    return INPUT(type=0, u=INPUT_UNION(mi=MOUSEINPUT(0,0,data,flags,0,0)))


def press_mouse_button(text: str, hold: float = 0.09, *,
                       send=None, focused=None, sleep=None) -> None:
    """Inject a bounded click ONLY with Star Citizen foreground. Always release."""
    name = mouse_binding(text)
    if not name:
        raise ValueError("Unknown mouse binding")
    if sys.platform != "win32":
        raise RuntimeError("Mouse input requires Windows.")
    validate_win32_input_layout()
    focus = focused if focused is not None else is_star_citizen_focused
    if not focus():
        raise RuntimeError("MOUSE BLOCKED: Star Citizen must be the foreground window.")
    delay = sleep or time.sleep
    if send is None:
        from ctypes import wintypes
        user32=ctypes.WinDLL("user32",use_last_error=True)
        user32.SendInput.argtypes=(wintypes.UINT,ctypes.POINTER(INPUT),ctypes.c_int)
        user32.SendInput.restype=wintypes.UINT
        def send(item):
            ctypes.set_last_error(0)
            sent=user32.SendInput(1,ctypes.byref(item),ctypes.sizeof(item))
            if sent!=1:
                raise OSError("Windows rejected mouse event: "+str(ctypes.get_last_error()))
    pressed=False
    try:
        send(make_mouse_input(name,False))
        pressed=True
        delay(max(0.04,min(float(hold),5.0)))
    finally:
        if pressed:
            send(make_mouse_input(name,True))


def press_hotkey(text: str, hold: float = 0.09, method: str = 'scancode') -> None:
    """Send one configured shortcut to the *foreground* Windows application.

    'scancode' uses keyboard hardware scan codes (typically more compatible
    with games); 'virtual' retains the previous build's VK behavior.
    A successful SendInput call means Windows accepted events, NOT that the
    target game consumed or acted upon them.
    """
    if is_mouse_binding(text):
        press_mouse_button(text, hold=hold)
        return
    if sys.platform != "win32":
        raise RuntimeError("Sending keyboard input requires Windows.")
    from ctypes import wintypes
    validate_win32_input_layout()
    keys = parse_hotkey(text)
    user32 = ctypes.WinDLL('user32', use_last_error=True)

    send_input = user32.SendInput
    send_input.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
    send_input.restype = wintypes.UINT
    user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
    user32.MapVirtualKeyW.restype = wintypes.UINT

    def send(vk: int, scan: int, flags: int, up: bool) -> None:
        inp = make_keyboard_input(vk, scan, flags, up)
        ctypes.set_last_error(0)
        count = send_input(1, ctypes.byref(inp), ctypes.sizeof(inp))
        if count != 1:
            err = ctypes.get_last_error()
            raise OSError(f'Windows SendInput accepted 0/1 keyboard events (error {err}). '
                          'Check Windows input permissions if this persists; error 87 indicates '
                          'an invalid SendInput parameter or structure size.')

    specs = build_key_event_specs(keys, method, lambda vk: user32.MapVirtualKeyW(vk, 4))
    pressed = []
    try:
        for vk, scan, flags, _ in specs:
            send(vk, scan, flags, False)
            pressed.append((vk, scan, flags))
            time.sleep(0.025)
        time.sleep(max(0.01, float(hold)))
    finally:
        for vk, scan, flags in reversed(pressed):
            send(vk, scan, flags, True)
            time.sleep(0.02)
