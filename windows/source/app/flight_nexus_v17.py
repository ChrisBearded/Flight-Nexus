"""Flight Nexus 0.17 candidate: consolidated controls, real state, no engine rewrites."""
import sys,os,json,tempfile,shutil,time
from pathlib import Path
import tkinter as tk
import flight_nexus_v16 as prior
import dashboard as base
base.VERSION='0.17'
PREF=Path(os.environ["FLIGHT_NEXUS_DATA_DIR"])/"nexus_start_preferences.json"
NAMES=('Epic Arrival','Head Tracker','Voice Command')
ATTRS=dict(zip(NAMES,('epic','head','voice')))
RED='#f3a3a6'
class Nexus(prior.Nexus):
    def __init__(self,root,modules,sound=True,auto=True):
        self.overview_job=None
        self.overview_rows={}
        self.errors={}
        self.requests={}
        self.testing=not auto
        try: saved=json.loads(PREF.read_text(encoding='utf-8'))
        except (OSError,ValueError):saved={}
        if not isinstance(saved,dict):saved={}
        self.selected={n:tk.BooleanVar(master=root,value=bool(saved.get(n,True))) for n in NAMES}
        super().__init__(root,modules,sound,auto)
    def show(self,page,quiet=False):
        if self.overview_job:
            self.root.after_cancel(self.overview_job);self.overview_job=None
        super().show(page,quiet)
        if page=='Overview' and not self.closing:self.build_overview()
    def save_selection(self):
        if self.testing:return
        try:
            tmp=PREF.with_suffix('.tmp')
            tmp.write_text(json.dumps({n:v.get() for n,v in self.selected.items()}),encoding='utf-8')
            tmp.replace(PREF)
        except OSError as e:self.overview_message.set('Could not save selection: '+str(e))
    def build_overview(self):
        for w in self.body.winfo_children():w.destroy()
        self.overview_rows={}
        self.label(self.body,'FLIGHT CONTROL',22,base.CYAN,True).pack(anchor='w')
        self.label(self.body,'One cockpit. Independent systems.',10,base.MUTED).pack(anchor='w',pady=(0,6))
        row=tk.Frame(self.body,bg=base.BG);row.pack(fill='x',pady=(0,4))
        for col,(title,action) in enumerate((('START ALL',self.start_all),('STOP ALL',self.stop_all))):
            row.columnconfigure(col,weight=1,uniform='all')
            b=self.button(row,title,action)
            b.configure(bg=base.CYAN if col==0 else base.HOVER,fg=base.BG if col==0 else base.TEXT,pady=6)
            if col==0:
                b.bind('<Enter>',lambda e,w=b:w.configure(bg='#79f5f8',fg=base.BG))
                b.bind('<Leave>',lambda e,w=b:w.configure(bg=base.CYAN,fg=base.BG))
            b.grid(row=0,column=col,sticky='ew',padx=3)
        self.overview_message=tk.StringVar(value='Start All uses checked modules. Stop All stops every module.')
        tk.Label(self.body,textvariable=self.overview_message,bg=base.BG,fg=base.MUTED,anchor='w',justify='left',wraplength=520,font=('Segoe UI',9)).pack(fill='x',pady=(0,4))
        for n in NAMES:
            card=tk.Frame(self.body,bg=base.PANEL,highlightthickness=1,highlightbackground=base.EDGE)
            card.pack(fill='x',pady=3)
            top=tk.Frame(card,bg=base.PANEL);top.pack(fill='x',padx=8,pady=(5,0))
            self.label(top,n,13,base.TEXT,True).pack(side='left')
            state=tk.Label(top,text='STANDBY',bg=base.PANEL,fg=base.CYAN,font=('Segoe UI',10,'bold'))
            state.pack(side='right')
            detail=tk.Label(card,text='',bg=base.PANEL,fg=base.MUTED,anchor='w',justify='left',font=('Segoe UI',9),wraplength=500)
            detail.pack(fill='x',padx=8,pady=(2,3))
            controls=tk.Frame(card,bg=base.PANEL);controls.pack(fill='x',padx=5,pady=(0,5))
            check=tk.Checkbutton(controls,text='Include',variable=self.selected[n],command=self.save_selection,bg=base.PANEL,fg=base.TEXT,selectcolor=base.HOVER,activebackground=base.PANEL,activeforeground=base.CYAN,font=('Segoe UI',9),padx=0)
            check.pack(side='left',padx=2)
            toggle=self.button(controls,'START',lambda name=n:self.toggle_module(name))
            toggle.configure(font=('Segoe UI',9,'bold'),padx=6,pady=4);toggle.pack(side='left',padx=3)
            if n=='Head Tracker':
                extra=self.button(controls,'CENTER',self.center_head);extra.configure(font=('Segoe UI',9,'bold'),padx=6,pady=4);extra.pack(side='left',padx=3)
            else:extra=None
            op=self.button(controls,'OPEN',lambda name=n:self.show(name));op.configure(font=('Segoe UI',9,'bold'),padx=6,pady=4);op.pack(side='right',padx=3)
            card.bind('<Configure>',lambda e,w=detail:w.configure(wraplength=max(100,e.width-20)))
            self.overview_rows[n]=(state,detail,toggle,extra)
        self.label(self.body,'Warhorn hotkey and broadcast are enabled separately in Epic Arrival.',9,base.MUTED,wraplength=500,justify='left').pack(anchor='w',pady=(5,0))
        self.refresh_overview()
    def module_obj(self,n):return getattr(self,ATTRS[n],None)
    def ensure(self,n):
        if self.module_obj(n) is not None:return self.module_obj(n)
        # Create the same persistent host normally built on first navigation,
        # without changing the visible page or constructing duplicate engines.
        if n not in self.hosts:
            page=tk.Frame(self.outer,bg=base.BG);self.pages[n]=page
            self.label(page,n.upper(),23,base.CYAN,True).pack(anchor='w')
            note=tk.StringVar(value='Loading module controls...');self.notes[n]=note
            header=tk.Frame(page,bg=base.BG);header.pack(fill='x',pady=7)
            tk.Label(header,textvariable=note,bg=base.BG,fg=base.MUTED,anchor='w',wraplength=650,justify='left').pack(side='left',fill='x',expand=True)
            m=next(m for m in self.modules if m['name']==n)
            self.button(header,'RETRY',lambda:self.begin(m)).pack(side='right',padx=3)
            host=tk.Frame(page,bg=base.PANEL,highlightbackground=base.EDGE,highlightthickness=1)
            host.pack(fill='both',expand=True,pady=(7,0));self.hosts[n]=host
        self.begin(next(m for m in self.modules if m['name']==n))
        obj=self.module_obj(n)
        if obj is None:raise RuntimeError(self.notes[n].get())
        return obj
    def raw_state(self,n):
        o=self.module_obj(n)
        if o is None:return ('STANDBY','Not opened yet')
        if n=='Epic Arrival':
            state=str(o._state)
            if state=='ERROR':return ('ERROR',o.status_var.get())
            if state=='STOPPING':return ('STOPPING',o.status_var.get())
            if o._running:
                w=self.warhorn_state()
                detail=state+' | Hotkey '+('on' if w['hotkey'] else 'off')+' | Broadcast '+('on' if w['broadcast'] else 'off')
                return ('STARTING' if state=='INITIALIZING' else 'ACTIVE',detail)
            w=self.warhorn_state()
            return ('STANDBY','Scanner off | Hotkey '+('on' if w['hotkey'] else 'off')+' | Broadcast '+('on' if w['broadcast'] else 'off'))
        if n=='Head Tracker':
            s=o.state.get()
            if o.running and o.proc and o.proc.poll() is None and s=='TRACKING ACTIVE':return ('ACTIVE','Tracking active | Camera running')
            if o.waiting or o.pending_start:
                if 'not responding' in s.lower():return ('ERROR',s)
                return ('STARTING',s)
            if s not in ('TRACKING OFF','TRACKING ACTIVE','Engine stopped','STARTING ENGINE'):return ('ERROR',s)
            return ('STANDBY',s)
        s=o.status.get()
        alive=bool(o.listener.thread and o.listener.thread.is_alive())
        if s=='LISTENING' and alive and not o.listener.stop_event.is_set():return ('ACTIVE','Listening | '+o.mic_level_text.get())
        if s in ('STARTING','DOWNLOADING MODEL'):return ('STARTING',s)
        if s in ('MIC ERROR','MODEL ERROR','MODEL MISSING'):return ('ERROR',s)
        if alive and o.listener.stop_event.is_set():return ('STOPPING','Microphone stopping')
        return ('STANDBY',s)
    def current(self,n):
        state,detail=self.raw_state(n)
        request=self.requests.get(n)
        if request:
            mode,deadline=request
            if (mode=='start' and state=='ACTIVE') or (mode=='stop' and state=='STANDBY'):
                self.requests.pop(n,None);self.errors.pop(n,None)
            elif state=='ERROR':
                self.requests.pop(n,None)
            elif time.monotonic()>deadline:
                self.requests.pop(n,None);self.errors[n]='No '+mode+' confirmation; open module to inspect.'
            else:return ('STARTING' if mode=='start' else 'STOPPING',detail)
        if n in self.errors and state not in ('STARTING','STOPPING'):return ('ERROR',self.errors[n])
        return state,detail
    def start_module(self,n):
        state,_=self.current(n)
        if state in ('ACTIVE','STARTING','STOPPING') or self.raw_state(n)[0]=='ACTIVE':return
        self.errors.pop(n,None)
        try:
            o=self.ensure(n)
            self.requests[n]=('start',time.monotonic()+25)
            if n=='Head Tracker':o.start()
            else:o._start()
            actual,detail=self.raw_state(n)
            if actual=='STANDBY' and n!='Head Tracker':
                self.requests.pop(n,None);self.errors[n]='Start not confirmed: '+detail
        except Exception as e:
            self.requests.pop(n,None);self.errors[n]=str(e)
    def stop_module(self,n,full=False):
        o=self.module_obj(n)
        self.errors.pop(n,None)
        if o is None:return
        try:
            self.requests[n]=('stop',time.monotonic()+15)
            if n=='Epic Arrival':
                o._watchdog_restart=False
                o._stop_scan()
                if full:
                    o._warhorn_hotkey.close()
                    o._cancel_ptt_jobs();o._auto_ptt.release()
                    o._warhorn.stop();o._broadcast.close();o._discord.close()
                    o.discord_status_var.set(o._discord_status_text())
                    o.warhorn_status_var.set(o._warhorn_status_text())
                    o.broadcast_status_var.set(o._broadcast_status_text())
                    self.refresh_warhorn(False)
            elif n=='Head Tracker':
                o.pending_start=False
                if o.proc and o.proc.poll() is None and (o.path/'command').exists():
                    # Cancel queued start safely by closing the owned native bridge.
                    o.close();o.state.set('TRACKING OFF');o.clear_preview()
                else:o.stop()
            else:
                o.start_after_download=False
                o._stop()
        except Exception as e:
            self.requests.pop(n,None);self.errors[n]=str(e)
    def toggle_module(self,n):
        self.sound.play('click')
        if self.current(n)[0] in ('ACTIVE','STARTING'):self.stop_module(n)
        elif self.current(n)[0]!='STOPPING':self.start_module(n)
        self.refresh_overview(False)
    def start_all(self):
        self.sound.play('click');selected=[n for n in NAMES if self.selected[n].get()]
        self.overview_message.set('Start requested for selected modules.' if selected else 'Select at least one module.')
        for n in selected:self.start_module(n)
        self.refresh_overview(False)
    def stop_all(self):
        self.sound.play('click');self.overview_message.set('Stop requested for all modules, including Warhorn routes.')
        for n in NAMES:self.stop_module(n,full=True)
        self.refresh_overview(False)
    def center_head(self):
        if self.raw_state('Head Tracker')[0]=='ACTIVE':
            self.sound.play('click');self.head.send('center')
    def refresh_overview(self,schedule=True):
        if self.closing or self.active!='Overview':return
        for n,(label,detail,toggle,extra) in self.overview_rows.items():
            state,text=self.current(n)
            color=base.GREEN if state=='ACTIVE' else RED if state=='ERROR' else base.GOLD if state in ('STARTING','STOPPING') else base.CYAN
            label.configure(text=state,fg=color);detail.configure(text=text)
            toggle.configure(text='STOP' if state in ('ACTIVE','STARTING') else 'START',state='disabled' if state=='STOPPING' else 'normal')
            if extra:extra.configure(state='normal' if state=='ACTIVE' else 'disabled')
        if schedule:self.overview_job=self.root.after(500,self.refresh_overview)
    def close(self):
        if self.overview_job:self.root.after_cancel(self.overview_job);self.overview_job=None
        return super().close()
