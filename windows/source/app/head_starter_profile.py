"""One-click owner-tested starter profile; no camera/model initialization."""
import json, os, math, tempfile
from pathlib import Path
import tkinter as tk
from tkinter import messagebox
import dashboard as base
import head_integrated_owner_v26 as head

STARTER=Path(__file__).with_name('head_custom_v26')/'stable-starter-v1.json'
UNDO=head.SETTINGS.with_name('previous-starter-profile.json')

def write_profile(path,values):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as f:
            temp=Path(f.name)
            json.dump({'schema':1,'roll_enabled':False,'settings':values},f,indent=2)
        head.valid_profile(temp)
        os.replace(temp,path)
    finally:
        if temp is not None:temp.unlink(missing_ok=True)

def current(app):
    preview=getattr(getattr(app,'head',None),'preview',None)
    if preview is not None:
        return {k:float(getattr(preview,k).get()) for k in head.CONTROLS}
    return head.get_profile()[0]

def apply(app,restore=False):
    target=head.valid_profile(UNDO if restore else STARTER)
    old=current(app)
    if not restore:write_profile(UNDO,old)
    preview=getattr(getattr(app,'head',None),'preview',None)
    # Save the complete valid preset before updating the already-open sliders.
    write_profile(head.SETTINGS,target)
    try:
        if preview is not None:
            for k,v in target.items():getattr(preview,k).set(v)
    except Exception:
        write_profile(head.SETTINGS,old)
        if preview is not None:
            for k,v in old.items():getattr(preview,k).set(v)
        raise
    return target

def attach(app):
    card=tk.Frame(app.body,bg=base.PANEL,highlightbackground=base.EDGE,highlightthickness=1,padx=12,pady=8)
    appearance=getattr(app,'_appearance_card',None)
    opts={'fill':'x','pady':(3,5)}
    if appearance is not None and appearance.winfo_manager()=='pack':opts['after']=appearance
    card.pack(**opts)
    app.label(card,'HEAD TRACKER / STARTER PROFILE',13,base.CYAN,True).pack(anchor='w')
    app.label(card,'Stable baseline • Apply, then fine-tune your own tracking sliders.',10,base.MUTED,wraplength=420,justify='left').pack(anchor='w',pady=(3,3))
    status=tk.StringVar(master=card,value='Your camera and recenter bindings are unchanged.')
    row=tk.Frame(card,bg=base.PANEL);row.pack(fill='x')
    def action(restore=False):
        try:
            apply(app,restore)
            status.set('Previous sliders restored and saved.' if restore else 'Stable starter applied and saved.')
            undo.configure(state='normal' if UNDO.is_file() else 'disabled')
        except Exception as exc:
            status.set('Profile not applied.')
            messagebox.showerror('Head Tracker profile',str(exc),parent=app.root)
    apply_btn=app.button(row,'APPLY STABLE PROFILE',lambda:action())
    apply_btn.pack(side='left',padx=(0,6),pady=3)
    undo=app.button(row,'UNDO',lambda:action(True))
    undo.pack(side='left',pady=3)
    undo.configure(state='normal' if UNDO.is_file() else 'disabled')
    tk.Label(card,textvariable=status,bg=base.PANEL,fg=base.MUTED,font=('Segoe UI',9),anchor='w',wraplength=420,justify='left').pack(fill='x')
    app._starter_apply=apply_btn;app._starter_undo=undo
