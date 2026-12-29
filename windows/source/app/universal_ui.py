"""One unified keybind manager for all supported quick controls."""
import tkinter as tk
from tkinter import ttk,messagebox,filedialog
from flightdeck_dialog_palette import prepare_dialog

from pathlib import Path
import json
from universal_bindings import *
from joystick_capture import Capture
from keybind_review_ui import open_review
from sc_keybind_import import review
from binding_suggestions import suggest,free_virtual

def typed_key(value):
    key=value.strip().upper()
    if key not in KEYS:raise ValueError('Enter a supported key, such as G, 8, F10, or Space.')
    return key

def typed_modifier(value):
    key=' '.join(value.split()).casefold()
    if not key:return 'None'
    for modifier in MODIFIERS:
        if modifier.casefold()==key:return modifier
    raise ValueError('Choose or type a modifier, such as Right Alt, Left Ctrl, or None.')

def edit_combo(parent,variable,choices,width,*,key_field=False):
    combo=ttk.Combobox(parent,style='FlightDeck.TCombobox',textvariable=variable,
                       values=choices,state='normal',width=width)
    if key_field:
        def function_key(event):
            # Function keys insert their names only while this editor has focus.
            if event.keysym in KEYS and event.keysym.startswith('F') and event.keysym[1:].isdigit():
                variable.set(event.keysym)
                combo.icursor('end')
                return 'break'
        combo.bind('<KeyPress>',function_key,add='+')
    return combo


SHIP_DRAFT_ACTIONS=('Cooler Rate Increase','Cooler Rate Decrease','Launch Decoy','Launch Noise','Rear View','Decoy Burst Decrease','Decoy Burst Increase')

def load_ship_draft(profile):
    path=Path(profile)/'flightdeck_ship_bindings_draft.json'
    try:
        with path.open('rb') as f: raw=f.read(4097)
    except FileNotFoundError:
        return {}
    if len(raw)>4096: raise ValueError('Ship bindings file is too large.')
    return validate_ship_draft(json.loads(raw))

def validate_ship_draft(data):
    if not isinstance(data,dict) or any(
        action not in SHIP_DRAFT_ACTIONS or not keyboard(value)
        for action,value in data.items()
    ):
        raise ValueError('Invalid ship binding.')
    if len({tuple(b) for b in data.values()})!=len(data):
        raise ValueError('These three actions need distinct shortcuts.')
    return data

def save_ship_draft(profile,data):
    validate_ship_draft(data)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', prefix='ship-bindings-',
                                     suffix='.tmp', dir=profile, delete=False) as f:
        temporary=Path(f.name)
        try:
            json.dump(data,f,indent=2)
        except BaseException:
            f.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary,Path(profile)/'flightdeck_ship_bindings_draft.json')
    finally:
        temporary.unlink(missing_ok=True)

