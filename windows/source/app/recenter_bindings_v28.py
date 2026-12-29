"""Flight Nexus v28 local-QA recenter bindings: keyboard + WinMM joystick.
Read-only input polling, local files only. No global hooks or driver changes.
"""
import ctypes
import json
import os
import time
import tkinter as tk
from pathlib import Path

from head_custom_v26.joystick_reader import devices as joystick_devices, buttons as joystick_buttons

DATA = Path(os.environ.get("FLIGHT_NEXUS_DATA_DIR", str(Path.home() / "FlightNexus-V28-Local-QA-User-Data"))) / "head-tracker"
KEY_FILE = DATA / "recenter_keyboard.json"
JOY_FILE = DATA / "recenter_binding.json"

KEY_NAMES = {}
KEY_NAMES.update({i: chr(i) for i in range(0x30, 0x3A)})
KEY_NAMES.update({i: chr(i) for i in range(0x41, 0x5B)})
KEY_NAMES.update({0x60+i: "Num" + str(i) for i in range(10)})
KEY_NAMES.update({0x70+i: "F" + str(i+1) for i in range(24)})
KEY_NAMES.update({0x25: "Left Arrow", 0x26: "Up Arrow",
                  0x27: "Right Arrow", 0x28: "Down Arrow",
                  0x20: "Space", 0x2D: "Insert", 0x2E: "Delete",
                  0x24: "Home", 0x23: "End", 0x21: "Page Up",
                  0x22: "Page Down", 0x6A: "Num*", 0x6B: "Num+",
                  0x6D: "Num-", 0x6E: "Num.", 0x6F: "Num/",
                  0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-",
                  0xBE: ".", 0xBF: "/", 0xC0: "`",
                  0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'"})
MODIFIERS = {"Ctrl": (0x11, 0xA2, 0xA3),
             "Alt": (0x12, 0xA4, 0xA5),
             "Shift": (0x10, 0xA0, 0xA1)}
KEY_CODES = tuple(sorted(KEY_NAMES))


class KeyReader:
    def __init__(self):
        if os.name != "nt":
            raise RuntimeError("Keyboard hotkeys require Windows")
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        self.user32.GetAsyncKeyState.restype = ctypes.c_short

    def down(self, vk):
        return bool(self.user32.GetAsyncKeyState(int(vk)) & 0x8000)

    def down_keys(self):
        return {k for k in KEY_CODES if self.down(k)}

    def active(self, binding):
        if not binding or not self.down(binding["vk"]):
            return False
        for name in binding.get("modifiers", []):
            if not any(self.down(vk) for vk in MODIFIERS[name]):
                return False
        return True

    def modifiers(self):
        return [name for name, keys in MODIFIERS.items()
                if any(self.down(vk) for vk in keys)]


def format_keyboard(binding):
    return "+".join([*binding.get("modifiers", []), KEY_NAMES[binding["vk"]]])


def read_keyboard():
    try:
        doc=json.loads(KEY_FILE.read_text(encoding="utf-8"))
        key=doc["vk"]
        mods=doc.get("modifiers", [])
        if doc.get("schema") == 1 and type(key) is int and key in KEY_NAMES and isinstance(mods, list) and all(m in MODIFIERS for m in mods) and len(mods)==len(set(mods)):
            return {"vk":key, "modifiers":mods}
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def read_joystick():
    try:
        doc=json.loads(JOY_FILE.read_text(encoding="utf-8"))
        dev,btn=doc["winmm_device_id"], doc["physical_button_number"]
        if type(dev) is int and type(btn) is int and 0<=dev<32 and 1<=btn<=32:
            return {"winmm_device_id":dev, "physical_button_number":btn}
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def save_binding(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps({"schema":1, **payload}, indent=2), encoding="utf-8")
    temp.replace(path)


class RecenterBindingEditor:
    """Settings-page capture. Only reads native button state; does not emit game input."""
    def __init__(self, root, on_save=None, *, reader=None, joys=None, joy_buttons=None):
        self.root=root
        self.on_save=on_save
        self.reader=reader or KeyReader()
        self.joys=joys or joystick_devices
        self.joy_buttons=joy_buttons or joystick_buttons
        self.status=tk.StringVar(master=root, value="Choose Bind Keyboard or Bind Joystick.")
        self.keyboard=tk.StringVar(master=root)
        self.joystick=tk.StringVar(master=root)
        self.mode=None
        self.job=None
        self.deadline=0.0
        self.previous_keys=set()
        self.previous_masks={}
        self.joy_inventory=[]
        self.refresh()

    def refresh(self):
        key=read_keyboard()
        joy=read_joystick()
        self.keyboard.set(format_keyboard(key) if key else "Not assigned")
        self.joystick.set(("Device %d / Button %d" % (joy["winmm_device_id"], joy["physical_button_number"])) if joy else "Not assigned")

    def make_panel(self, parent, *, panel, text, muted, accent, button):
        area=tk.Frame(parent,bg=panel,highlightthickness=1,highlightbackground="#334154")
        area.pack(fill="x",pady=8)
        inner=tk.Frame(area,bg=panel,padx=16,pady=12)
        inner.pack(fill="x")
        tk.Label(inner,text="HEAD TRACKER  /  RECENTER CONTROL",bg=panel,fg=accent,
                 font=("Segoe UI",13,"bold"),anchor="w").pack(fill="x",pady=(0,4))
        tk.Label(inner,text="Assign a keyboard key or a joystick button. Both can recenter while tracking is on.",
                 bg=panel,fg=muted,font=("Segoe UI",10),anchor="w",justify="left",
                 wraplength=550).pack(fill="x",pady=(0,9))
        tk.Label(inner,textvariable=self.keyboard,bg=panel,fg=text,font=("Segoe UI",11,"bold"),
                 anchor="w").pack(fill="x")
        row=tk.Frame(inner,bg=panel);row.pack(fill="x",pady=(3,6))
        for label,action in (("BIND KEYBOARD",self.begin_keyboard),("CLEAR KEYBOARD",self.clear_keyboard)):
            b=button(row,label,action);b.configure(font=("Segoe UI",9,"bold"),padx=8,pady=6)
            b.pack(side="left",padx=(0,6))
        tk.Label(inner,textvariable=self.joystick,bg=panel,fg=text,font=("Segoe UI",11,"bold"),
                 anchor="w").pack(fill="x")
        row=tk.Frame(inner,bg=panel);row.pack(fill="x",pady=(3,8))
        for label,action in (("BIND JOYSTICK",self.begin_joystick),("CLEAR JOYSTICK",self.clear_joystick)):
            b=button(row,label,action);b.configure(font=("Segoe UI",9,"bold"),padx=8,pady=6)
            b.pack(side="left",padx=(0,6))
        tk.Label(inner,textvariable=self.status,bg=panel,fg=muted,font=("Segoe UI",9),
                 justify="left",anchor="w",wraplength=550).pack(fill="x")
        self.refresh()

    def _stop(self):
        self.mode=None
        if self.job is not None:
            try: self.root.after_cancel(self.job)
            except tk.TclError: pass
            self.job=None

    def begin_keyboard(self):
        self._stop()
        self.previous_keys=self.reader.down_keys()
        self.mode="keyboard"
        self.deadline=time.monotonic()+12
        self.status.set("Press your keyboard key (optional Ctrl/Alt/Shift). Escape cancels. 12 seconds.")
        self.job=self.root.after(30,self._poll)

    def begin_joystick(self):
        self._stop()
        self.joy_inventory=self.joys()
        if not self.joy_inventory:
            self.status.set("No joystick detected. Reconnect it, then try again.")
            return
        self.previous_masks={idx:self.joy_buttons(idx) or 0 for idx,_,_ in self.joy_inventory}
        self.mode="joystick"
        self.deadline=time.monotonic()+12
        self.status.set("Press the desired joystick button now. 12 seconds.")
        self.job=self.root.after(30,self._poll)

    def _poll(self):
        self.job=None
        mode=self.mode
        if mode is None:
            return
        if time.monotonic()>self.deadline:
            self.mode=None
            self.status.set("Binding timed out. Click Bind to try again.")
            return
        if mode=="keyboard":
            if self.reader.down(0x1B):
                self.mode=None
                self.status.set("Keyboard binding cancelled.")
                return
            down=self.reader.down_keys()
            rising=down-self.previous_keys
            self.previous_keys=down
            if rising:
                vk=next(k for k in KEY_CODES if k in rising)
                payload={"vk":vk,"modifiers":self.reader.modifiers()}
                try:
                    save_binding(KEY_FILE,payload)
                except OSError as exc:
                    self.status.set("Could not save keyboard key: "+str(exc))
                else:
                    self.status.set("Keyboard recenter saved: "+format_keyboard(payload))
                    self.refresh()
                    if self.on_save: self.on_save()
                self.mode=None
                return
        elif mode=="joystick":
            for idx,name,count in self.joy_inventory:
                mask=self.joy_buttons(idx)
                if mask is None: continue
                prev=self.previous_masks.get(idx,mask)
                rising=mask & ~prev
                self.previous_masks[idx]=mask
                for number in range(1,min(int(count),32)+1):
                    if rising & (1 << (number-1)):
                        try:
                            save_binding(JOY_FILE,{"winmm_device_id":idx,
                                                   "physical_button_number":number,
                                                   "device_name":name})
                        except OSError as exc:
                            self.status.set("Could not save joystick button: "+str(exc))
                        else:
                            self.status.set("Joystick recenter saved: device %d, button %d." % (idx,number))
                            self.refresh()
                            if self.on_save: self.on_save()
                        self.mode=None
                        return
        self.job=self.root.after(30,self._poll)

    def clear_keyboard(self):
        self._stop()
        try: KEY_FILE.unlink(missing_ok=True)
        except OSError as exc: self.status.set("Could not clear keyboard: "+str(exc));return
        self.refresh()
        if self.on_save:self.on_save()
        self.status.set("Keyboard Recenter cleared. Joystick assignment preserved.")

    def clear_joystick(self):
        self._stop()
        try: JOY_FILE.unlink(missing_ok=True)
        except OSError as exc:self.status.set("Could not clear joystick: "+str(exc));return
        self.refresh()
        if self.on_save:self.on_save()
        self.status.set("Joystick Recenter cleared. Keyboard assignment preserved.")

    def close(self):
        self._stop()
