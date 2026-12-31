"""Unified host-local input configuration; no game file writes."""
import json, os, tempfile, string
from pathlib import Path
from deck_joystick_bindings import ACTIONS, load as old_load, driver_path, Router as OldRouter
from joystick_output import VJoy,ButtonOutput

KEYS=tuple(string.ascii_uppercase+string.digits)+tuple('F'+str(i) for i in range(1,13))+('SPACE','TAB','ENTER','BACKSPACE','-','=',',','.','/',';','[',']')+tuple('NUMPAD'+str(i) for i in range(10))
MODIFIERS=('None','Left Alt','Right Alt','Left Ctrl','Right Ctrl','Left Shift','Right Shift')
MOUSE=('Left','Right','Middle','X1','X2')
DEFAULTS={'Flight Ready':('R','Right Alt'),'Landing Gear':('N','None'),'VTOL':('K','None'),'Lights':('L','None'),'Doors':('-','None'),'Call ATC':('N','Left Alt'),'SCM / NAV':('B','None'),'Decoupled':('C','None'),'Cruise':('C','Left Alt'),'Navigation':('F1','None'),'Skyline':('F2','None'),'Scanner':('TAB','None'),'Mining Mode':('M','None'),'Mining Module 1':('1','Left Alt'),'Mining Module 2':('2','Left Alt'),'Mining Module 3':('3','Left Alt'),'Mining Laser Switch':(None,'None'),'Salvage Mode':('M','None'),'Salvage Fracture':('W','Right Alt'),'Salvage Disintegration':('S','Right Alt'),'Salvage Gimbal':('G','None'),'Salvage Cycle Modifiers':(None,'None'),'Shield Raise Front':(None,'None'),'Shield Raise Rear':(None,'None'),'Shield Raise Left':(None,'None'),'Shield Raise Right':(None,'None'),'Shield Raise Top':(None,'None'),'Shield Raise Bottom':(None,'None'),'Shield Balance':(None,'None')}

def path_for(profile):return Path(profile)/'flightdeck_universal_preview.json'
def default_binding(a):
    if a=='Mining Laser Switch':return ['Mouse','Left','Left Alt']
    if a=='Salvage Cycle Modifiers':return ['Mouse','Right']
    k,m=DEFAULTS[a];return ['Unassigned'] if k is None else ['Keyboard',k,m]
def keyboard(b):return isinstance(b,list) and len(b)==3 and b[0]=='Keyboard' and b[1] in KEYS and b[2] in MODIFIERS
def effective(v,a):return v['bindings'].get(a,default_binding(a))
def validate(v):
    if not isinstance(v,dict) or set(v)!={'joystick_enabled','bindings'} or type(v['joystick_enabled']) is not bool or not isinstance(v['bindings'],dict):raise ValueError('Invalid binding configuration')
    for a,b in v['bindings'].items():
        if a not in ACTIONS or not isinstance(b,list) or not b:raise ValueError('Invalid action or binding')
        if keyboard(b):continue
        if b[0]=='Mouse' and len(b)==2 and b[1] in MOUSE:continue
        if a=='Mining Laser Switch' and b[0]=='Mouse' and len(b)==3 and b[1] in MOUSE and b[2] in MODIFIERS and b[2]!='None':continue
        if b[0]=='Joystick' and len(b)==3 and all(type(x) is int for x in b[1:]) and 1<=b[1]<=16 and 1<=b[2]<=128:continue
        raise ValueError('Unsupported binding')
    return v
def load(profile):
    try:
        with path_for(profile).open('rb') as f:raw=f.read(65537)
        if len(raw)>65536:raise ValueError('Configuration too large')
        return validate(json.loads(raw))
    except FileNotFoundError:
        old=old_load(profile)
        return validate({'joystick_enabled':False,'bindings':{a:['Joystick',*b] for a,b in old['bindings'].items()}})
def conflicts(v):
    seen={};out=[]
    for a in ACTIONS:
        b=tuple(effective(v,a))
        if b==('Unassigned',):continue
        if b in seen:
            if {seen[b],a}!={'Mining Mode','Salvage Mode'}:out.append((seen[b],a))
        else:seen[b]=a
    return out
def save(profile,v):
    validate(v)
    if conflicts(v):raise ValueError('Duplicate input: '+str(conflicts(v)[0]))
    p=path_for(profile);p.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=p.parent,prefix='universal-',suffix='.tmp')
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(v,f,indent=2)
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

class Router:
    def __init__(self,profile,default,focused,approved,backend_factory=None,digital=None):
        self.profile,self.default,self.focused,self.approved=profile,default,focused,approved
        self.backend_factory=backend_factory or (lambda:VJoy(driver_path() or ''))
        self.digital=digital;self.output=None
    def enabled(self):
        try:return load(self.profile)['joystick_enabled'] and bool(self.approved())
        except (OSError,ValueError):return False
    def send(self,action):
        if action not in ACTIONS:return False
        try:
            config=load(self.profile)
            if conflicts(config):return False
            if not self.approved() or not self.focused():return False
            b=config['bindings'].get(action)
            if b is None:
                if action.startswith(('Mining ','Salvage ','Shield ')):
                    b=default_binding(action)
                    if b[0]=='Unassigned':return False
                    return bool(self.digital and self.digital(b,.08))
                if action=='Skyline':return bool(self.digital and self.digital(default_binding(action),.08))
                return self.default(action)
            if b[0]=='Joystick':
                if not self.enabled():return False
                if self.output is None:self.output=ButtonOutput(self.backend_factory(),self.focused,self.enabled)
                return self.output.tap(*b[1:],hold=.55 if action=='SCM / NAV' else .08)
            return bool(self.digital and self.digital(b,.55 if action=='SCM / NAV' else .08))
        except (OSError,ValueError,AttributeError,TypeError):return False


# Compatibility constant required by the bundled v60 bridge.
DUAL_PARTIAL='Landing Gear sent; VTOL not confirmed. Verify in cockpit before retrying.'
