"""Optional host-local Flight Deck virtual-button assignments, preview only."""
import json, os, tempfile
from pathlib import Path
from joystick_output import VJoy, ButtonOutput

ACTIONS = ("Flight Ready","Landing Gear","VTOL","Lights","Doors","Call ATC",
           "SCM / NAV","Decoupled","Cruise","Navigation","Skyline","Scanner","Mining Mode","Mining Module 1","Mining Module 2","Mining Module 3","Mining Laser Switch","Salvage Mode","Salvage Fracture","Salvage Disintegration","Salvage Gimbal","Salvage Cycle Modifiers",'Shield Raise Front','Shield Raise Rear','Shield Raise Left','Shield Raise Right','Shield Raise Top','Shield Raise Bottom','Shield Balance')
def path_for(profile):
    return Path(profile)/"flightdeck_joystick_preview.json"
def load(profile):
    try:
        v=json.loads(path_for(profile).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"enabled":False,"bindings":{}}
    if not isinstance(v,dict) or set(v)!={"enabled","bindings"} or type(v["enabled"]) is not bool or not isinstance(v["bindings"],dict):
        raise ValueError("Invalid joystick settings")
    for action, pair in v["bindings"].items():
        if action not in ACTIONS or not isinstance(pair,list) or len(pair)!=2 or any(type(x) is not int for x in pair) or not (1<=pair[0]<=16 and 1<=pair[1]<=128):
            raise ValueError("Invalid joystick binding")
    return v
def save(profile, enabled, bindings):
    p=path_for(profile);p.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=p.parent,prefix="deck-joystick-",suffix=".tmp")
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f: json.dump({"enabled":bool(enabled),"bindings":bindings},f)
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
def driver_path():
    # Only conventional installed SDK locations; no user supplied DLLs.
    for root in (os.environ.get("ProgramW6432"),os.environ.get("ProgramFiles"),os.environ.get("ProgramFiles(x86)")):
        if not root: continue
        for rel in ("vJoy/x64/vJoyInterface.dll","vJoy/SDK/lib/amd64/vJoyInterface.dll","vJoy/vJoyInterface.dll"):
            p=Path(root)/rel
            if p.is_file(): return p
    return None

class Router:
    def __init__(self,profile,default,focused,approved,backend_factory=None):
        self.profile,self.default,self.focused,self.approved=profile,default,focused,approved
        self.backend_factory=backend_factory or (lambda:VJoy(driver_path() or ""))
        self.output=None
    def enabled(self):
        try:return load(self.profile)["enabled"] and bool(self.approved())
        except (OSError,ValueError):return False
    def send(self,action):
        try: config=load(self.profile)
        except (OSError,ValueError):return False
        pair=config["bindings"].get(action)
        if pair is None:return self.default(action)
        if not self.enabled() or not self.focused():return False
        try:
            if self.output is None:self.output=ButtonOutput(self.backend_factory(),self.focused,self.enabled)
            return self.output.tap(*pair)
        except (OSError,ValueError,AttributeError):return False
