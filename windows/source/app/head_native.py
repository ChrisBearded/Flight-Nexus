"""Native Flight Nexus controls for the separate Qt head tracker bridge."""
import json, math, os, subprocess, tempfile, time
from pathlib import Path
import tkinter as tk
import dashboard as base

EXE=Path(__file__).resolve().parent.parent/'engines'/'head'/'opentrack.exe'

class HeadPage:
    def __init__(self,app,parent):
        self.app=app; self.parent=parent; self.proc=None; self.temp=None; self.job=None; self.waiting=False
        self.state=tk.StringVar(value='TRACKING OFF')
        self.pose=[0.]*6
        head=tk.Frame(parent,bg=base.PANEL); head.pack(fill='x',padx=20,pady=18)
        app.label(head,'HEAD TRACKER',22,base.CYAN,True).pack(anchor='w')
        app.label(head,'NeuralNet  |  Accela  |  FreeTrack  |  SC.ini',11,base.MUTED).pack(anchor='w',pady=5)
        tk.Label(head,textvariable=self.state,bg=base.PANEL,fg=base.CYAN,font=('Segoe UI',12,'bold')).pack(anchor='w')
        buttons=tk.Frame(head,bg=base.PANEL); buttons.pack(anchor='w',pady=9)
        for title,action in [('START TRACKING',self.start),('STOP',lambda:self.send('stop')),('CENTER',lambda:self.send('center'))]:
            app.button(buttons,title,action).pack(side='left',padx=(0,10))
        self.canvas=tk.Canvas(parent,bg='#091b2b',highlightthickness=0,height=330)
        self.canvas.pack(fill='both',expand=True,padx=20,pady=4)
        self.canvas.bind('<Configure>',lambda e:self.draw())
        self.values=tk.StringVar(value='X --   Y --   Z --   YAW --   PITCH --   ROLL --')
        tk.Label(parent,textvariable=self.values,bg=base.PANEL,fg=base.TEXT,font=('Consolas',12)).pack(pady=16)
        app.label(parent,'Live pose appears after Start. Advanced curves and camera configuration still use the original profile.',10,base.MUTED,wraplength=900,justify='left').pack(anchor='w',padx=20,pady=(0,12))
    def draw(self):
        c=self.canvas; c.delete('all'); w=max(c.winfo_width(),20); h=max(c.winfo_height(),20)
        scale=min(w,h)*.34
        yaw,pitch,roll=[math.radians(v) for v in self.pose[3:6]]
        def project(x,y,z):
            x,z=x*math.cos(yaw)+z*math.sin(yaw),-x*math.sin(yaw)+z*math.cos(yaw)
            y,z=y*math.cos(pitch)-z*math.sin(pitch),y*math.sin(pitch)+z*math.cos(pitch)
            x,y=x*math.cos(roll)-y*math.sin(roll),x*math.sin(roll)+y*math.cos(roll)
            return w/2+x*scale,h/2-y*scale
        def shell(a,b): return project(.76*math.sin(a)*math.cos(b),1.04*math.cos(a),.83*math.sin(a)*math.sin(b))
        for k in range(1,10):
            a=math.pi*k/10
            pts=[shell(a,2*math.pi*i/48) for i in range(49)]
            c.create_line(*sum((list(p) for p in pts),[]),fill='#247b92')
        for k in range(16):
            b=2*math.pi*k/16
            pts=[shell(math.pi*i/24,b) for i in range(25)]
            c.create_line(*sum((list(p) for p in pts),[]),fill=base.CYAN,width=1)
        x,y=project(0,0,.83); c.create_oval(x-5,y-5,x+5,y+5,fill=base.CYAN,outline='')
    def boot(self):
        if self.proc and self.proc.poll() is None: return
        if not EXE.is_file(): raise RuntimeError('Bridge build missing')
        if base.process_ids(EXE): raise RuntimeError('Close the standalone Head Tracker first.')
        self.temp=tempfile.TemporaryDirectory(prefix='flight_nexus_head_')
        self.path=Path(self.temp.name)
        (self.path/'heartbeat').touch()
        env=os.environ.copy(); env['FLIGHT_NEXUS_HEAD_BRIDGE']=str(self.path)
        self.proc=subprocess.Popen([str(EXE)],cwd=str(EXE.parent),env=env,creationflags=subprocess.CREATE_NO_WINDOW)
        self.waiting=True; self.boot_at=time.monotonic(); self.state.set('STARTING ENGINE')
        self.poll()
    def start(self):
        self.app.sound.play('start')
        try:
            self.boot()
            if self.waiting: self.pending_start=True
            else: self.send('start')
        except Exception as e: self.state.set(str(e))
    def send(self,cmd):
        if not self.proc or self.proc.poll() is not None:
            self.state.set('TRACKING OFF'); return
        if (self.path/'command').exists():
            self.state.set('Previous command pending'); return
        tmp=self.path/'command.tmp'; tmp.write_text(cmd,encoding='ascii'); tmp.replace(self.path/'command')
        if cmd=='stop': self.pending_start=False; self.app.sound.play('stop')
    def poll(self):
        self.job=None
        if self.proc is None or self.proc.poll() is not None:
            self.state.set('Engine stopped'); return
        try:
            (self.path/'heartbeat').touch()
            status=self.path/'status.json'
            if status.exists() and time.time()-status.stat().st_mtime<3:
                data=json.loads(status.read_text(encoding='utf-8'))
                self.waiting=False
                if getattr(self,'pending_start',False):
                    self.pending_start=False; self.send('start')
                self.pose=data['mapped']; self.draw()
                self.state.set('TRACKING ACTIVE' if data['running'] else 'TRACKING OFF')
                self.values.set('   '.join(f'{n} {v:5.1f}' for n,v in zip(('X','Y','Z','YAW','PITCH','ROLL'),self.pose)))
            elif time.monotonic()-self.boot_at>8:
                self.state.set('Engine not responding; stop and retry')
        except (OSError,ValueError,KeyError): pass
        self.job=self.parent.after(200,self.poll)
    def close(self):
        if self.job: self.parent.after_cancel(self.job); self.job=None
        if self.proc and self.proc.poll() is None:
            try:
                tmp=self.path/'quit.tmp'; tmp.write_text('quit',encoding='ascii'); tmp.replace(self.path/'command')
                self.proc.wait(timeout=5)
            except (OSError,subprocess.TimeoutExpired):
                self.proc.terminate(); self.proc.wait(timeout=3)
        if self.temp: self.temp.cleanup()
