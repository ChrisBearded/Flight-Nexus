"""Read-only Voice Command portrait and waveform. Never starts capture or audio."""
import math,time,os
from functools import lru_cache
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from PIL import Image,ImageDraw,ImageTk,ImageChops
from live_palette import paint
import theme_engine

CHOICES={'auto':'Follow AI voice','violet':'Violet','gunblue':'Gun-blue','mic':'Mic only'}
MALE={'am_michael','am_onyx','bm_george','robot_male'}
ROOT=Path(__file__).resolve().parent/'assets'
VIOLET='#c9a9ff'
BLUE='#9bd3f8'
INK='#e4eff9'
MUTED='#95b2c9'
PANEL='#0b1c29'

def avatar_for(choice,voice_key):
    if choice in ('violet','gunblue','mic'):return choice
    voice_key=str(voice_key or '')
    if voice_key.startswith('robot_') and voice_key not in ('robot_male','robot_female'):
        voice_key=voice_key[6:]
    return 'gunblue' if voice_key in MALE else 'violet'

def actual_speech(ship):
    if ship is None:return None
    from ship_voice_ui import speech_busy
    sound=getattr(ship,'sound',None)
    if sound is None or not speech_busy(ship):return None
    try:
        if sound.get_volume()<=0:return None
    except (AttributeError,TypeError,ValueError):return None
    return sound

def voice_color(picture):
    return BLUE if picture=='gunblue' else VIOLET

@lru_cache(maxsize=10)
def portrait_asset(name,side):
    path=ROOT/('voice-portrait-'+name+'.webp')
    with Image.open(path) as src:
        im=src.convert('RGB')
    # Portraits are prepared assets; crop their baked-in decoration so the live ring is the only moving ring.
    w,h=im.size
    return im.crop((int(w*.13),int(h*.025),int(w*.87),int(h*.94))).resize((side,side),Image.Resampling.LANCZOS)

def rgb(color):
    return tuple(int(color[i:i+2],16) for i in (1,3,5))

def mix(a,b,k):
    return tuple(round(x+(y-x)*k) for x,y in zip(a,b))

def _draw_tile(size,mode,avatar,accent,bg,level,phase):
    ss=2;R=size*ss;cx=cy=R/2
    im=Image.new('RGB',(R,R),bg)
    d=ImageDraw.Draw(im)
    stroke=rgb(accent);back=rgb(bg)
    def box(r):
        return tuple(round(v) for v in (cx-r,cy-r,cx+r,cy+r))
    def circle(rad,color,width):
        d.ellipse(box(rad*R),outline=color,width=max(1,round(width*ss)))
    def arc(rad,az,bz,color,width):
        d.arc(box(rad*R),az,bz,fill=color,width=max(1,round(width*ss)))
    for rad,op in ((.465,.23),(.388,.42),(.351,.27),(.305,.18)):
        circle(rad,mix(back,stroke,op),1)
    on=mode in ('input','reply')
    if mode=='reply' and avatar in ('gunblue','violet'):
        try:
            side=round(R*.63)
            art=portrait_asset(avatar,side)
            mask=Image.new('L',art.size)
            ImageDraw.Draw(mask).ellipse((2,2,side-3,side-3), fill=255)
            loc=(round(cx-side/2),round(cy-side/2))
            previous=im.crop((loc[0],loc[1],loc[0]+side,loc[1]+side))
            im.paste(ImageChops.screen(previous,art),loc,mask)
        except (OSError,ValueError):avatar='mic'
    if avatar!='standby' and (mode!='reply' or avatar=='mic'):
        d.rounded_rectangle(tuple(round(v) for v in (cx-R*.073,cy-R*.17,cx+R*.073,cy+R*.061)),
                            radius=round(R*.069),fill=mix(back,stroke,.16),outline=mix(back,stroke,.86),width=ss)
        for iy in range(6):
            yy=cy+R*(-.114+iy*.024)
            d.line((cx-R*.036,yy,cx+R*.036,yy),fill=mix(back,stroke,.49),width=ss)
        d.arc(box(R*.122),0,180,fill=mix(back,stroke,.84),width=ss*2)
        d.line((cx,cy+R*.12,cx,cy+R*.176),fill=mix(back,stroke,.84),width=ss*2)
        d.line((cx-R*.06,cy+R*.176,cx+R*.06,cy+R*.176),fill=mix(back,stroke,.84),width=ss*2)
        if mode=='muted':
            d.line((cx-R*.095,cy+R*.125,cx+R*.095,cy-R*.14),fill=mix(back,stroke,.94),width=ss*2)
    for i in range(54):
        a=math.tau*i/54
        length=(.010+level/12*(.011+.052*abs(math.sin(3*a-phase*.22)*math.cos(5*a+phase*.14)))) if on else .009
        r=.4*R
        c,s=math.cos(a),math.sin(a)
        d.line((cx+r*c,cy+r*s,cx+(r+length*R)*c,cy+(r+length*R)*s),
               fill=mix(back,stroke,.24+level/12*.65 if on else .32),width=max(2,round(1.7*ss)))
    if mode=='reply':
        p=(phase%18)/18.
        circle(.406+.077*p,mix(back,stroke,(1-p)*.73),1.55)
    elif mode=='input':
        a=(phase*4)%360
        arc(.386,a,a+54,mix(back,stroke,.86),2)
        arc(.386,a+160,a+205,mix(back,stroke,.55),1.6)
    return im.resize((size,size),Image.Resampling.LANCZOS)


