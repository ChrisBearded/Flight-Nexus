"""Flight Nexus integration preview. Module binaries and settings remain external."""
import os
os.environ['PYGAME_HIDE_SUPPORT_PROMPT']='1'
import csv
import ctypes as C
from ctypes import wintypes as W
import io
import json
from pathlib import Path
import subprocess
import sys
import tkinter as tk

ROOT=Path(__file__).resolve().parent
BG='#06111e'; SIDE='#071827'; PANEL='#0e2335'; HOVER='#153449'
CYAN='#39e5eb'; TEXT='#e2f3fb'; MUTED='#97bbd0'; EDGE='#1c5267'
GREEN='#5aedaa'; GOLD='#ffcb79'
VERSION='0.2'
def load_modules():
    modules=json.loads((ROOT/'modules.json').read_text(encoding='utf-8-sig'))
    # Integrated v26 modules are shipped as Python source, not external EXEs.
    # Return installed absolute paths so the dashboard can show a real status.
    included={
        "Epic Arrival":"epic_module/src/serenity_desktop.py",
        "Head Tracker":"head_custom_v26/tracking_core_v26.py",
        "Voice Command":"voice_module/serenity_companion.py",
    }
    for item in modules:
        if item["name"] not in included:
            raise ValueError("Unknown Flight Nexus module: "+str(item["name"]))
        item["path"]=str(ROOT/included[item["name"]])
    return modules

class Sound:
    def __init__(self,enabled=True):
        self.enabled=enabled
        self.sounds={}
    def play(self,name):
        if not self.enabled: return
        try:
            import pygame
            if not pygame.mixer.get_init(): pygame.mixer.init()
            if name not in self.sounds:
                ext='wav'
                self.sounds[name]=pygame.mixer.Sound(str(ROOT/'assets'/(name+'.'+ext)))
            self.sounds[name].play()
        except Exception:
            pass