def open_ship_draft(parent,profile):
    try: data=load_ship_draft(profile)
    except (ValueError,OSError) as e:
        messagebox.showerror('Ship bindings',str(e),parent=parent)
        return
    w=tk.Toplevel(parent)
    w.title('Flight Deck | Ship Systems & Defense')
    w.geometry('620x414')
    w.transient(parent)
    prepare_dialog(w)
    frame=ttk.Frame(w,style='FlightDeck.TFrame',padding=14)
    frame.pack(fill='both',expand=True)
    ttk.Label(frame,style='FlightDeck.TLabel',text='SHIP SYSTEMS & DEFENSE',
              font=('Segoe UI',14,'bold')).grid(row=0,column=0,columnspan=3,sticky='w')
    ttk.Label(frame,style='FlightDeck.TLabel',wraplength=560,
              text='Settings only. These shortcuts are saved locally. They do not send game inputs or enable tablet buttons. Leave a key blank to clear it.'
              ).grid(row=1,column=0,columnspan=3,sticky='w',pady=(5,12))
    variables={}
    for i,action in enumerate(SHIP_DRAFT_ACTIONS,2):
        previous=data.get(action,['Keyboard','','None'])
        key=tk.StringVar(w,value=previous[1]); modifier=tk.StringVar(w,value=previous[2])
        variables[action]=(key,modifier)
        ttk.Label(frame,style='FlightDeck.TLabel',text=action).grid(row=i,column=0,sticky='w',padx=(0,16),pady=4)
        edit_combo(frame,key,KEYS,12,key_field=True).grid(row=i,column=1,padx=4)
        edit_combo(frame,modifier,MODIFIERS,14).grid(row=i,column=2,padx=4)
    def persist_ship_draft():
        try:
            updated={a:['Keyboard',typed_key(key.get()),typed_modifier(mod.get())]
                     for a,(key,mod) in variables.items() if key.get().strip()}
            save_ship_draft(profile,updated)
        except (ValueError,OSError) as e:
            messagebox.showerror('Save failed',str(e),parent=w)
            return
        w.destroy()
    ttk.Button(frame,style='FlightDeck.TButton',text='Save ship bindings',
               command=persist_ship_draft).grid(row=2+len(SHIP_DRAFT_ACTIONS),column=0,columnspan=3,sticky='e',pady=12)
    return w