@lru_cache(maxsize=6)
def _listening_base(size,accent,bg):
    return _draw_tile(size,'listening','mic',accent,bg,0,0)


@lru_cache(maxsize=24)
def tile(size,mode,avatar,accent,bg,level,phase):
    if mode!='listening':
        return _draw_tile(size,mode,avatar,accent,bg,level,phase)
    # Cache the instrument artwork. Animate only the two antialiased highlights.
    ss=2
    size2=size*ss
    mask=Image.new('RGBA',(size2,size2))
    d=ImageDraw.Draw(mask)
    c=size2/2
    a=phase*1.6
    for rad,left,right,op,w in ((.387,a-66,a-10,.78,1.85),(.351,120-a,171-a,.64,1.55)):
        r=rad*size2
        box=(round(c-r),round(c-r),round(c+r),round(c+r))
        d.arc(box,left,right,fill=mix(rgb(bg),rgb(accent),op)+(255,),width=round(w*ss))
    layer=mask.resize((size,size),Image.Resampling.LANCZOS)
    out=_listening_base(size,accent,bg).copy()
    out.paste(layer,mask=layer.getchannel('A'))
    return out

def visible_canvas_box(canvas, footer=None):
    # A Tk canvas may keep its requested height even when an ancestor clips it.
    ox, oy = canvas.winfo_rootx(), canvas.winfo_rooty()
    left, top, right, bottom = ox, oy, ox + canvas.winfo_width(), oy + canvas.winfo_height()
    parent = canvas.master
    while parent is not None:
        x, y = parent.winfo_rootx(), parent.winfo_rooty()
        left, top = max(left, x), max(top, y)
        right, bottom = min(right, x + parent.winfo_width()), min(bottom, y + parent.winfo_height())
        if parent.winfo_toplevel() is parent:
            break
        parent = parent.master
    if footer is not None and footer.winfo_ismapped():
        bottom = min(bottom, footer.winfo_rooty())
    return left - ox, top - oy, right - ox, bottom - oy


