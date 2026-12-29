"""Local XML inspection and Flight Deck joystick backup tools."""
import json, tkinter as tk
from tkinter import ttk,filedialog,messagebox
from flightdeck_dialog_palette import prepare_dialog

from pathlib import Path
from sc_keybind_import import review
from deck_joystick_bindings import load,save

def read_backup(path):
    p=Path(path)
    with p.open('rb') as f: raw=f.read(65537)
    if len(raw)>65536:raise ValueError('Backup too large')
    v=json.loads(raw.decode('utf-8-sig'))
    from deck_joystick_bindings import ACTIONS
    if not isinstance(v,dict) or set(v)!={'enabled','bindings'} or type(v['enabled']) is not bool or not isinstance(v['bindings'],dict):raise ValueError('Invalid backup')
    pairs=[]
    for a,b in v['bindings'].items():
        if a not in ACTIONS or not isinstance(b,list) or len(b)!=2 or any(type(x) is not int for x in b) or not (1<=b[0]<=16 and 1<=b[1]<=128):raise ValueError('Invalid binding')
        if b in pairs:raise ValueError('Duplicate virtual button')
        pairs.append(b)
    return v['bindings']

def open_review(parent,profile,review_only=False):
    w=tk.Toplevel(parent);w.title('Flight Deck | XML Profile Review');w.geometry('850x450')
    w.transient(parent)
    prepare_dialog(w)
    f=ttk.Frame(w,style='FlightDeck.TFrame',padding=12);f.pack(fill='both',expand=True)
    ttk.Label(f,style='FlightDeck.TLabel',text='STAR CITIZEN PROFILE REVIEW',font=('Segoe UI',13,'bold')).pack(anchor='w')
    ttk.Label(f,style='FlightDeck.TLabel',text='Read-only XML review. Joystick instance IDs are physical game IDs, not virtual output assignments. Shared inputs may be intentional.').pack(anchor='w',pady=4)
    status=tk.StringVar(w,value='Select an exported XML profile.');w._status=status
    cols=('suggestion','context','action','input','type','shared')
    pane=ttk.Frame(f,style='FlightDeck.TFrame');pane.pack(fill='both',expand=True)
    tree=ttk.Treeview(pane,style='FlightDeck.Treeview',columns=cols,show='headings')
    for c,width in zip(cols,(110,135,205,130,100,85)):
        tree.heading(c,text=c.title());tree.column(c,width=width,stretch=True)
    sy=ttk.Scrollbar(pane,style='FlightDeck.Vertical.TScrollbar',orient='vertical',command=tree.yview);sx=ttk.Scrollbar(pane,style='FlightDeck.Horizontal.TScrollbar',orient='horizontal',command=tree.xview)
    tree.configure(yscrollcommand=sy.set,xscrollcommand=sx.set)
    sy.pack(side='right',fill='y');sx.pack(side='bottom',fill='x');tree.pack(fill='both',expand=True)
    def select_xml():
        path=filedialog.askopenfilename(parent=w,filetypes=[('Star Citizen XML','*.xml')])
        if not path:return
        try:rows=review(path)
        except Exception as e:messagebox.showerror('Profile not imported',str(e),parent=w);return
        tree.delete(*tree.get_children())
        for r in rows:
            extra=' (modified)' if r['modifiers'] else ''
            tree.insert('', 'end', values=(r['suggested'],r['context'],r['action'],r['input'],r['kind']+extra,'Review' if r['shared'] else ''))
        status.set(f"{len(rows)} inputs | {sum(bool(r['suggested']) for r in rows)} suggested matches | {sum(r['shared'] for r in rows)} shared-input entries")
    def backup():
        try:v=load(profile)
        except Exception as e:messagebox.showerror('Backup failed',str(e),parent=w);return
        p=filedialog.asksaveasfilename(parent=w,defaultextension='.json',filetypes=[('Flight Deck backup','*.json')])
        if p:
            try:
                # Do not overwrite an existing file or the active config.
                with Path(p).open('x',encoding='utf-8') as stream:json.dump(v,stream,indent=2)
                status.set('Joystick bindings backed up.')
            except Exception as e:messagebox.showerror('Backup failed',str(e),parent=w)
    def restore():
        p=filedialog.askopenfilename(parent=w,filetypes=[('Flight Deck backup','*.json')])
        if not p:return
        try:bindings=read_backup(p)
        except Exception as e:messagebox.showerror('Restore rejected',str(e),parent=w);return
        if not messagebox.askyesno('Restore joystick bindings',f'Replace {len(load(profile)["bindings"])} current assignments with {len(bindings)} saved assignments? Output will be disabled.',parent=w):return
        try:save(profile,False,bindings);status.set('Restored with virtual output disabled.')
        except Exception as e:messagebox.showerror('Restore failed',str(e),parent=w)
    row=ttk.Frame(f,style='FlightDeck.TFrame');row.pack(fill='x',pady=8)
    for label,fn in ([('Review exported XML',select_xml)] if review_only else [('Review exported XML',select_xml),('Backup joystick bindings',backup),('Restore joystick bindings',restore)]):
        ttk.Button(row,style='FlightDeck.TButton',text=label,command=fn).pack(side='left',padx=(0,6))
    ttk.Label(f,style='FlightDeck.TLabel',textvariable=status).pack(anchor='w')
    return w