def open_universal(parent,profile):
    w=tk.Toplevel(parent);w.title('Flight Deck | Keybind Manager');w.geometry('760x560');w.transient(parent)
    try:v=load(profile)
    except (OSError,ValueError) as e:messagebox.showerror('Keybinds',str(e),parent=w);w.destroy();return
    prepare_dialog(w)
    from dialog_chrome import install as install_chrome
    install_chrome(w,mapped_caption=True)
    f=ttk.Frame(w,style='FlightDeck.TFrame',padding=14);f.pack(fill='both',expand=True)
    ttk.Label(f,style='FlightDeck.TLabel',text='FLIGHT DECK  /  KEYBIND MANAGER',font=('Segoe UI',14,'bold')).pack(anchor='w')
    ttk.Label(f,style='FlightDeck.TLabel',text='Select an action. Type or choose a key and modifier, then Assign and Save.').pack(anchor='w',pady=5)
    from on_foot_keybind_ui import open_on_foot
    sections=ttk.Frame(f,style='FlightDeck.TFrame');sections.pack(anchor='e',pady=3)
    ttk.Button(sections,style='FlightDeck.TButton',text='Ship Systems & Defense',command=lambda:open_ship_draft(w,profile)).pack(side='left',padx=(0,6))
    ttk.Button(sections,style='FlightDeck.TButton',text='FPS Keybinds',command=lambda:open_on_foot(w,profile)).pack(side='left')
    tree=ttk.Treeview(f,style='FlightDeck.Treeview',columns=('action','type','input'),show='headings',height=11)
    for col,width in [('action',180),('type',110),('input',300)]:tree.heading(col,text=col.title());tree.column(col,width=width)
    tree.pack(fill='both',expand=True)
    kind=tk.StringVar(w,value='Keyboard');key=tk.StringVar(w,value='N');mod=tk.StringVar(w,value='None')
    mouse=tk.StringVar(w,value='Left');device=tk.StringVar(w,value='1');button=tk.StringVar(w,value='1')
    enabled=tk.BooleanVar(w,value=v['joystick_enabled']);status=tk.StringVar(w,value='vJoy SDK detected; compatibility unverified.' if driver_path() else 'Joystick output unavailable until vJoy is installed.')
    w._vars=(kind,key,mod,mouse,device,button,enabled,status)
    row=ttk.Frame(f,style='FlightDeck.TFrame');row.pack(fill='x',pady=6)
    types=ttk.Combobox(row,style='FlightDeck.TCombobox',textvariable=kind,values=('Keyboard','Mouse','Joystick'),state='readonly',width=12);types.pack(side='left')
    editors=ttk.Frame(row,style='FlightDeck.TFrame');editors.pack(side='left',padx=8)
    frames={x:ttk.Frame(editors,style='FlightDeck.TFrame') for x in ('Keyboard','Mouse','Joystick','Dual Action')}
    edit_combo(frames['Keyboard'],key,KEYS,10,key_field=True).pack(side='left')
    edit_combo(frames['Keyboard'],mod,MODIFIERS,12).pack(side='left',padx=4)
    dual_note=tk.StringVar(w,value='Then VTOL after 1 sec')
    edit_combo(frames['Dual Action'],key,KEYS,6,key_field=True).pack(side='left')
    edit_combo(frames['Dual Action'],mod,MODIFIERS,9).pack(side='left',padx=3)
    ttk.Label(frames['Dual Action'],style='FlightDeck.TLabel',textvariable=dual_note).pack(side='left')
    ttk.Combobox(frames['Mouse'],style='FlightDeck.TCombobox',textvariable=mouse,values=MOUSE,state='readonly',width=12).pack(side='left')
    mouse_modifier=edit_combo(frames['Mouse'],mod,MODIFIERS,12)
    ttk.Label(frames['Joystick'],style='FlightDeck.TLabel',text='Virtual device').pack(side='left')
    ttk.Spinbox(frames['Joystick'],style='FlightDeck.TSpinbox',textvariable=device,from_=1,to=16,width=5).pack(side='left')
    ttk.Label(frames['Joystick'],style='FlightDeck.TLabel',text='Button').pack(side='left',padx=5)
    ttk.Spinbox(frames['Joystick'],style='FlightDeck.TSpinbox',textvariable=button,from_=1,to=128,width=5).pack(side='left')
    def switch(*_):
        for a in frames.values():a.pack_forget()
        if kind.get()=='Dual Action':
            if selected()!='Landing Gear':kind.set('Keyboard')
            else:
                b=effective(v,'VTOL');dual_note.set('1s then '+format_input(b) if keyboard(b) else 'VTOL must use keyboard')
                status.set('Owner QA: one manual Landing Gear + VTOL request. CIG approval not confirmed.')
                if not key.get():key.set('N');mod.set('None')
        mouse_modifier.pack_forget()
        if kind.get()=='Mouse' and selected()=='Mining Laser Switch':mouse_modifier.pack(side='left',padx=4)
        frames[kind.get()].pack()
    types.bind('<<ComboboxSelected>>',switch)
    def selected():return tree.selection()[0] if tree.selection() else None
    def format_input(b):
        return (' + '.join(reversed(b[1:])) if b[0] in ('Keyboard','Mouse') and len(b)==3 and b[2]!='None' else ' / '.join(map(str,b[1:])).replace(' / None',''))
    def update_rows(a=None):
        tree.delete(*tree.get_children())
        for n in ACTIONS:
            b=effective(v,n)
            shown=format_input(primary(b))+'  > 1s >  '+format_input(effective(v,'VTOL')) if b[0]=='Dual Action' else format_input(b)
            tree.insert('', 'end',iid=n,values=(n,b[0],shown))
        tree.selection_set(a or ACTIONS[0]);refresh()
    def refresh(*_):
        a=selected()
        if not a:return
        types.configure(values=('Keyboard','Mouse','Joystick','Dual Action') if a=='Landing Gear' else ('Keyboard','Mouse','Joystick'))
        b=effective(v,a);kind.set(b[0] if b[0]!='Unassigned' else 'Keyboard')
        if b[0]=='Unassigned':
            suggested={'Shield Raise Front': '8', 'Shield Raise Rear': '2', 'Shield Raise Left': '4', 'Shield Raise Right': '6', 'Shield Raise Top': '7', 'Shield Raise Bottom': '1', 'Shield Balance': '5'}
            key.set(suggested.get(a,''));mod.set('Right Alt' if a in suggested else 'None');switch();
            if a in suggested:status.set('Suggested only: bind the same key in Star Citizen, then Assign and Save.')
            return
        if b[0] in ('Keyboard','Dual Action'):key.set(b[1]);mod.set(b[2])
        elif b[0]=='Mouse':mouse.set(b[1]);mod.set(b[2] if len(b)==3 else 'None')
        else:
            device.set(str(b[1]));button.set(str(b[2]))
            if a=='Landing Gear':key.set('N');mod.set('None')
        switch()
        if a in SHARED_GIMBAL:status.set('Shared key: changing Gimbal Lock or Salvage Gimbal updates both.')
    tree.bind('<<TreeviewSelect>>',refresh)
    def assign():
        a=selected()
        if not a:return
        try:
            mode=kind.get()
            if mode in ('Keyboard','Dual Action'):
                b=[mode,typed_key(key.get()),typed_modifier(mod.get())]
            elif mode=='Mouse':
                b=['Mouse',mouse.get()]
                if a=='Mining Laser Switch':
                    modifier=typed_modifier(mod.get())
                    if modifier!='None':b.append(modifier)
            else:
                b=['Joystick',int(device.get()),int(button.get())]
            candidate={'joystick_enabled':enabled.get(),'bindings':edit_binding(v['bindings'],a,b)}
            validate(candidate)
            if conflicts(candidate):raise ValueError('Shared input: '+', '.join(conflicts(candidate)[0]))
            v['bindings']=candidate['bindings'];update_rows(a)
        except (ValueError,TypeError) as e:messagebox.showerror('Binding rejected',str(e),parent=w)
    ttk.Button(row,style='FlightDeck.TButton',text='Assign',command=assign).pack(side='left',padx=4)
    def restore():
        a=selected();old=v['bindings']
        if not a:return
        v['bindings']=edit_binding(old,a)
        if conflicts(v):
            v['bindings']=old
            messagebox.showerror('Conflict','Resolve the shared input first.',parent=w);return
        update_rows(a)
    ttk.Button(row,style='FlightDeck.TButton',text='Restore default',command=restore).pack(side='left')
    ttk.Checkbutton(f,style='FlightDeck.TCheckbutton',text='Enable experimental virtual joystick output',variable=enabled).pack(anchor='w')
    ttk.Label(f,style='FlightDeck.TLabel',textvariable=status,wraplength=700).pack(anchor='w',pady=4)
    def capture():
        target=selected();listener=Capture();status.set('Press a physical joystick button; virtual output will be suggested separately.')
        cap.configure(state='disabled')
        def poll(n=0):
            result=listener.poll()
            if result or n>=160:
                if result and selected()==target:
                    kind.set('Joystick');switch()
                    try:
                        b=free_virtual(v,target,int(device.get()),result[1]);button.set(str(b))
                        status.set('Physical joystick %d / button %d detected. Suggested virtual button %d; bind it separately in Star Citizen, then Assign.'%(*result,b))
                    except ValueError as e:status.set(str(e))
                else:status.set('No button detected or action selection changed.')
                cap.configure(state='normal');return
            w._job=w.after(50,lambda:poll(n+1))
        poll()
    def cleanup(e):
        if e.widget is w and getattr(w,'_job',None):
            try:w.after_cancel(w._job)
            except tk.TclError:pass
    w.bind('<Destroy>',cleanup,add='+')
    row=ttk.Frame(f,style='FlightDeck.TFrame');row.pack(fill='x',pady=6)
    cap=ttk.Button(row,style='FlightDeck.TButton',text='Detect physical stick',command=capture);cap.pack(side='left')
    def import_xml():
        src=filedialog.askopenfilename(parent=w,filetypes=[('Star Citizen XML','*.xml')])
        if not src:return
        try:rows=review(src);candidate,skipped=suggest(rows,v)
        except Exception as e:messagebox.showerror('Import failed',str(e),parent=w);return
        d=tk.Toplevel(w);d.title('Review suggested bindings');d.geometry('620x380');d.transient(w);d.grab_set();prepare_dialog(d)
        ttk.Label(d,style='FlightDeck.TLabel',text='Only checked compatible keyboard/mouse suggestions will replace draft bindings.',wraplength=590).pack(anchor='w',padx=12,pady=8)
        area=tk.Text(d,height=8,wrap='word',bg='#0e2335',fg='#e2f3fb',insertbackground='#39e5eb',selectbackground='#153449',selectforeground='#e2f3fb',highlightbackground='#1c5267');area.pack(fill='both',expand=True,padx=12)
        area.insert('end','Skipped / requires manual review:\n'+'\n'.join(a+': '+', '.join(b) for a,b in skipped.items()));area.configure(state='disabled')
        choices={}
        for a,b in candidate.items():
            flag=tk.BooleanVar(d,value=True);choices[a]=flag
            ttk.Checkbutton(d,style='FlightDeck.TCheckbutton',text=a+'  ?  '+' / '.join(map(str,b)),variable=flag).pack(anchor='w',padx=12)
        if not candidate:ttk.Label(d,style='FlightDeck.TLabel',text='No unambiguous compatible digital inputs found.').pack(anchor='w',padx=12)
        def apply():
            chosen={a:b for a,b in candidate.items() if choices[a].get()}
            test={'joystick_enabled':enabled.get(),'bindings':dict(v['bindings'],**chosen)}
            try:validate(test)
            except ValueError as e:messagebox.showerror('Binding rejected',str(e),parent=d);return
            if conflicts(test):messagebox.showerror('Conflict','Selected subset conflicts; review your choices.',parent=d);return
            v['bindings']=test['bindings'];update_rows();status.set(str(len(chosen))+' bindings applied to draft. Save to commit.');d.destroy()
        ttk.Button(d,style='FlightDeck.TButton',text='Apply selected to draft',command=apply).pack(anchor='e',padx=12,pady=8)
        d._choices=choices
    ttk.Button(row,style='FlightDeck.TButton',text='Import XML',command=import_xml).pack(side='left',padx=6)
    ttk.Button(f,style='FlightDeck.TButton',text='Review full XML profile',command=lambda:open_review(w,profile,review_only=True)).pack(anchor='w')
    def backup():
        dest=filedialog.asksaveasfilename(parent=w,defaultextension='.json',filetypes=[('Keybind backup','*.json')])
        if dest:
            try:
                if Path(dest).resolve()==path_for(profile).resolve():raise ValueError('Choose a separate backup file')
                with Path(dest).open('x',encoding='utf-8') as stream:json.dump(load(profile),stream,indent=2)
                status.set('Saved current on-disk assignments to backup.')
            except (OSError,ValueError) as e:messagebox.showerror('Backup failed',str(e),parent=w)
    def recover():
        src=filedialog.askopenfilename(parent=w,filetypes=[('Keybind backup','*.json')])
        if not src:return
        try:
            with Path(src).open('rb') as stream:raw=stream.read(65537)
            if len(raw)>65536:raise ValueError('Backup too large')
            loaded=validate(json.loads(raw))
            if conflicts(loaded):raise ValueError('Duplicate binding')
            if not messagebox.askyesno('Restore backup','Replace draft bindings? Joystick output will be disabled; save to apply.',parent=w):return
            v['bindings']=loaded['bindings'];enabled.set(False);update_rows();status.set('Backup loaded into draft. Save to apply.')
        except (OSError,ValueError) as e:messagebox.showerror('Restore failed',str(e),parent=w)
    ttk.Button(row,style='FlightDeck.TButton',text='Backup',command=backup).pack(side='left')
    ttk.Button(row,style='FlightDeck.TButton',text='Restore backup',command=recover).pack(side='left',padx=6)
    def persist():
        try:
            if enabled.get() and not driver_path():raise ValueError('Virtual driver missing; save with joystick output disabled.')
            v['joystick_enabled']=enabled.get();save(profile,v)
        except (ValueError,OSError) as e:messagebox.showerror('Save failed',str(e),parent=w);return
        w.destroy()
    ttk.Button(row,style='FlightDeck.TButton',text='Save settings',command=persist).pack(side='right')
    update_rows();return w

