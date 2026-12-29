"""Dedicated read-only Command Center. Existing module pages are never reparented."""
import math,time
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
import dashboard as base
from epic_native_v11 import _owner_timer_dial

BG='#0a1422'; PANEL='#0c1c2d'; STAT='#102335'; LINE='#29455d'
TEXT='#edf7ff'; MUTED='#91adc3'; BLUE='#70ddff'; GREEN='#9ce9cd'; GOLD='#ffce8c'

class CommandCenter:
    def __init__(self,app,page):
        self.app,self.page=app,page
        self.mounted=False;self._job=None;self._layout_job=None;self._epic_job=None
        self._status={};self._fixed={};self._last_values={};self._shape=None
        self._voice_halo=None
        self._dial=SimpleNamespace(_running=False,_state='STANDBY')
        self.unavailable=set()
        self.mode=tk.StringVar(master=page,value='Fit All')
        self.build()

    def build(self):
        self.page.configure(bg=BG)
        top=tk.Frame(self.page,bg=BG)
        top.pack(fill='x',padx=7,pady=(4,12))
        left=tk.Frame(top,bg=BG)
        left.pack(side='left',fill='x',expand=True)
        self.eyebrow=tk.Label(left,text='FLIGHT NEXUS  /  DASHBOARD',bg=BG,fg=MUTED,
                             font=('Consolas',9,'bold'),anchor='w')
        self.eyebrow.pack(fill='x')
        self.title=tk.Label(left,text='Command Center',bg=BG,fg=TEXT,
                            font=('Segoe UI',26,'bold'),anchor='w')
        self.title.pack(fill='x')
        buttons=tk.Frame(top,bg=BG)
        buttons.pack(side='right',anchor='s')
        self.fit={}
        for name in ('Fit All','Original Size'):
            b=self.app.button(buttons,name,lambda n=name:self.change_mode(n))
            b.configure(font=('Segoe UI',9,'bold'),pady=4,padx=7)
            b.pack(side='left',padx=(3,0))
            self.fit[name]=b
        host=tk.Frame(self.page,bg=BG)
        host.pack(fill='both',expand=True)
        self.canvas=c=tk.Canvas(host,bg=BG,bd=0,highlightthickness=0)
        self.scroll_lane=tk.Frame(host,width=10,bg=BG)
        self.scroll_lane.pack(side='right',fill='y');self.scroll_lane.pack_propagate(False)
        self.scroll=ttk.Scrollbar(self.scroll_lane,orient='vertical',command=c.yview,style='Nexus.Vertical.TScrollbar')
        c.configure(yscrollcommand=self.scroll.set)
        c.pack(side='left',fill='both',expand=True)
        self.epic=tk.Canvas(c,bg=PANEL,bd=0,highlightthickness=0)
        for w in (c,self.epic):
            w.bind('<MouseWheel>',self._wheel)
        c.bind('<Configure>',self._schedule_layout)

    def _wheel(self,e):
        if e.delta:self.canvas.yview_scroll(-int(e.delta/120) or (-1 if e.delta>0 else 1),'units')
        return 'break'

    def change_mode(self,name):
        self.mode.set(name)
        self._schedule_layout()

    def _schedule_layout(self,_e=None):
        if self.mounted and self._layout_job is None:
            self._layout_job=self.page.after(38,self.layout)

    def _rect(self,x,y,w,h,r,fill,outline=''):
        z=x+w;t=y+h
        points=(x+r,y,z-r,y,z,y,z,y+r,z,t-r,z,t,z-r,t,x+r,t,x,t,x,t-r,x,y+r,x,y)
        self.canvas.create_polygon(points,smooth=True,splinesteps=14,fill=fill,outline=outline,width=1)

    def _text(self,x,y,text,n,color=TEXT,b=False,mono=False,anchor='w',key=None,width=0):
        tag=self.canvas.create_text(x,y,text=text,fill=color,anchor=anchor,width=width,
            font=('Consolas' if mono else 'Segoe UI',n,'bold' if b else 'normal'))
        if key:self._fixed[key]=tag
        return tag

    def _card(self,x,y,w,h,name,key):
        c=self.canvas
        self._rect(x,y,w,h,14,PANEL,LINE)
        c.create_line(x+13,y+40,x+w-13,y+40,fill=LINE)
        self._text(x+15,y+20,name,12,TEXT,True)
        bw=120 if w>=305 else 108
        xx=x+w-bw-11
        pill=c.create_rectangle(xx,y+9,x+w-11,y+31,fill='#192b3d',outline='')
        dot=c.create_oval(xx+8,y+17,xx+14,y+23,fill=MUTED,outline='')
        txt=self._text(xx+20,y+20,'STANDBY',8,MUTED,True,True)
        self._status[key]=(pill,dot,txt)

    def _set(self,key,value,color=None):
        if self._last_values.get(key)==(value,color) or key not in self._fixed:return
        opts={'text':value}
        if color:opts['fill']=color
        self.canvas.itemconfigure(self._fixed[key],**opts)
        self._last_values[key]=(value,color)

    def _badge(self,key,value,kind):
        if self._last_values.get('badge_'+key)==(value,kind) or key not in self._status:return
        fg,bg={'active':(GREEN,'#14392f'),'idle':('#b4c8d8','#192b3d'),'attention':(GOLD,'#3d2d1c')}[kind]
        pill,dot,txt=self._status[key]
        c=self.canvas
        c.itemconfigure(pill,fill=bg);c.itemconfigure(dot,fill=fg);c.itemconfigure(txt,fill=fg,text=value)
        self._last_values['badge_'+key]=(value,kind)

    def layout(self):
        self._layout_job=None
        if not self.mounted:return
        c=self.canvas; w,h=c.winfo_width(),c.winfo_height()
        if w<200 or h<100:return
        shape=(w,h,self.mode.get())
        if self._shape==shape:return
        self._shape=shape
        old=c.yview()[0]
        fit=self.mode.get()=='Fit All'
        root=self.page.winfo_toplevel()
        portrait=root.winfo_height()>=root.winfo_width()*.98
        compact=w<655 or portrait
        self._portrait_layout=compact
        for label,b in self.fit.items():
            b.configure(bg='#1c3b55' if label==self.mode.get() else '#10273d',fg=BLUE if label==self.mode.get() else TEXT)
        self.title.configure(font=('Segoe UI',18 if w<460 else 26,'bold'))
        if w<430:self.eyebrow.pack_forget()
        elif not self.eyebrow.winfo_manager():self.eyebrow.pack(fill='x',before=self.title)
        c.delete('all');self._status.clear();self._fixed.clear();self._last_values.clear()
        self.epic.delete('all')
        margin,gap=7,13
        width=w-2*margin
        body_h=max(232,min(345,round((h-100)*.49))) if fit else 310
        voice_h=(max(300,min(379,round(h*.51))) if fit else 382) if compact else body_h
        epic_h=(169 if fit else 207) if compact else body_h
        if compact:
            spare=56 if fit else 49
            voice_h-=spare
            epic_h+=spare
        head_h=(max(145,min(206,round((h-96)*.35))) if not compact else 145) if fit else 186
        if compact:
            if fit:
                stats_h=88 if width<365 else 58
                compact_head=head_h+(19 if width<430 else 0)
                used=voice_h+epic_h+compact_head+stats_h+3*gap+12
                extra=min(52,max(0,h-used))
                transfer=min(28,52-extra,max(0,voice_h-224))
                voice_h-=transfer
                epic_h+=extra+transfer
            else:
                epic_h+=52
        card_w=width if compact else (width-gap)//2
        xmin=margin
        vx=margin if compact else margin+card_w+gap
        exy=voice_h+gap if compact else 0
        vy=0
        vw=width if compact else width-card_w-gap
        self.voice_box=(vx,vy,vw,voice_h)
        self._card(xmin,exy,card_w,epic_h,'Epic Arrival','epic')
        self._card(vx,vy,vw,voice_h,'Voice Command','voice')
        c.create_window(xmin+12,exy+46,anchor='nw',window=self.epic,width=max(10,card_w-24),height=epic_h-55)
        if self.app.voice is not None:
            if self._voice_halo is None:
                from owner_voice_halo import VoiceHalo
                self._voice_halo=VoiceHalo(self.app.voice,c,embedded=True)
                for widget in (self._voice_halo.frame,self._voice_halo.canvas,self._voice_halo.heading,self._voice_halo.line):
                    widget.bind('<MouseWheel>',self._wheel)
            hv=self._voice_halo
            hv.diameter=min(281 if compact else 267,voice_h-92,vw-26)
            c.create_window(vx+vw/2,vy+47,anchor='n',window=hv.frame,width=vw-24,height=voice_h-53)
        else:
            self._text(vx+vw/2,vy+voice_h/2,'Open Voice Command to set up',12,MUTED,anchor='center')

        sy=max(vy+voice_h,exy+epic_h)+gap; sh=58
        slim=width<365
        if slim:sh=88
        keys=(('DESTINATION DISTANCE','distance'),('QUANTUM SPEED','speed'),('HUD TRACKING','hud'))
        for i,(title,key) in enumerate(keys):
            if slim:
                sx=xmin; rw=width; row=sy+i*30
                self._rect(sx,row,rw,26,5,STAT,LINE)
                self._text(sx+10,row+13,title,8,MUTED,True,True)
                self._text(sx+rw-10,row+13,'--',10,TEXT,True,True,anchor='e',key=key)
            else:
                tile=(width-2*8)//3
                sx=xmin+i*(tile+8);rw=width-(sx-xmin) if i==2 else tile
                self._rect(sx,sy,rw,sh,8,STAT,LINE)
                cap={'distance':'DISTANCE','speed':'QT SPEED','hud':'HUD TRACK'}[key] if width<570 else title
                self._text(sx+11,sy+14,cap,8,MUTED,True,True)
                self._text(sx+11,sy+37,'--',15 if width>=570 else 11,TEXT,True,True,key=key)

        hy=sy+sh+gap
        if width<430:head_h+=19
        self._card(xmin,hy,width,head_h,'Head Tracker','head')
        crossx=xmin+52; crossy=hy+(77 if width<430 else (head_h+40)//2)
        for radius in (18,29):c.create_oval(crossx-radius,crossy-radius,crossx+radius,crossy+radius,outline='#32536d')
        c.create_line(crossx-35,crossy,crossx+35,crossy,fill='#36526d')
        c.create_line(crossx,crossy-35,crossx,crossy+35,fill='#36526d')
        self._head_dot=c.create_oval(crossx-2,crossy-2,crossx+2,crossy+2,fill='#7195b2',outline='')
        self._cross=(crossx,crossy)
        self._head_pt=None
        caption_w=width-115 if width<430 else (max(94,int(width*.57)-119))
        self._text(xmin+101,crossy-11,'',13 if width>=430 else 11,TEXT,True,key='head_title',width=caption_w)
        self._text(xmin+101,crossy+15,'',9,MUTED,key='head_sub',width=caption_w)
        left=int(width*.57) if width>=430 else 21
        total=width-left-10;cell=total/3
        yrow=crossy-18 if width>=430 else hy+124
        for i,key in enumerate(('yaw','pitch','roll')):
            x=xmin+left+i*cell
            c.create_line(x,yrow-9,x,yrow+35,fill=LINE)
            self._text(x+11,yrow,key.upper(),8,MUTED,True,True)
            self._text(x+11,yrow+24,'--',12,TEXT,True,True,key=key)
        extent=hy+head_h+12
        c.configure(scrollregion=(0,0,w,extent))
        c.yview_moveto(old if extent>h else 0)
        if extent>h:
            self.scroll.pack(fill='both',expand=True)
        else:
            self.scroll.pack_forget()

    def _paint_voice(self,voice,now):
        if voice is None:
            self._badge('voice','SETUP NEEDED','attention');return
        hv=self._voice_halo
        if hv is not None:hv.draw(now)
        v=voice.status.get()
        if hv is not None and hv.mode=='reply':self._badge('voice','AI REPLY','active')
        elif v=='LISTENING':self._badge('voice','LISTENING','active')
        elif v in ('MIC ERROR','MODEL ERROR','MODEL MISSING'):self._badge('voice','MIC ISSUE','attention')
        else:self._badge('voice','MUTED' if v=='MUTED' else 'STANDBY','idle')

    def _paint_head(self,head):
        xy=None
        if head is None:
            self._badge('head','SETUP NEEDED','attention')
            self._set('head_title','Set up camera');self._set('head_sub','Open Head Tracker')
        elif head.running:
            p=head.preview
            status=p.status.get()
            self._badge('head','TRACKING' if status.startswith('Face detected.') else 'ACQUIRING','active')
            self._set('head_title','Camera active')
            self._set('head_sub','Game output on' if p.ft_writer is not None else 'Game output off')
            xy=p.last_target[:2] if status.startswith('Face detected.') and p.last_target is not None else None
        elif head.state.get()=='TRACKER ERROR':
            self._badge('head','CAMERA ISSUE','attention');self._set('head_title','Check Head Tracker')
            self._set('head_sub','Game output off')
        else:
            self._badge('head','STANDBY','idle');self._set('head_title','Camera standby')
            self._set('head_sub','Game output off')
        self._set('yaw',f'{float(xy[0]):+.1f}\u00b0' if xy is not None else '\u2014')
        self._set('pitch',f'{float(xy[1]):+.1f}\u00b0' if xy is not None else '\u2014')
        self._set('roll','Locked' if head is not None and head.running else '\u2014')
        sx,sy=self._cross
        if xy is not None:
            sx+=max(-1,min(1,float(xy[0])/170))*23
            sy-=max(-1,min(1,float(xy[1])/105))*23
        point=(round(sx),round(sy))
        if point!=self._head_pt:
            self._head_pt=point
            self.canvas.coords(self._head_dot,point[0]-3,point[1]-3,point[0]+3,point[1]+3)

    def _paint_epic(self,engine,now):
        if engine is None:
            sample=(None,None,'STANDBY','AWAITING QUANTUM',99)
            self._dial._running=False;self._dial._state='STANDBY'
            self._badge('epic','SETUP NEEDED','attention'); read=('--','--','OFFLINE')
        else:
            sample=engine.owner_display_eta()
            self._dial._running=engine._running;self._dial._state=engine._state
            if engine._state=='ERROR':
                self._badge('epic','SCANNER ERROR','attention')
            elif engine._running and sample[0] is not None and sample[0]>0:
                self._badge('epic','IN QUANTUM','active')
            elif engine._running and sample[2]=='AWAITING ARRIVAL':
                self._badge('epic','AWAITING EXIT','attention')
            elif engine._running and engine._state not in ('READY','STANDBY'):
                self._badge('epic','MONITORING','active')
            else:self._badge('epic','STANDBY','idle')
            read=engine.owner_display_readouts(sample[-1])
        for key,value in zip(('distance','speed','hud'),read):
            self._set(key,value,GREEN if key=='hud' and value=='LOCKED' else TEXT)
    def _animate_epic(self):
        self._epic_job=None
        if not self.mounted:return
        w,h=self.epic.winfo_width(),self.epic.winfo_height()
        if w>=100 and h>=80 and self.epic.winfo_viewable():
            engine=self.app.epic
            if engine is None:
                seconds,trip,label,detail=None,None,'STANDBY','AWAITING QUANTUM'
            else:
                seconds,trip,label,detail,_=engine.owner_display_eta()
                self._dial._running,self._dial._state=engine._running,engine._state
            if seconds is not None:detail='EST. REMAINING'
            _owner_timer_dial(self._dial,self.epic,w,h,seconds,trip,label,detail)
        self._epic_job=self.page.after(28,self._animate_epic)

    def tick(self):
        self._job=None
        if not self.mounted:return
        if self._shape is not None and self.canvas.winfo_ismapped():
            now=time.monotonic()
            self._paint_epic(self.app.epic,now)
            self._paint_voice(self.app.voice,now)
            self._paint_head(self.app.head)
        self._job=self.page.after(82,self.tick)

    def mount(self):
        if self.mounted:return
        self.unavailable.clear()
        for name in ('Epic Arrival','Voice Command','Head Tracker'):
            try:self.app.ensure(name)
            except RuntimeError:self.unavailable.add(name)
        self.mounted=True;self._shape=None;self._voice_last=None
        self._schedule_layout()
        self.tick()
        self._animate_epic()
        self.canvas.yview_moveto(0)

    def unmount(self):
        self.mounted=False
        for job in ('_job','_layout_job','_epic_job'):
            pending=getattr(self,job)
            if pending is not None:
                try:self.page.after_cancel(pending)
                except tk.TclError:pass
                setattr(self,job,None)
        if self._voice_halo is not None:self._voice_halo.sound=None;self._voice_halo.pcm=None

