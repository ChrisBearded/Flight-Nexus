"""Owner-only Voice Command cosmetics. Reads UI observations, never audio or commands."""
import math
import time
from PIL import Image, ImageDraw, ImageFilter, ImageTk, ImageOps

def blend(a,b,t):
    t=max(0.,min(t,1.))
    return tuple(round(x+(y-x)*t) for x,y in zip(a,b))

def ink(a,b,t):
    return '#%02x%02x%02x'%blend(a,b,t)

def sprite(canvas, muted=False):
    # Supersampled contours from the approved grille silhouette.
    im=Image.new('RGBA',(300,300));d=ImageDraw.Draw(im)
    d.ellipse((76,224,225,244),fill=(0,8,17,65))
    d.arc((101,106,199,201),0,180,fill='#0c2639',width=13)
    d.arc((104,109,196,199),0,180,fill='#62b9cc',width=6)
    for x in (104,196):
        d.line((x,129,x,154),fill='#62b9cc',width=6)
        d.ellipse((x-3,126,x+3,132),fill='#c5fbff')
    d.line((149,201,149,225),fill='#68c5d7',width=6)
    d.rounded_rectangle((124,221,174,229),radius=4,fill='#4d9eb7')
    d.line((125,232,173,232),fill='#386e85',width=2)
    d.rounded_rectangle((120,67,184,184),radius=30,fill='#06151f',outline='#284c5b',width=2)
    for bounds,stops in (
        ((115,63,179,177),((16,43,58),(124,228,233),(56,118,140),(20,52,72),(98,194,215))),
        ((122,69,171,169),((38,88,106),(27,64,82),(18,46,63),(13,31,45),(8,20,31)))):
        x0,y0,x1,y1=bounds
        mask=Image.new('L',im.size);ImageDraw.Draw(mask).rounded_rectangle(bounds,radius=(x1-x0)//2,fill=255)
        grad=Image.new('RGBA',im.size);pen=ImageDraw.Draw(grad)
        for x in range(x0,x1+1):
            step=(x-x0)/(x1-x0)*4;j=min(3,int(step))
            pen.line((x,y0,x,y1),fill=blend(stops[j],stops[j+1],step-j),width=1)
        im.paste(grad,(0,0),mask)
    d=ImageDraw.Draw(im)
    d.rounded_rectangle((115,63,179,177),radius=32,outline='#9be8ee',width=1)
    d.rounded_rectangle((122,69,171,169),radius=24,outline='#4e8b9f',width=1)
    for y in range(78,148,6):
        for x in range(130+(3 if y%4 else 0),167,7):
            if y<90 and abs(x-147)>14:continue
            d.ellipse((x-1,y-1,x+1,y+1),fill='#73c0ce')
    d.line((128,149,165,149),fill='#397e96',width=1)
    halo=Image.new('RGBA',im.size)
    ImageDraw.Draw(halo).rounded_rectangle((139,154,156,160),radius=3,fill='#67eeff')
    im=Image.alpha_composite(im,halo.filter(ImageFilter.GaussianBlur(3)))
    ImageDraw.Draw(im).rounded_rectangle((140,155,155,158),radius=1,fill='#c9ffff')
    if muted:
        gray=ImageOps.colorize(ImageOps.grayscale(im),'#0a1219','#99aab5').convert('RGBA')
        gray.putalpha(im.getchannel('A'));im=gray
    return ImageTk.PhotoImage(im.resize((78,78),Image.Resampling.LANCZOS),master=canvas)

# Rasterize at 4x and downsample once per frame. The retained canvas
# items only swap cached images; no jagged Tk arcs or per-tick redraw.
_SCALE=4
_SIZE=78
def ring_frame(canvas, angle=None, ripple=None):
    size=_SIZE*_SCALE
    im=Image.new('RGBA',(size,size))
    def box(radius):
        return tuple(round(_SCALE*(39+z*radius)) for z in (-1,-1,1,1))
    def arc(radius,start,length,color,width):
        ImageDraw.Draw(im).arc(box(radius),start,start+length,fill=color,width=round(width*_SCALE))
    if ripple is not None:
        p=ripple/29.
        rad=21.8+15.8*(1-(1-p)**2.1)
        alpha=round(225*min(1.,p*8)*(1-p)**.85)
        arc(rad,0,360,(145,241,255,alpha),1.15)
        halo=im.filter(ImageFilter.GaussianBlur(1.1*_SCALE))
        im=Image.alpha_composite(halo,im)
    else:
        active=angle is not None
        arc(30,0,360,(42,85,106,110),.75)
        arc(28,0,360,(45,99,121,150),.8)
        for j in range(0,360,10):arc(34,j,1.35,(100,159,182,115),.8)
        if active:
            phase=angle/180.*2*math.pi
            pulse=(1-math.cos(phase))*.5
            glow=Image.new('RGBA',(size,size)); gd=ImageDraw.Draw(glow)
            deg=angle*2
            for j,start in enumerate((deg-60,deg+116)):
                span=(63,40)[j]
                gd.arc(box(28),start,start+span,fill=(35,180,240,round((108 if j==0 else 65)+22*pulse)),width=round(2.6*_SCALE))
            im=Image.alpha_composite(im,glow.filter(ImageFilter.GaussianBlur(1.45*_SCALE)))
            for j,start in enumerate((deg-60,deg+116)):
                span=(63,40)[j]
                arc(28,start,span,(116,230,250,231) if j==0 else (92,184,217,215),1.35)
                arc(28,start+span-10,10,(191,250,255,245) if j==0 else (116,221,244,222),1.35)
        else:
            arc(28,45,58,(96,120,134,180),1.1)
            arc(28,225,38,(96,120,134,130),1.1)
    return ImageTk.PhotoImage(im.resize((_SIZE,_SIZE),Image.Resampling.LANCZOS),master=canvas)

def mute_mark(canvas):
    im=Image.new('RGBA',(312,312));d=ImageDraw.Draw(im)
    d.line((114,216,200,99),fill=(10,21,31,231),width=15)
    d.line((114,216,200,99),fill=(157,174,185,255),width=7)
    return ImageTk.PhotoImage(im.resize((78,78),Image.Resampling.LANCZOS),master=canvas)

class HolographicMic:
    def __init__(self,app):
        self.app=app;self.c=app.orb;self.images=(sprite(self.c),sprite(self.c,True))
        self.c.delete('all')
        self.idle=ring_frame(self.c)
        self.sweeps={};self.pulses={}
        self.ring=self.c.create_image(39,39,image=self.idle)
        self.ripple=self.c.create_image(39,39,state='hidden')
        self.face=self.c.create_image(39,39,image=self.images[1])
        self.mark=mute_mark(self.c)
        self.slash=self.c.create_image(39,39,image=self.mark,state='hidden')
        self.mode=None;self.deadline=0.;self.pulse=0.;self.frame=None;self.pframe=None
        self.seq=0;self.seen=0
        if hasattr(app,'last_heard'):app.last_heard.trace_add('write',self.heard)
    def heard(self,*_):
        if str(getattr(self.app,'active_engine','')).startswith('hybrid') and self.app.last_heard.get().startswith('Recognized: '):
            self.seq+=1
    def draw(self,now=None):
        if not self.c.winfo_exists():return None
        now=time.monotonic() if now is None else now
        active=self.app.status.get()=='LISTENING'
        until=max(float(getattr(self.app,'_preview_wake_until',0.) or 0.),
                  float(getattr(getattr(self.app,'router',None),'wake_until',0.) or 0.))
        if active and (self.seq!=self.seen or (until>now and until!=self.deadline)):
            self.pulse=now if self.c.winfo_viewable() else 0.
        self.seen=self.seq;self.deadline=until
        if not self.c.winfo_viewable():self.pulse=0.;return 250
        muted=self.app.status.get() in ('MUTED','STOPPED')
        mode=(active,muted)
        if mode!=self.mode:
            self.c.itemconfigure(self.face,image=self.images[0 if active else 1])
            self.c.itemconfigure(self.slash,state='normal' if muted else 'hidden')
            self.mode=mode
            if not active:
                self.pulse=0.;self.frame=None;self.pframe=None
                self.c.itemconfigure(self.ripple,state='hidden')
                self.c.itemconfigure(self.ring,image=self.idle)
        if not active:return 200
        frame=int(now*30)%180
        if frame!=self.frame:
            if frame not in self.sweeps:self.sweeps[frame]=ring_frame(self.c,angle=frame)
            self.c.itemconfigure(self.ring,image=self.sweeps[frame]);self.frame=frame
        phase=now-self.pulse if self.pulse else 999.
        if 0.<=phase<1.:
            frame=min(29,int(phase*30.))
            if frame!=self.pframe:
                if frame not in self.pulses:self.pulses[frame]=ring_frame(self.c,ripple=frame)
                self.c.itemconfigure(self.ripple,state='normal',image=self.pulses[frame]);self.pframe=frame
        elif self.pframe is not None:
            self.c.itemconfigure(self.ripple,state='hidden');self.pframe=None
        return 24

def animate(app):
    if not app.orb.winfo_exists():return
    if not hasattr(app,'_holographic_mic'):app._holographic_mic=HolographicMic(app)
    delay=app._holographic_mic.draw()
    if delay is not None:app.after(delay,app._animate)

