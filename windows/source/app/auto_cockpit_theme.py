"""Optional adaptive detector. Worker only captures; Tk thread applies live theme."""
import json,os,queue,threading,time
from pathlib import Path
def path():return Path(os.environ['FLIGHT_NEXUS_DATA_DIR'])/'auto_theme.json'
def settings():
    from theme_engine import DEFAULT,PALETTES
    try:
        data=json.loads(path().read_text(encoding='utf-8'))
        if not isinstance(data,dict):data={}
    except (OSError,ValueError,TypeError):data={}
    base=data.get('base_theme',DEFAULT)
    return {'enabled':data.get('enabled') is True,'return_on_foot':data.get('return_on_foot') is True,
            'base_theme':base if base in PALETTES else DEFAULT}
def preference():return settings()['enabled']
def save(enabled=None,**values):
    data=settings();data.update(values)
    if enabled is not None:data['enabled']=bool(enabled)
    p=path();tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(data,indent=2),encoding='utf-8');tmp.replace(p)

class Controller:
    def __init__(self,app):
        self.app=app;self.root=app.root;self.enabled=False;self.stop=None;self.thread=None
        self.inbox=queue.Queue();self.generation=0;self.after_id=None;self.status='Automatic detection disabled';self.manual_override=False
        config=settings();self.base_theme=config['base_theme'];self.last_mode=None
        self.root.bind('<Destroy>',self.destroyed,add='+')
    def destroyed(self,event):
        if event.widget is self.root:self.disable(persist=False)
    def notify(self):
        var=getattr(self.app,'_auto_theme_status',None)
        if var:
            try:var.set(self.status)
            except Exception:pass
        var=getattr(self.app,'_auto_theme_var',None)
        if var:
            try:var.set(self.enabled)
            except Exception:pass
    def enable(self,persist=True):
        if self.enabled:return
        if persist:save(True)
        self.enabled=True;self.manual_override=False;self.generation+=1;self.stop=threading.Event();self.last_mode=None
        self.status='Searching for supported manufacturer (experimental)'
        self.notify()
        self.thread=threading.Thread(target=self.worker,args=(self.stop,self.generation),name='cockpit-theme',daemon=True)
        self.thread.start();self.poll()
    def disable(self,persist=True):
        self.enabled=False;self.generation+=1
        if self.stop:self.stop.set()
        if self.after_id:
            try:self.root.after_cancel(self.after_id)
            except Exception:pass
            self.after_id=None
        if persist:save(False)
        self.status='Automatic detection disabled';self.notify()
    def set_base(self,name):
        save(base_theme=name);self.base_theme=name
        if self.enabled:self.manual_override=True
        if self.enabled and self.last_mode=='On foot':
            from live_palette import switch
            switch(self.root,name)
            # Do not overwrite the sole Interface Appearance selection.
            self.app._theme_active_status.set('Active: '+name)
    def worker(self,stop,generation):
        from telemetry_auto_theme import Lock,read_sample
        lock=Lock();last=None
        profile=path().parent
        while not stop.is_set():
            sample=read_sample(profile,return_on_foot=True)
            choice=lock.feed(sample)
            if choice:self.inbox.put((generation,'theme',choice))
            status=('Using saved palette' if sample and lock.held=='On foot' else 'Telemetry recognized: '+lock.held if sample and lock.held else
                    'Holding current palette')
            if status!=last:self.inbox.put((generation,'status',status));last=status
            stop.wait(.5)

    def poll(self):
        self.after_id=None
        if not self.enabled or getattr(self.app,'closing',False):return
        from live_palette import switch
        from theme_engine import selected
        try:
            while True:
                generation,kind,value=self.inbox.get_nowait()
                if generation!=self.generation:continue
                if self.manual_override:
                    self.status='Manual palette selected; toggle Automatic Theme to resume';self.notify();continue
                if kind=='theme':
                    try:
                        self.last_mode=value
                        target=self.base_theme if value=='On foot' else value
                        switch(self.root,target)
                        # Active ship colors change, but the top dropdown
                        # always represents the owner's preferred home theme.
                        combo=getattr(self.app,'_appearance_combo',None)
                        if combo is not None and combo.winfo_exists():
                            self.app._theme_active_status.set('Active: '+selected())
                        self.status='Using saved palette: '+target if value=='On foot' else 'Locked: '+value
                    except Exception as exc:
                        self.disable()
                        self.status='Theme change failed; detection disabled: '+str(exc)
                elif kind=='error':
                    self.disable();self.status='Detector unavailable: '+value
                else:self.status=value
                self.notify()
        except queue.Empty:pass
        if self.enabled:self.after_id=self.root.after(250,self.poll)

def install(app):
    app._auto_theme=Controller(app)
    if preference():app._auto_theme.enable(persist=False)
def attach(app,card):
    import tkinter as tk
    import dashboard as base
    if not hasattr(app,'_auto_theme'):install(app)
    ctl=app._auto_theme
    app._auto_theme_var=tk.BooleanVar(master=card,value=ctl.enabled)
    app._auto_theme_status=tk.StringVar(master=card,value=ctl.status)
    def toggle():
        app.sound.play('click')
        try:
            if app._auto_theme_var.get():
                home=getattr(app,'_theme_choice',None)
                if home is not None:ctl.set_base(home.get())
                ctl.enable()
            else:
                ctl.disable()
                # When automatic mode ends, return to the owner's chosen UI.
                from live_palette import switch
                switch(app.root,ctl.base_theme)
                active=getattr(app,'_theme_active_status',None)
                if active is not None:active.set('Active: '+ctl.base_theme)
        except Exception as exc:
            ctl.disable(persist=False);ctl.status='Could not save automatic setting: '+str(exc);ctl.notify()
    tk.Checkbutton(card,text='Automatic manufacturer theme',variable=app._auto_theme_var,
        command=toggle,bg=base.PANEL,fg=base.TEXT,activebackground=base.PANEL,activeforeground=base.CYAN,
        selectcolor=base.PANEL,anchor='w',font=('Segoe UI',10)).pack(fill='x',pady=(6,0))
    tk.Label(card,textvariable=app._auto_theme_status,bg=base.PANEL,fg=base.CYAN,
        anchor='w',justify='left',wraplength=420,font=('Segoe UI',9)).pack(fill='x')
    tk.Label(card,text='Missing telemetry keeps the current palette.',bg=base.PANEL,fg=base.TEXT,anchor='w').pack(fill='x')
