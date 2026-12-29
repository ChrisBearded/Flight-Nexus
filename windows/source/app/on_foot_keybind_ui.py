"""Independent On Foot editor, using the existing Flight Deck dialog style."""
import json, os, tempfile
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
from flightdeck_dialog_palette import prepare_dialog
from universal_bindings import KEYS, MODIFIERS, keyboard

ROWS=('Medgun','MedPen','Multitool','Flashlight','Inventory','Helmet','Wipe Visor','Grenade','Weapon Attachment','Interact','Equip Knife','Change Fire Mode','Camera','Wave','Salute','Thumbs Up')
IDS={name:'On Foot '+({'Wipe Visor':'VISOR','Weapon Attachment':'ATTACHMENT','Thumbs Up':'THUMBSUP','Equip Knife':'KNIFE','Change Fire Mode':'FIREMODE'}.get(name,name.upper())) for name in ROWS}
PRESET={'On Foot INVENTORY':['Keyboard','I','None'],'On Foot CAMERA':['Keyboard','F4','None']}
SUGGESTED={}
OBSERVED={'On Foot FLASHLIGHT':'D-pad Up (controller)', 'On Foot HELMET':'LB + Y (controller)', 'On Foot INVENTORY':'Back (controller)', 'On Foot GRENADE':'RB (controller)'}
def read(profile):
    p=Path(profile)/'flightdeck_on_foot.json'
    if not p.exists():return {}
    raw=p.read_bytes()
    if len(raw)>4096:raise ValueError('On Foot settings file too large')
    data=json.loads(raw)
    if not isinstance(data,dict) or any(k not in (*IDS.values(),'On Foot LASER','On Foot PLACEMENT') or not keyboard(b) for k,b in data.items()):raise ValueError('Invalid On Foot binding')
    legacy=data.pop('On Foot LASER',None)
    data.pop('On Foot PLACEMENT',None)
    if legacy is not None and 'On Foot ATTACHMENT' not in data and legacy not in data.values():data['On Foot ATTACHMENT']=legacy
    return data

def save(profile,draft):
    if any(k not in IDS.values() or not keyboard(b) for k,b in draft.items()):raise ValueError('Invalid On Foot binding')
    values=list(map(tuple,draft.values()))
    if len(set(values))!=len(values):raise ValueError('Two On Foot actions share the same input.')
    p=Path(profile)/'flightdeck_on_foot.json'
    fd,path=tempfile.mkstemp(prefix='on-foot-',suffix='.tmp',dir=p.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(draft,f,indent=2)
        os.replace(path,p)
    finally:
        if os.path.exists(path):os.unlink(path)

def open_on_foot(parent,profile):
    w=tk.Toplevel(parent);w.title('Flight Deck | FPS Keybinds');w.geometry('770x525');w.transient(parent)
    prepare_dialog(w)
    try:draft=read(profile)
    except (ValueError,OSError) as e:messagebox.showerror('FPS Keybinds',str(e),parent=w);w.destroy();return
    f=ttk.Frame(w,style='FlightDeck.TFrame',padding=14);f.pack(fill='both',expand=True)
    ttk.Label(f,style='FlightDeck.TLabel',text='FLIGHT DECK  /  FPS KEYBINDS',font=('Segoe UI',14,'bold')).pack(anchor='w')
    ttk.Label(f,style='FlightDeck.TLabel',text='Change one action at a time. These bindings do not change Flight keys or game settings.').pack(anchor='w',pady=5)
    tree=ttk.Treeview(f,style='FlightDeck.Treeview',columns=('action','input','suggestion'),show='headings',height=10)
    for c,width in [('action',180),('input',160),('suggestion',310)]:tree.heading(c,text=c.title());tree.column(c,width=width)
    tree.pack(fill='both',expand=True)
    row=ttk.Frame(f,style='FlightDeck.TFrame');row.pack(fill='x',pady=8)
    key,mod,status=tk.StringVar(w),tk.StringVar(w,value='None'),tk.StringVar(w,value='mobiGlas keeps the existing shared binding.')
    ttk.Combobox(row,style='FlightDeck.TCombobox',textvariable=key,values=KEYS,width=14).pack(side='left')
    ttk.Combobox(row,style='FlightDeck.TCombobox',textvariable=mod,values=MODIFIERS,state='readonly',width=14).pack(side='left',padx=7)
    def active():return (tree.selection() or ('Inventory',))[0]
    def load_input(_=None):
        b=draft.get(IDS[active()]);key.set(b[1] if b else '');mod.set(b[2] if b else 'None')
    def render():
        name=active()
        tree.delete(*tree.get_children())
        for n,a in IDS.items():
            b=draft.get(a);hint=SUGGESTED.get(a)
            tree.insert('', 'end',iid=n, values=(n,(' + '.join(x for x in (b[2],b[1]) if x!='None') if b else 'Unassigned'),('Confirm Wipe Visor in Star Citizen' if a=='On Foot VISOR' else 'F4 (verified)' if a=='On Foot CAMERA' else 'I default; '+OBSERVED[a]) if a in PRESET else OBSERVED.get(a,'')))
        tree.selection_set(name);load_input()
    def assign():
        a=IDS[active()];b=['Keyboard',key.get().strip().upper(),mod.get()]
        if not keyboard(b) or any(k!=a and v==b for k,v in draft.items()):status.set('Invalid or already assigned On Foot key.');return
        draft[a]=b;render();status.set('Draft updated. Save to apply.')
    def clear():draft.pop(IDS[active()],None);render();status.set('Draft updated. Save to apply.')
    def preset():
        for a,b in PRESET.items():
            if a not in draft and b not in draft.values():draft[a]=b.copy()
        render();status.set('Basic preset added to unassigned actions. Save to apply.')
    def commit():
        try:save(profile,draft);status.set('On Foot bindings saved. Flight keys unchanged.')
        except (OSError,ValueError) as e:messagebox.showerror('FPS Keybinds',str(e),parent=w)
    for label,action in [('Assign',assign),('Clear',clear),('Load Basic Preset',preset),('Save',commit)]:ttk.Button(row,style='FlightDeck.TButton',text=label,command=action).pack(side='left',padx=3)
    ttk.Label(f,style='FlightDeck.TLabel',textvariable=status,wraplength=720).pack(anchor='w',pady=5)
    tree.bind('<<TreeviewSelect>>',load_input);render()