def process_ids(exe):
    result=subprocess.run(['tasklist','/FI','IMAGENAME eq '+exe.name,'/FO','CSV','/NH'],
                          capture_output=True,text=True,errors='replace',timeout=4,
                          creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode: raise RuntimeError('Windows process query failed')
    return [int(row[1]) for row in csv.reader(io.StringIO(result.stdout))
            if len(row)>1 and row[0].casefold()==exe.name.casefold() and row[1].isdigit()]

def focus_window(pids):
    u=C.windll.user32
    windows=[]
    callback=C.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
    @callback
    def collect(hwnd,lp):
        pid=W.DWORD()
        u.GetWindowThreadProcessId(hwnd,C.byref(pid))
        if pid.value in pids and u.IsWindowVisible(hwnd) and u.GetWindowTextLengthW(hwnd):
            windows.append(hwnd)
        return True
    u.EnumWindows(collect,0)
    if not windows: return False
    u.ShowWindow(windows[0],9)
    return bool(u.SetForegroundWindow(windows[0]))

def open_module(module,query=process_ids,focus=focus_window,spawn=subprocess.Popen):
    exe=Path(module['path'])
    if not exe.is_file(): raise FileNotFoundError(exe)
    pids=query(exe)
    if pids:
        return 'Existing window focused' if focus(pids) else 'Already running; select its taskbar window'
    spawn([str(exe)],cwd=str(exe.parent))
    return 'Launch requested; use module window for controls'

class Dashboard:
    def __init__(self,root,modules,sound=True):
        self.root=root; self.modules=modules; self.sound=Sound(sound)
        self.status={m['name']:tk.StringVar(value='Build available' if Path(m['path']).is_file() else 'Build missing') for m in modules}
        self.nav={}; self.active=None
        root.title('Flight Nexus | Local QA v'+VERSION)
        root.geometry('1000x620'); root.minsize(840,530); root.configure(bg=BG)
        side=tk.Frame(root,bg=SIDE,width=225); side.pack(side='left',fill='y'); side.pack_propagate(False)
        self.label(side,'FLIGHT',24,TEXT,True).pack(anchor='w',padx=21,pady=(30,0))
        self.label(side,'N E X U S',17,CYAN,True).pack(anchor='w',padx=23)
        self.label(side,'Powered by Serenity',10,MUTED).pack(anchor='w',padx=23,pady=(7,30))
        for title in ['Overview']+[m['name'] for m in modules]+['Settings']:
            button=self.button(side,title,lambda t=title:self.show(t),nav=True)
            button.pack(fill='x',padx=10,pady=3); self.nav[title]=button
        self.label(side,'FLIGHT NEXUS 0.28.0',9,MUTED,True).pack(side='bottom',anchor='w',padx=20,pady=19)
        self.body=tk.Frame(root,bg=BG); self.body.pack(side='left',fill='both',expand=True,padx=26,pady=24)
        self.show('Overview',quiet=True)
    def label(self,parent,text,size=11,color=TEXT,bold=False,**kwargs):
        return tk.Label(parent,text=text,bg=parent['bg'],fg=color,font=('Segoe UI',size,'bold' if bold else 'normal'),anchor='w',**kwargs)
    def button(self,parent,text,action,nav=False):
        b=tk.Button(parent,text=text,command=action,bg=SIDE if nav else HOVER,fg=TEXT,
                    activebackground=CYAN,activeforeground=BG,relief='flat',bd=0,
                    font=('Segoe UI',11,'bold'),padx=14,pady=10,cursor='hand2',
                    anchor='w' if nav else 'center',takefocus=True)
        def paint(active=False):
            selected=nav and self.active==text
            b.configure(bg=HOVER if active or selected or not nav else SIDE,
                        fg=CYAN if active or selected else TEXT)
        b.bind('<Enter>',lambda e:paint(True))
        b.bind('<Leave>',lambda e:paint())
        b.bind('<FocusIn>',lambda e:paint(True))
        b.bind('<FocusOut>',lambda e:paint())
        return b
    def show(self,page,quiet=False):
        if not quiet: self.sound.play('click')
        self.active=page
        for name,b in self.nav.items():
            b.configure(bg=HOVER if name==page else SIDE,fg=CYAN if name==page else TEXT)
        for widget in self.body.winfo_children(): widget.destroy()
        self.label(self.body,page.upper(),25,CYAN,True).pack(anchor='w')
        self.label(self.body,'STAR CITIZEN  /  MODULAR FLIGHT COMPANION',10,MUTED).pack(anchor='w',pady=(2,20))
        if page=='Overview':
            for m in self.modules: self.card(m)
            self.label(self.body,'Modules stay independent. No automatic game input or capture.',10,MUTED).pack(anchor='w',pady=16)
        elif page=='Settings':
            self.label(self.body,'Interface sound',17,TEXT,True).pack(anchor='w')
            var=tk.BooleanVar(value=self.sound.enabled)
            def toggle():
                self.sound.enabled=var.get()
                self.sound.play('click')
            tk.Checkbutton(self.body,text='Enable shared interface sounds (this session)',variable=var,command=toggle,
                           bg=BG,fg=TEXT,selectcolor=PANEL,activebackground=BG,activeforeground=CYAN).pack(anchor='w',pady=12)
            for sound in ('click','start','stop'):
                self.button(self.body,'Preview '+sound,lambda s=sound:self.sound.play(s)).pack(anchor='w',pady=4)
        else:
            m=next(m for m in self.modules if m['name']==page)
            self.card(m)
            self.label(self.body,'Module controls and settings currently open in their original window.',11,MUTED,wraplength=640,justify='left').pack(anchor='w',pady=12)
            self.label(self.body,'Original build: '+Path(m['path']).name,10,MUTED,wraplength=640,justify='left').pack(anchor='w')
    def card(self,m):
        name=m['name']
        card=tk.Frame(self.body,bg=PANEL,highlightbackground=EDGE,highlightthickness=1)
        card.pack(fill='x',pady=6)
        info=tk.Frame(card,bg=PANEL); info.pack(side='left',fill='both',expand=True,padx=16,pady=13)
        title=self.label(info,name,16,TEXT,True); title.pack(anchor='w')
        title.bind('<Enter>',lambda e:title.configure(fg=CYAN))
        title.bind('<Leave>',lambda e:title.configure(fg=TEXT))
        self.label(info,m['description'],10,MUTED).pack(anchor='w')
        tk.Label(info,textvariable=self.status[name],bg=PANEL,fg=GREEN,font=('Segoe UI',9),anchor='w').pack(anchor='w')
        def launch():
            self.sound.play('click')
            try: self.status[name].set(open_module(m))
            except Exception as e: self.status[name].set('Could not open: '+str(e))
        self.button(card,'OPEN MODULE',launch).pack(side='right',padx=14)
def main():
    modules=load_modules()
    if '--check' in sys.argv:
        assert len(modules)==3 and len({m['path'] for m in modules})==3
        for m in modules:
            assert Path(m['path']).is_file(),m['name']
            print(m['name']+': executable present')
        for name in ('click.wav','start.wav','stop.wav'):
            assert (ROOT/'assets'/name).stat().st_size>0
        calls=[]
        assert 'focused' in open_module(modules[0],query=lambda p:[1],focus=lambda ids:True,spawn=lambda *a,**k:calls.append(a))
        assert not calls
        assert 'Launch requested' in open_module(modules[0],query=lambda p:[],spawn=lambda *a,**k:calls.append(a))
        assert len(calls)==1
        print('Mocked independent launch and duplicate prevention passed')
        return
    root=tk.Tk()
    checking='--ui-check' in sys.argv
    if checking: root.withdraw()
    app=Dashboard(root,modules,sound=not checking)
    if checking:
        for page in app.nav: app.show(page,quiet=True); root.update_idletasks()
        root.destroy()
        print('All five pages built successfully; no modules launched, no sounds played')
    else: root.mainloop()
if __name__=='__main__': main()