class VoiceHalo:
    def __init__(self,app,parent,embedded=False):
        self.app=app
        self.embedded=embedded
        self.diameter=224
        self.frame=tk.Frame(parent,bg=PANEL)
        if not embedded:self.frame.grid(row=2,column=0,columnspan=3,sticky='ew',padx=10,pady=(0,7))
        self.heading=tk.Label(self.frame,text='SHIP AI',bg=PANEL,fg=MUTED,font=('Consolas',9,'bold'))
        self.heading.pack(pady=(1,1))
        art_parent=self.frame
        if not embedded:
            self.art_row=tk.Frame(self.frame,bg=PANEL)
            self.art_row.pack(fill='x')
            art_parent=self.art_row
            self.mic_canvas=tk.Canvas(art_parent,bg=PANEL,bd=0,takefocus=False,highlightthickness=0,height=112,width=112)
            self.mic_item=self.mic_canvas.create_image(56,56)
            self.mic_canvas.pack(side='top',anchor='center')
            self.mic_key=None
        self.canvas=tk.Canvas(art_parent,bg=PANEL,bd=0,takefocus=False,highlightthickness=0,height=224,width=240)
        self.canvas.pack(fill='x',expand=True,side='top')
        self.item=self.canvas.create_image(0,0)
        self.line=tk.Label(self.frame,text='Waiting for a command',bg=PANEL,fg=INK,
                           font=('Segoe UI',11,'bold'),justify='center',wraplength=420)
        if embedded:
            # Give the footer priority over artwork when the card is height-constrained.
            self.line.pack(before=self.canvas,side='bottom',fill='x',padx=5,pady=(2,6))
        else:
            self.line.pack(fill='x',padx=5,pady=(2,6))
        self.last=None
        self._sweep_job=None
        self.words=''
        self.level=0.
        self.pcm=None
        self.sound=None
        self.image=None
        self.mode=None
        self.profile=None
        self._seen_wake=0.
        self._heard_stamp=0.
        self.bound=app.last_heard.trace_add('write',self.heard)
        self.frame.bind('<Destroy>',self.close,add='+')
        self._rules=('Recognized: ','Heard: ')
        if not embedded:self.heard()

    def close(self,e):
        if e.widget is self.frame:
            try:self.app.last_heard.trace_remove('write',self.bound)
            except tk.TclError:pass

    def heard(self,*_):
        heard=str(self.app.last_heard.get())
        for prefix in self._rules:
            if heard.startswith(prefix):
                words=heard[len(prefix):].strip()
                wake=str(self.app.config_data.get('wake_word','')).strip()
                if words.casefold()!=wake.casefold() and words:
                    self.words=words[:125]
                    self._heard_stamp=time.monotonic()
                break

    def audio_level(self,sound,ship,now):
        if sound is not self.sound:
            self.sound=sound
            self.pcm=None
            self.began=float(getattr(ship,'_halo_started',now))
            try:
                import pygame
                rate,fmt,num=pygame.mixer.get_init()
                if fmt==-16 and sound.get_length()<=12:
                    self.pcm=(memoryview(sound.get_raw()).cast('h'),rate,num)
            except (AttributeError,TypeError,ValueError,ImportError):pass
        if self.pcm is None:return .48+.15*math.sin((now-self.began)*15)
        raw,rate,num=self.pcm
        start=max(0,round((now-self.began)*rate*num))
        end=min(len(raw),start+round(.048*rate*num))
        stride=max(1,(end-start)//90)
        if start>=end:return .12
        peak=max(abs(raw[i]) for i in range(start,end,stride))
        return min(1.,.17+peak/17000)

    def draw(self,now=None):
        if not self.frame.winfo_viewable():
            self.sound=None;self.pcm=None
            return 220
        now=time.monotonic() if now is None else now
        app=self.app
        width=self.canvas.winfo_width()
        height=app.winfo_toplevel().winfo_height()
        if self.embedded:
            # Budget for the actual Tk font metrics and any wrapped command text.
            available=self.frame.winfo_height()-self.heading.winfo_reqheight()-self.line.winfo_reqheight()-12
            size=max(1,min(self.diameter,max(1,width-18),available))
        else:
            # Preserve room for the native tabs/scrollable settings instead of letting
            # the hero consume the portrait viewport. The top status uses its own row.
            size=min(344,max(145,height-532),max(118,width-20))
            banner=getattr(app,'_owner_halo_banner',None)
            span=app.winfo_toplevel().winfo_width()
            top_art=28 if (height<960 or span<930) else 52
            if banner is not None and int(banner.cget('height'))!=top_art:banner.configure(height=top_art)
            status=getattr(app,'_owner_wake_heading',None)
            fs=12 if span<1000 else 14
            if status is not None and getattr(self,'wake_font_size',None)!=fs:
                self.wake_font_size=fs
                status.configure(font=('Segoe UI',fs,'bold'))

        if abs(int(self.canvas.cget('height'))-size)>3:self.canvas.configure(height=size)
        window_w=self.canvas.winfo_width()
        if window_w<=2:return 120
        if self.embedded:
            self.canvas.coords(self.item,window_w/2,size/2)
        else:
            l,t,r,b=visible_canvas_box(self.canvas,getattr(app,'_compact_nav',None))
            size=min(size,r-l-8,b-t-8)
            visible=size>=16 and self.canvas.winfo_ismapped()
            if visible!=getattr(self,'_ring_visible',None):
                self._ring_visible=visible
                self.canvas.itemconfigure(self.item,state='normal' if visible else 'hidden')
            if not visible:return 120
            self.canvas.coords(self.item,(l+r)/2,(t+b)/2)
        ship=getattr(app,'_ship_voice',None)
        sound=actual_speech(ship)
        selected=app.status.get()
        palette=theme_engine.PALETTES.get(__import__('live_palette').active,theme_engine.PALETTES[theme_engine.DEFAULT])
        if sound is not None:
            key=getattr(ship,'_halo_voice_key',ship.state.get('voice'))
            picture=avatar_for(ship.state.get('portrait','auto'),key)
            from ship_voice_ui import VOICES
            title='SHIP AI REPLY  /  '+str(VOICES.get(key,'VOICE')).upper()
            mode='reply'
            level=self.audio_level(sound,ship,now)
            accent=voice_color(picture if picture!='mic' else avatar_for('auto',key))
            self.profile=picture
        else:
            self.sound=None;self.pcm=None
            self.profile=None
            listening=selected=='LISTENING'
            self.level=self.level*.49+(max(0.,min(1.,float(app.mic_level.get())/100.))*.51 if listening else 0.)
            level=self.level
            mode='input' if listening and level>.029 else 'listening' if listening else 'muted'
            title='MIC INPUT' if mode=='input' else 'LISTENING' if listening else ('MIC MUTED' if selected=='MUTED' else selected)
            if listening and mode!='input' and self.words and now-self._heard_stamp<2.:title='COMMAND HEARD'
            accent=palette[2] if listening else '#7891a8'
            picture='mic'
        art=None
        motion_key=None
        demo=now<getattr(ship,'_preview_emma_until',0)
        if (sound is None or picture in ('violet','gunblue')) and (selected!='MUTED' or sound is not None or demo):
            try:
                from emma_visual_controller import current_visual
                from emma_desktop_portrait import render_portrait
                state=current_visual(os.environ.get('FLIGHT_NEXUS_DATA_DIR'),now,with_style=True)
                if state is not None and (sound is None or picture==state[3]):
                    turn,phase,age,style=state
                    motion=render_portrait(str(ROOT),phase,age,round(size*(.75 if self.embedded else .87)),style)
                    if motion:
                        pair,art=motion
                        motion_key=(turn,phase,pair,style)
                        picture='motion'
                        mode='reply'
                        accent=voice_color(style)
                        if sound is None and demo:title='SHIP AI PREVIEW'
                        elif sound is None:title={'wake':'SHIP AI LISTENING','reply':'SHIP AI REPLY','exit':'SHIP AI'}.get(phase,'SHIP AI')
            except (OSError,ValueError,ImportError,AttributeError):art=None
        if not self.embedded:
            if picture=='mic' and art is None and mode in ('muted','listening','input'):
                picture='standby'
                mode='standby'
            mic_mode='input' if selected=='LISTENING' and app.mic_level.get()>3 else 'listening' if selected=='LISTENING' else 'muted'
            mk=(112,mic_mode,'mic',palette[2],paint(PANEL),round(max(0.,min(1.,app.mic_level.get()/100))*12),int(now*20)%150 if mic_mode!='muted' else 0)
            if mk!=self.mic_key:
                self.mic_key=mk
                self.mic_image=ImageTk.PhotoImage(tile(*mk),master=self.mic_canvas)
                self.mic_canvas.itemconfigure(self.mic_item,image=self.mic_image)
        self.mode=mode
        status=title.upper()
        if getattr(self,'heading_style',None)!=(status,accent):
            self.heading_style=(status,accent)
            self.heading.configure(text=status,fg=accent)
        recent=bool(self.words) and now-self._heard_stamp<2.6
        words=('Last heard: '+self.words) if recent and self.embedded else ' '
        if self.line.cget('text')!=words:self.line.configure(text=words)
        if abs(int(self.line.cget('wraplength'))-max(120,width-18))>16:
            self.line.configure(wraplength=max(120,width-18))
        key=(size,mode,picture,accent,paint(PANEL),round(level*12) if mode in ('input','reply') else 0,
             int(now*30)%225 if mode=='listening' else (int(now*30)%225)*.4 if mode in ('input','reply') else 0)
        paint_key=(key,motion_key)
        if paint_key!=self.last:
            self.last=paint_key
            base=tile(*key)
            if art is not None:
                from emma_desktop_portrait import compose
                base=compose(base,art)
            self.image=ImageTk.PhotoImage(base,master=self.canvas)
            self.canvas.itemconfigure(self.item,image=self.image)
        active=mode in ('listening','reply','input') or (not self.embedded and selected=='LISTENING')
        if self.embedded and active and self._sweep_job is None:
            self._sweep_job=self.frame.after(16 if art is not None else 30,self._sweep)
        return 16 if art is not None else (30 if active else 180)

    def _sweep(self):
        self._sweep_job=None
        if self.frame.winfo_viewable():
            self.draw()

def animate(app):
    v=getattr(app,'_owner_voice_halo',None)
    if v is None or not v.frame.winfo_exists():return
    delay=v.draw()
    app.after(delay,app._animate)

