"""Read-only optical cockpit presentation. No tracking, camera or game I/O."""
import tkinter as tk
import math,time
from functools import lru_cache

BG='#081722';GRID='#122d3c';EDGE='#2d5368';CYAN='#69dcea'
MUTED='#7798ad';TEXT='#e4f5ff';GREEN='#58e0a8';GOLD='#edbb70'

def snapshot(v):
    live=v.cam is not None
    status=v.status.get()
    locked=live and status.startswith('Face detected.') and v.last_target is not None
    mapped=tuple(float(x) for x in v.last_target[:2]) if locked else None
    fps=float(v.fps) if live and v.fps else None
    return (live,locked,mapped,fps,bool(live and v.ft_writer is not None),tuple(v.center_locks))

class OpticalDisplay:
    def __init__(self,page,host,caption):
        self.page=page;self.host=host;self.preview=page.preview
        self.canvas=tk.Canvas(host,bg=BG,highlightthickness=0,borderwidth=0)
        self.canvas.pack(fill='both',expand=True,padx=9,pady=(4,9))
        from command_center_privacy import hidden
        self.preview.privacy_hidden=hidden()
        self._privacy_icon=None
        self._privacy_icon_size=None
        self.privacy_toggle=tk.Button(host,text='SHOW PREVIEW' if self.preview.privacy_hidden else 'HIDE PREVIEW',
                         command=self.toggle_preview,bg='#172d3c',fg='#69dcea',
                         activebackground='#21465b',activeforeground='#ffffff',
                         relief='flat',bd=0,font=('Segoe UI',9,'bold'),padx=9,pady=3)
        self.privacy_toggle.pack(side='top',anchor='e',padx=12,pady=(0,2),before=self.canvas)
        self.video=self.preview.video
        self.video.pack_forget()
        self.video.configure(bg='#091722',fg=MUTED,font=('Segoe UI',12))
        self._last=None
        self._sphere_photo=None
        self._sphere_radius=None
        self.canvas.bind('<Configure>',lambda e:self.redraw(force=True))
        self.canvas.bind('<Map>',lambda e:self.redraw(force=True))
        self.job=None
        self.host.bind('<Destroy>',self.close,add='+')
        self.tick()
    def toggle_preview(self):
        from command_center_privacy import save
        value=not self.preview.privacy_hidden
        save(value)
        self.preview.privacy_hidden=value
        self.privacy_toggle.configure(text='SHOW PREVIEW' if value else 'HIDE PREVIEW')
        self._last=None
        self.redraw(force=True)
    def draw_privacy_icon(self,c,cx,cy,w,h):
        from PIL import Image,ImageTk
        from pathlib import Path
        logo=Path(__file__).parent/'epic_module'/'src'/'quantum_epic_arrival.ico'
        size=max(24,min(w-20,h-20,116))
        if self._privacy_icon is None or self._privacy_icon_size!=size:
            with Image.open(logo) as icon:
                original=icon.convert('RGBA')
            original.thumbnail((size,size),Image.Resampling.LANCZOS)
            self._privacy_icon=ImageTk.PhotoImage(original,master=c)
            self._privacy_icon_size=size
        c.create_image(cx,cy,image=self._privacy_icon,anchor='center')
    def close(self,e=None):
        if e is not None and e.widget is not self.host:return
        if self.job is not None:
            try:self.host.after_cancel(self.job)
            except tk.TclError:pass
        self.job=None
    def tick(self):
        if not self.host.winfo_exists():return
        if self.canvas.winfo_ismapped():
            snap=snapshot(self.preview)
            self.redraw(sample=snap)
        self.job=self.host.after(120,self.tick)
    def redraw(self,force=False,sample=None):
        c=self.canvas;w=c.winfo_width();h=c.winfo_height()
        if w<100 or h<70:return
        live,locked,angles,fps,output,locks=sample if sample is not None else snapshot(self.preview)
        hidden=bool(getattr(self.preview,'privacy_hidden',False))
        centered=bool(locked and angles is not None and max(abs(a) for a in angles)<2)
        center='CENTERED' if centered else 'OFFSET' if locked else 'UNAVAILABLE'
        cam='TRACKING' if locked else 'FACE LOST' if live else 'CAMERA OFF'
        out='SENDING' if locked and output else 'NO FACE' if output else 'OFF'
        state=(w,h,live,locked,angles,output,hidden)
        if not force and state==self._last:return
        self._last=state
        c.delete('all')
        def txt(x,y,label,color=TEXT,size=9,bold=False):
            return c.create_text(x,y,text=label,fill=color,font=('Segoe UI',size,'bold' if bold else 'normal'),anchor='w')
        c.create_rectangle(0,0,w-1,h-1,fill=BG,outline=EDGE)
        for i,(name,value,color) in enumerate((
            ('CAMERA',cam,GREEN if locked else GOLD if live else MUTED),
            ('CENTER',center,GREEN if centered else CYAN if locked else MUTED),
            ('GAME OUTPUT',out,GREEN if locked and output else GOLD if output else MUTED))):
            x=8+i*(w-16)/3;edge=8+(i+1)*(w-16)/3
            c.create_rectangle(x,8,edge-4,42,fill='#0d2130',outline=EDGE)
            txt(x+6,17,name,MUTED,7,True);txt(x+6,31,value,color,8,True)
        left=9;middle=round(w*.50);right=w-9;top=51;bottom=h-12
        if bottom-top<52:return
        c.create_rectangle(left,top,middle-4,bottom,fill='#091722',outline=EDGE)
        c.create_rectangle(middle+4,top,right,bottom,fill='#091722',outline=EDGE)
        txt(left+7,top+11,'CAMERA PREVIEW',CYAN,8,True)
        txt(middle+11,top+11,'HEAD POSITION',CYAN,8,True)
        fw=max(12,middle-left-22);fh=max(22,bottom-top-31)
        fw=int(min(fw,fh*1.5));fh=int(min(fh,fw/1.5))
        vx=round((left+middle-fw)/2);vy=round((top+20+bottom-fh)/2)
        if hidden:
            self.video.place_forget();self.draw_privacy_icon(c,vx+fw/2,vy+fh/2,fw,fh)
        else:
            self.video.place(in_=c,x=vx,y=vy,width=fw,height=fh);tk.Misc.lift(self.video)
        self.preview.preview_max_width=fw;self.preview.preview_max_height=fh
        pane=right-middle-4
        footer=35 if bottom-top>=110 else 23
        cy=(top+23+bottom-footer)/2;cx=(middle+4+right)/2
        rad=max(6,min(142,round((pane-49)/2),round((bottom-top-footer-41)/2)))
        self.draw_compass(c,cx,cy,rad,pane)
        if self._sphere_radius!=rad:
            from PIL import ImageTk
            self._sphere_photo=ImageTk.PhotoImage(sphere_disk(rad),master=c)
            self._sphere_radius=rad
        c.create_image(cx,cy,image=self._sphere_photo)
        local_y,local_p=angles if angles is not None else (0.,0.)
        paths,front=project_sphere(local_y,local_p)
        for major,line in paths:
            c.create_line(*(v for x,y in line for v in (cx+rad*x,cy-rad*y)),
                          fill=('#66acbd' if major else '#477185') if locked else '#2d4d60',
                          width=1)
        c.create_line(cx-5,cy,cx+5,cy,fill='#a9c0cd')
        c.create_line(cx,cy-5,cx,cy+5,fill='#a9c0cd')
        if locked:
            tx=cx+front[0]*rad;ty=cy-front[1]*rad
            c.create_oval(tx-10,ty-10,tx+10,ty+10,outline=CYAN,width=1,tags='sphere-marker')
            c.create_oval(tx-5,ty-5,tx+5,ty+5,fill='#b9f8f7',outline='#132936',tags='sphere-marker')
        else:
            c.create_text(cx,cy,text='FACE LOST' if live else 'STANDBY',
                          fill=GOLD if live else MUTED,font=('Segoe UI',8,'bold'))
        self.draw_meters(c,middle+9,right-6,bottom,angles)

    def draw_compass(self,c,cx,cy,r,pane):
        rim=r+7
        c.create_oval(cx-rim,cy-rim,cx+rim,cy+rim,outline='#426278',tags='sphere-compass')
        for i in range(60 if r>=31 else 24):
            n=60 if r>=31 else 24
            a=math.tau*i/n
            x,y=math.sin(a),-math.cos(a)
            major=i%(n//4)==0
            size=5 if major else 2
            c.create_line(cx+(rim-size)*x,cy+(rim-size)*y,cx+rim*x,cy+rim*y,
                          fill='#9cbdce' if major else '#3c6379',tags='sphere-compass')
        if r>=28 and pane>155:
            for x,y,name in ((0,-1,'UP'),(1,0,'R'),(0,1,'DOWN'),(-1,0,'L')):
                off=rim+9
                c.create_text(cx+x*off,cy+y*off,text=name,fill='#9bb8cb',
                              font=('Segoe UI',7,'bold'),tags='sphere-compass')

    def draw_meters(self,c,left,right,bottom,angles):
        vals=angles if angles is not None else (None,None)
        width=(right-left-8)/2
        for i,(name,limit,color,val) in enumerate(zip(('YAW','PITCH'),(170,105),(CYAN,'#bea9ee'),vals)):
            x=left+i*(width+8);edge=x+width;mid=(x+edge)/2
            c.create_text(x,bottom-20,text=name,anchor='w',fill=MUTED,font=('Segoe UI',7,'bold'))
            c.create_text(edge,bottom-20,text=f'{val:+.0f}?' if val is not None else '--',
                         anchor='e',fill=color,font=('Segoe UI',8,'bold'))
            c.create_rectangle(x,bottom-11,edge,bottom-6,fill='#233d50',outline='')
            if val is not None and abs(val)>.1:
                end=mid+max(-1,min(1,val/limit))*(width/2)
                c.create_rectangle(min(mid,end),bottom-11,max(mid,end),bottom-6,
                                   fill=color,outline='',tags=('meter-fill',name.lower()+'-fill'))
            c.create_line(mid,bottom-13,mid,bottom-4,fill='#a2bccc')

def unit(lat,lon):
    a,b=math.radians(lat),math.radians(lon)
    return math.cos(a)*math.sin(b),math.sin(a),math.cos(a)*math.cos(b)

_CURVES=[(lat==0,tuple(unit(lat,k) for k in range(0,361,6))) for lat in (-60,-30,0,30,60)]
_CURVES += [(lon==0,tuple(unit(lat,lon) for lat in range(-90,91,6))) for lon in range(0,360,30)]

def project_sphere(yaw,pitch):
    a=math.radians(max(-83,min(83,yaw)));b=math.radians(max(-83,min(83,pitch)))
    cy,sy,cp,sp=math.cos(a),math.sin(a),math.cos(b),math.sin(b)
    def rotate(point):
        x,y,z=point
        X=x*cy+z*sy;Z=z*cy-x*sy
        return X,y*cp+Z*sp,Z*cp-y*sp
    paths=[]
    for major,curve in _CURVES:
        line=[]
        for point in curve:
            x,y,z=rotate(point)
            if z>=0:line.append((x,y))
            else:
                if len(line)>1:paths.append((major,line))
                line=[]
        if len(line)>1:paths.append((major,line))
    x,y,z=rotate((0,0,1))
    return paths,(x,y)

@lru_cache(maxsize=12)
def sphere_disk(r):
    from PIL import Image,ImageDraw
    n=2*(r*2+3);c=n/2;rr=2*r
    im=Image.new('RGBA',(n,n));d=ImageDraw.Draw(im)
    d.ellipse((c-rr,c-rr,c+rr,c+rr),fill='#102635',outline='#7599a8',width=2)
    for i in range(36,0,-1):
        f=i/37;R=rr*f*.85
        x=c-rr*.14*(1-f);y=c-rr*.23*(1-f)
        k=1-f
        shade=tuple(round(a+(b-a)*k) for a,b in zip((19,44,59),(69,117,135)))
        d.ellipse((x-R,y-R,x+R,y+R),fill=shade)
    return im.resize((n//2,n//2),Image.Resampling.LANCZOS)

def install(page,host,caption):
    page._optical_display=OpticalDisplay(page,host,caption)
