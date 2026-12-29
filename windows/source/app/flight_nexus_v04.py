"""Flight Nexus v0.4: automatic single-window module navigation."""
import sys
import time
import tkinter as tk
from tkinter import messagebox
from pathlib import Path
import dashboard as base
import docking

base.VERSION='0.4'
class Nexus(base.Dashboard):
    def __init__(self,root,modules,sound=True,auto=True):
        self.pages={}; self.hosts={}; self.notes={}; self.docks={}; self.pending={}
        self.outer=None; self.auto=auto; self.closing=False
        super().__init__(root,modules,sound)
        root.geometry('1260x780')
        root.protocol('WM_DELETE_WINDOW',self.close)
    def show(self,page,quiet=False):
        if self.closing: return
        if self.outer is None: self.outer=self.body
        old=self.active
        if old and old!=page:
            d=self.docks.get(old)
            if d and docking.is_window(d.hwnd): docking.show(d.hwnd,0)
            self.pages[old].pack_forget()
        if page not in self.pages:
            self.pages[page]=tk.Frame(self.outer,bg=base.BG)
        self.body=self.pages[page]
        self.body.pack(fill='both',expand=True)
        if page in ('Overview','Settings'):
            return super().show(page,quiet)
        if not quiet: self.sound.play('click')
        self.active=page
        for name,b in self.nav.items():
            b.configure(bg=base.HOVER if name==page else base.SIDE,fg=base.CYAN if name==page else base.TEXT)
        m=next(m for m in self.modules if m['name']==page)
        if page not in self.hosts:
            self.label(self.body,page.upper(),23,base.CYAN,True).pack(anchor='w')
            note=tk.StringVar(value='Loading module controls...')
            self.notes[page]=note
            header=tk.Frame(self.body,bg=base.BG); header.pack(fill='x',pady=7)
            tk.Label(header,textvariable=note,bg=base.BG,fg=base.MUTED,anchor='w',
                     wraplength=650,justify='left').pack(side='left',fill='x',expand=True)
            self.button(header,'RETRY',lambda:self.begin(m)).pack(side='right',padx=3)
            host=tk.Frame(self.body,bg=base.PANEL,highlightbackground=base.EDGE,highlightthickness=1)
            host.pack(fill='both',expand=True,pady=(7,0)); self.hosts[page]=host
        d=self.docks.get(page)
        if d and not docking.is_window(d.hwnd):
            d.detach(); self.docks.pop(page,None); d=None
        if d:
            self.root.update_idletasks(); d.resize(); docking.show(d.hwnd,5)
        elif self.auto:
            self.begin(m)
    def card(self,m):
        name=m['name']
        card=tk.Frame(self.body,bg=base.PANEL,highlightbackground=base.EDGE,highlightthickness=1)
        card.pack(fill='x',pady=6)
        info=tk.Frame(card,bg=base.PANEL); info.pack(side='left',fill='both',expand=True,padx=16,pady=13)
        title=self.label(info,name,16,base.TEXT,True); title.pack(anchor='w')
        title.bind('<Enter>',lambda e:title.configure(fg=base.CYAN))
        title.bind('<Leave>',lambda e:title.configure(fg=base.TEXT))
        self.label(info,m['description'],10,base.MUTED).pack(anchor='w')
        self.button(card,'OPEN MODULE',lambda:self.show(name)).pack(side='right',padx=14)
    def begin(self,m):
        name=m['name']
        if name in self.pending or name in self.docks or self.closing: return
        try:
            exe=docking.active_exe(m)
            if not exe.is_file(): raise FileNotFoundError(exe)
            if not base.process_ids(exe):
                base.open_module(m)
            self.notes[name].set('Loading module controls...')
            self.find(m,exe,time.monotonic()+25)
        except Exception as e: self.notes[name].set('Could not load: '+str(e))
    def find(self,m,exe,deadline):
        name=m['name']; self.pending.pop(name,None)
        if self.closing: return
        # Wait until selected to attach; never pop an inactive module over another tab.
        if self.active!=name:
            self.notes[name].set('Select this module again to finish loading.'); return
        try:
            pids=base.process_ids(exe)
            candidates=[(h,p,t) for h,p,t in docking.windows() if p in pids]
            if len(candidates)==1:
                self.docks[name]=docking.Dock(self.hosts[name],candidates[0][0])
                self.notes[name].set('Ready | Independent module')
                return
            if len(candidates)>1:
                self.notes[name].set('Close extra module dialogs and select Retry.'); return
            if time.monotonic()>=deadline:
                self.notes[name].set('Module window not found. Select Retry.'); return
            self.pending[name]=self.root.after(650,lambda:self.find(m,exe,deadline))
        except Exception as e: self.notes[name].set('Could not embed: '+str(e)+' | Retry or use original shortcut.')
    def close(self):
        self.closing=True
        for timer in self.pending.values(): self.root.after_cancel(timer)
        self.pending.clear()
        errors=[]
        for name,d in list(self.docks.items()):
            try: d.detach(); self.docks.pop(name,None)
            except Exception as e: errors.append(name+': '+str(e))
        if errors:
            self.closing=False
            messagebox.showerror('Could not restore module windows','\n'.join(errors)); return
        self.root.destroy()

def main():
    modules=base.load_modules()
    if '--check' in sys.argv:
        for m in modules: assert docking.active_exe(m).is_file(),m['name']
        print('Three module entrypoints verified'); return
    root=tk.Tk()
    checking='--ui-check' in sys.argv
    if checking: root.withdraw()
    app=Nexus(root,modules,sound=not checking,auto=not checking)
    if checking:
        for m in modules: app.show(m['name'],quiet=True); root.update_idletasks()
        saved=dict(app.hosts)
        app.show('Overview',quiet=True)
        for m in modules:
            app.show(m['name'],quiet=True)
            assert app.hosts[m['name']] is saved[m['name']]
        app.show('Settings',quiet=True); app.close()
        print('All pages passed; module panels reused across navigation; no modules launched')
    else: root.mainloop()
if __name__=='__main__': main()
