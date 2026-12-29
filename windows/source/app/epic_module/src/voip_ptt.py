"""Optional Windows keyboard simulation for user-configured VOIP PTT.

Only sends Caps Lock, and only when explicitly enabled with virtual cable
routing. It does not alter game files, VOIP devices, or music controls.
Applications can ignore synthetic events, so verify with another player.
"""
import ctypes
import sys

CAPS_LOCK = 0x14
KEYUP = 0x0002

class CapsLockPTT:
    def __init__(self):
        self.held = False
        self.was_on = False

    def press(self):
        if self.held:
            return
        if sys.platform != 'win32':
            raise OSError('Auto PTT requires Windows.')
        user32 = ctypes.windll.user32
        self.was_on = bool(user32.GetKeyState(CAPS_LOCK) & 1)
        user32.keybd_event(CAPS_LOCK, 0, 0, 0)
        self.held = True

    def release(self):
        if not self.held:
            return
        self.held = False
        user32 = ctypes.windll.user32
        user32.keybd_event(CAPS_LOCK, 0, KEYUP, 0)
        # Caps Lock is a toggle key. Restore its previous typing state.
        if bool(user32.GetKeyState(CAPS_LOCK) & 1) != self.was_on:
            user32.keybd_event(CAPS_LOCK, 0, 0, 0)
            user32.keybd_event(CAPS_LOCK, 0, KEYUP, 0)
