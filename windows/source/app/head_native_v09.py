import math
import os, mmap, struct, uuid, subprocess, tempfile, time, json
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
from PIL import Image, ImageTk
import dashboard as base
import head_native as old
import head_profile as profile

EXE=Path(__file__).resolve().parent.parent/'engines'/'head'/'opentrack.exe'
PROFILE=EXE.parent/'ini'/'SC.ini'
SIZE=16+320*240*3
def read_frame(mem):
    seq,w,h,n=struct.unpack('<IIII',mem[:16])
    if not seq or seq%2 or not (0<w<=320 and 0<h<=240 and n==w*h*3): return None
    raw=mem[16:16+n]
    if struct.unpack('<I',mem[:4])[0]!=seq: return None
    return seq,Image.frombytes('RGB',(w,h),raw,'raw','BGR')

class HeadPage(old.HeadPage):
    def __init__(self,app,parent):
        self.app=app; self.parent=parent; self.proc=None; self.temp=None; self.job=None; self.waiting=False
        self.pending_start=False; self.running=False; self.mem=None; self.seq=0; self.photo=None; self.pose=[0.]*6
        self.state=tk.StringVar(value='TRACKING OFF')
        bar=tk.Frame(parent,bg=base.PANEL); bar.pack(fill='x',padx=18,pady=10)
        app.label(bar,'NeuralNet  |  Accela  |  FreeTrack  |  SC.ini',11,base.MUTED).pack(anchor='w')
        tk.Label(bar,textvariable=self.state,bg=base.PANEL,fg=base.CYAN,font=('Segoe UI',12,'bold')).pack(anchor='w')
        buttons=tk.Frame(bar,bg=base.PANEL); buttons.pack(anchor='w',pady=6)
        for title,action in [('START TRACKING',self.start),('STOP',self.stop),('CENTER',lambda:self.send('center')),('TRACKING VIEW',self.view),('SETTINGS',self.settings)]:
            app.button(buttons,title,action).pack(side='left',padx=(0,8))
        self.content=tk.Frame(parent,bg=base.PANEL); self.content.pack(fill='both',expand=True,padx=16,pady=5)
        self.display=tk.Frame(self.content,bg=base.PANEL)
        split=tk.Frame(self.display,bg=base.PANEL); split.pack(fill='both',expand=True)
        split.grid_columnconfigure(0,weight=1,uniform='panels'); split.grid_columnconfigure(1,weight=1,uniform='panels'); split.grid_rowconfigure(0,weight=1)
        left=tk.Frame(split,bg=base.PANEL); right=tk.Frame(split,bg=base.PANEL)
        left.grid(row=0,column=0,sticky='nsew',padx=(0,6)); right.grid(row=0,column=1,sticky='nsew',padx=(6,0))
        app.label(left,'MAPPED HEAD POSE',12,base.CYAN,True).pack(anchor='w',pady=4)
        app.label(right,'CAMERA / NEURALNET VIEW',12,base.CYAN,True).pack(anchor='w',pady=4)
        self.canvas=tk.Canvas(left,bg='#091b2b',highlightthickness=0,height=250,width=300); self.canvas.pack(fill='both',expand=True)
        self.canvas.bind('<Configure>',lambda e:self.draw())
        self.cam=tk.Label(right,bg='#091b2b',fg=base.MUTED,text='CAMERA OFF\nStart tracking to see the preview',font=('Segoe UI',11),anchor='center')
        self.cam.pack(fill='both',expand=True)
        self.values=tk.StringVar(value='X --   Y --   Z --   YAW --   PITCH --   ROLL --')
        tk.Label(self.display,textvariable=self.values,bg=base.PANEL,fg=base.TEXT,font=('Consolas',11)).pack(pady=10)
        app.label(self.display,'Local preview only | No recording | Camera opens only when Start is pressed',10,base.MUTED).pack(anchor='w')
        self.editor=None; self.view()
    def view(self):
        if self.editor: self.editor.pack_forget()
        self.display.pack(fill='both',expand=True)
    def settings(self):
        self.display.pack_forget()
        if self.editor:
            self.editor.pack(fill='both',expand=True); return
        self.editor=tk.Frame(self.content,bg=base.PANEL); self.editor.pack(fill='both',expand=True)
        top=tk.Frame(self.editor,bg=base.PANEL); top.pack(fill='x')
        self.app.label(top,'PROFILE SETTINGS | Stop tracking before saving',12,base.CYAN,True).pack(side='left')
        self.app.button(top,'SAVE CHANGES',self.save).pack(side='right')
        canvas=tk.Canvas(self.editor,bg=base.PANEL,highlightthickness=0)
        scroll=ttk.Scrollbar(self.editor,orient='vertical',command=canvas.yview); scroll.pack(side='right',fill='y')
        canvas.configure(yscrollcommand=scroll.set); canvas.pack(side='left',fill='both',expand=True)
        inner=tk.Frame(canvas,bg=base.PANEL); win=canvas.create_window((0,0),window=inner,anchor='nw')
        inner.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',lambda e:canvas.itemconfigure(win,width=e.width))
        inner.grid_columnconfigure(1,weight=1)
        self.fields=[]
        options={'fps':['Default','30 FPS','60 FPS','Maximum'],'resolution':['320 x 240','640 x 480','800 x 600','1024 x 768','1280 x 720','1920 x 1080','Default'],'bool':['false','true']}
        for i,(sec,key,label,value,kind) in enumerate(profile.fields(profile.read(PROFILE))):
            self.app.label(inner,label,10,base.TEXT).grid(row=i,column=0,sticky='w',padx=8,pady=3)
            choices=options.get(kind) if isinstance(kind,str) else None
            val=tk.StringVar(value=choices[int(value)] if kind in ('fps','resolution') else value)
            if choices: field=ttk.Combobox(inner,textvariable=val,values=choices,state='readonly')
            else: field=tk.Entry(inner,textvariable=val,bg='#091b2b',fg=base.TEXT,insertbackground=base.CYAN,relief='flat')
            field.grid(row=i,column=1,sticky='ew',padx=8,pady=3,ipady=4)
            self.fields.append((sec,key,val,kind,val.get(),choices))
        self.app.label(inner,'Curve syntax: 20:50; 45:100. Empty = existing engine default. Only changed fields are saved.',10,base.MUTED,wraplength=650).grid(row=len(self.fields),column=0,columnspan=2,sticky='w',pady=10)
    def save(self):
        if self.running or self.pending_start or self.waiting:
            messagebox.showwarning('Tracking active','Stop tracking before changing settings.'); return
        try:
            changes={}
            for sec,key,var,kind,initial,choices in self.fields:
                v=var.get()
                if v==initial: continue
                changes[sec,key]=profile.validate(str(choices.index(v)) if kind in ('fps','resolution') else v,kind)
            if not changes: self.state.set('No settings changed'); return
            if self.proc and self.proc.poll() is None: self.close()
            profile.write(PROFILE,changes)
            self.editor.destroy(); self.editor=None; self.settings()
            self.state.set('Settings saved | Apply on next Start')
        except Exception as e: messagebox.showerror('Settings not saved',str(e))
    def draw(self):
        c=self.canvas; c.delete('all'); w=max(c.winfo_width(),20); h=max(c.winfo_height(),20)
        scale=min(w,h)*.34
        yaw,pitch,roll=[math.radians(v) for v in self.pose[3:6]]
        pitch=-pitch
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
        if base.process_ids(EXE): raise RuntimeError('Close the other Head Tracker first.')
        self.temp=tempfile.TemporaryDirectory(prefix='flight_nexus_head_'); self.path=Path(self.temp.name)
        (self.path/'heartbeat').touch()
        self.map_name='Local\\FlightNexusCamera_'+uuid.uuid4().hex
        self.mem=mmap.mmap(-1,SIZE,tagname=self.map_name); self.seq=0
        env=os.environ.copy(); env['FLIGHT_NEXUS_HEAD_BRIDGE']=str(self.path); env['FLIGHT_NEXUS_CAMERA_MAP']=self.map_name
        self.proc=subprocess.Popen([str(EXE)],cwd=str(EXE.parent),env=env,creationflags=subprocess.CREATE_NO_WINDOW)
        self.waiting=True; self.boot_at=time.monotonic(); self.state.set('STARTING ENGINE'); self.poll()
    def stop(self):
        self.pending_start=False
        self.send('stop'); self.clear_preview()
    def clear_preview(self):
        self.photo=None; self.cam.configure(image='',text='CAMERA OFF\nStart tracking to see the preview')
    def poll(self):
        self.job=None
        if not self.proc or self.proc.poll() is not None:
            self.running=False; self.waiting=False; self.clear_preview(); self.state.set('Engine stopped'); return
        try:
            (self.path/'heartbeat').touch(); status=self.path/'status.json'
            if status.exists() and time.time()-status.stat().st_mtime<3:
                data=json.loads(status.read_text(encoding='utf-8')); self.waiting=False
                if self.pending_start: self.pending_start=False; self.send('start')
                self.running=bool(data['running']); self.pose=data['mapped']
                self.state.set('TRACKING ACTIVE' if self.running else 'TRACKING OFF')
                if self.display.winfo_ismapped():
                    self.draw()
                    self.values.set('   '.join(f'{n} {v:5.1f}' for n,v in zip(('X','Y','Z','YAW','PITCH','ROLL'),self.pose)))
                    if self.running and self.mem:
                        frame=read_frame(self.mem)
                        if frame and frame[0]!=self.seq:
                            self.seq,img=frame; img.thumbnail((max(1,self.cam.winfo_width()),max(1,self.cam.winfo_height())))
                            self.photo=ImageTk.PhotoImage(img); self.cam.configure(image=self.photo,text='')
                        elif not self.photo: self.cam.configure(text='Waiting for camera frames...')
                    elif not self.running: self.clear_preview()
            elif time.monotonic()-self.boot_at>8: self.state.set('Engine not responding')
        except (OSError,ValueError,KeyError): pass
        self.job=self.parent.after(100 if self.running and self.display.winfo_ismapped() else 250,self.poll)
    def close(self):
        super().close()
        if self.mem: self.mem.close(); self.mem=None
        self.proc=None; self.temp=None; self.running=False; self.waiting=False; self.pending_start=False
        self.clear_preview()
