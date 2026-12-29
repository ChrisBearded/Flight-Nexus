"""Flight Nexus 0.12: centered edge toggle, fully hideable sidebar."""
import os,sys,json,tempfile,shutil
from pathlib import Path
import tkinter as tk
import flight_nexus_v11 as prior
import dashboard as base
base.VERSION='0.12'
PREF=Path(os.environ["FLIGHT_NEXUS_DATA_DIR"])/"nexus_navigation.json"
class Nexus(prior.Nexus):
    def __init__(self,root,modules,sound=True,auto=True):
        self.nav_compact=False
        super().__init__(root,modules,sound,auto)
        self.nav_side=next(iter(self.nav.values())).master
        self.nav_items=[(w,w.pack_info()) for w in self.nav_side.pack_slaves()]
        self.nav_toggle=tk.Button(self.nav_side,text='<',command=self.toggle_nav,
            bg=base.HOVER,fg=base.CYAN,activebackground=base.CYAN,activeforeground=base.BG,
            relief='flat',bd=0,font=('Segoe UI',11,'bold'),cursor='hand2',padx=0,pady=0,
            takefocus=True)
        self.nav_toggle.place(relx=1,rely=.5,anchor='e',width=22,height=56)
        root.minsize(560,480)
        try: compact=bool(json.loads(PREF.read_text(encoding='utf-8')).get('collapsed',False))
        except (OSError,ValueError,TypeError): compact=False
        self.apply_nav(compact)
        self.root.bind('<Control-b>',lambda e:self.toggle_nav(),add='+')
    def toggle_nav(self):
        self.sound.play('click')
        self.apply_nav(not self.nav_compact)
        if self.sound.enabled:
            try:
                tmp=PREF.with_suffix('.tmp')
                tmp.write_text(json.dumps({'collapsed':self.nav_compact}),encoding='utf-8')
                tmp.replace(PREF)
            except OSError: pass
    def apply_nav(self,compact):
        self.nav_compact=compact
        self.nav_side.configure(width=22 if compact else 225)
        self.nav_toggle.configure(text='>' if compact else '<')
        for w,_ in self.nav_items: w.pack_forget()
        if not compact:
            for w,info in self.nav_items:
                opts={k:v for k,v in info.items() if k!='in'}
                if w in self.nav.values(): opts['padx']=(10,26)
                w.pack(**opts)
        self.nav_toggle.lift()
        if self.outer: self.outer.pack_configure(padx=8 if compact else 26,pady=8 if compact else 24)
def check():
    with tempfile.TemporaryDirectory() as t:
        original=Path(os.environ['LOCALAPPDATA'])/'SerenityEpicArrival'/'data'
        for f in original.glob('*.json'): shutil.copy2(f,t)
        os.environ['SERENITY_EPIC_ARRIVAL_DATA_DIR']=t
        r=tk.Tk()
        app=Nexus(r,base.load_modules(),sound=False,auto=False)
        try:
            for m in app.modules:
                app.show(m['name'],quiet=True); app.begin(m)
            app.show('Epic Arrival',quiet=True); r.geometry('690x750'); r.update()
            epic=app.epic; head=app.head; voice=app.voice
            app.apply_nav(False); r.update(); before=app.outer.winfo_width()
            app.nav_toggle.invoke(); r.update(); after=app.outer.winfo_width()
            assert app.nav_compact and app.nav_side.winfo_width()==22
            assert after-before>=200,(before,after)
            assert all(not w.winfo_ismapped() for w,_ in app.nav_items)
            assert app.nav_toggle.winfo_ismapped() and app.nav_toggle.winfo_x()==0
            assert abs(app.nav_toggle.winfo_y()+28-app.nav_side.winfo_height()/2)<=1
            assert app.active=='Epic Arrival' and app.epic is epic
            app.nav_toggle.invoke(); r.update()
            assert app.nav_side.winfo_width()==225 and all(w.winfo_ismapped() for w,_ in app.nav_items)
            assert app.nav_toggle.winfo_x()==203
            for name in ('Head Tracker','Voice Command','Settings','Epic Arrival'):
                app.nav[name].invoke(); r.update(); assert app.active==name
            assert app.epic is epic and app.head is head and app.voice is voice
            assert not epic._running and not head.running and voice.status.get()=='MUTED'
            print('PASS: centered edge toggle, completely hidden navigation, content width',before,'->',after,'; all module identities preserved')
        finally: app.close()
if __name__=='__main__':
    if '--nav-check' in sys.argv: check()
    else:
        r=tk.Tk(); app=Nexus(r,base.load_modules()); r.mainloop()