def check():
    with tempfile.TemporaryDirectory() as t:
        p=Path(t)
        original=Path(os.environ['LOCALAPPDATA'])/'SerenityEpicArrival'/'data'
        for f in original.glob('*.json'):shutil.copy2(f,p)
        os.environ['SERENITY_EPIC_ARRIVAL_DATA_DIR']=t
        src=Path(os.environ['APPDATA'])/'Voice Command Recognition Preview'/'settings.json'
        dst=p/'Voice Command Recognition Preview'/'settings.json';dst.parent.mkdir()
        if src.exists():shutil.copy2(src,dst)
        os.environ['APPDATA']=t
        r=tk.Tk();r.withdraw()
        app=Nexus(r,base.load_modules(),sound=False,auto=False)
        try:
            assert app.active=='Overview'
            for n in NAMES:app.ensure(n)
            assert app.active=='Overview' and app.epic and app.voice and app.head
            assert all(app.raw_state(n)[0]=='STANDBY' for n in NAMES)
            assert not app.epic._running and not app.head.running and app.voice.status.get()=='MUTED'
            assert not any(app.warhorn_state().values())
            # Exercise command dispatch with safe stand-ins, never open a second camera/mic/scanner.
            calls=[]
            for n,method,stop in [('Epic Arrival','_start','_stop_scan'),('Head Tracker','start','stop'),('Voice Command','_start','_stop')]:
                o=app.module_obj(n)
                setattr(o,method,lambda name=n:calls.append(('start',name)))
                setattr(o,stop,lambda name=n:calls.append(('stop',name)))
            app.selected['Voice Command'].set(False)
            app.start_all()
            assert calls==[('start','Epic Arrival'),('start','Head Tracker')],calls
            app.stop_all()
            assert calls[-3:]==[('stop',n) for n in NAMES],calls
            app.requests.clear();app.errors.clear()
            # Test failure isolation: one start exception does not prevent later modules.
            def fail():raise RuntimeError('simulated failure')
            app.epic._start=fail
            app.selected['Voice Command'].set(True);calls.clear();app.start_all()
            assert app.errors['Epic Arrival']=='simulated failure' and calls==[('start','Head Tracker'),('start','Voice Command')]
            app.requests.clear();app.errors.clear()
            app.show('Voice Command',quiet=True);app.show('Overview',quiet=True)
            assert app.overview_job and app.voice.status.get()=='MUTED'
            print('PASS: hidden module loading, real standby status, selected start, all stop, failure isolation, page reuse; no live engines started')
        finally:app.close()
if __name__=='__main__':
    if '--overview-check' in sys.argv:check()
    else:
        r=tk.Tk();app=Nexus(r,base.load_modules());r.mainloop()
