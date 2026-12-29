"""Flight Nexus installation window; visual shell only, no network or credentials storage."""
import tkinter as tk
import time, math, random
from PIL import Image, ImageDraw, ImageFilter, ImageTk
from mfd_companion_ui import qr_image_png
import io
W,H=900,626
BG='#06111e'; PANEL='#0e2335'; CYAN='#39e5eb'; EDGE='#1c5267'; INK='#e2f3fb'; MUTED='#97bbd0'
def fixed(h):
    return '#'+''.join(h[i:i+2]*2 for i in (1,3,5))
def chamfer(x,y,w,h,c=12):
    return [(x+c,y),(x+w-c,y),(x+w,y+c),(x+w,y+h-c),(x+w-c,y+h),(x+c,y+h),(x,y+h-c),(x,y+c)]
def artwork():
    # The original visual concept is recreated as layered brushed-metal geometry.
    im=Image.new('RGB',(W,H),BG);d=ImageDraw.Draw(im)
    def plate(x,y,w,h,c,top,bottom,edge=None):
        mask=Image.new('L',(W,H));ImageDraw.Draw(mask).polygon(chamfer(x,y,w,h,c),fill=255)
        layer=Image.new('RGB',(W,H)); ld=ImageDraw.Draw(layer)
        t=tuple(int(top[i:i+2],16) for i in (1,3,5));b=tuple(int(bottom[i:i+2],16) for i in (1,3,5))
        for yy in range(y,y+h+1):
            f=(yy-y)/max(h,1); col=tuple(round(t[i]*(1-f)+b[i]*f) for i in range(3))
            ld.line((x,yy,x+w,yy),fill=col)
        im.paste(layer,mask=mask)
        if edge: d.line(chamfer(x,y,w,h,c)+[chamfer(x,y,w,h,c)[0]],fill=edge,width=1)
    plate(3,3,W-7,H-7,31,'#8597a1','#28343d','#c1cbd0')
    plate(9,9,W-19,H-19,27,'#354550','#14222d','#15202a')
    plate(17,17,W-35,H-35,24,'#697b84','#26333e','#95a7af')
    plate(25,25,W-51,H-51,19,'#111b25','#070e18','#071019')
    plate(36,36,W-73,H-73,14,'#203542','#07131f','#41606d')
    plate(42,42,W-85,H-85,11,'#071827','#06111e','#1c5267')
    # Brushing and machining on the perimeter only.
    rng=random.Random(61)
    for _ in range(1800):
        x=rng.randrange(12,W-12);y=rng.randrange(12,H-12)
        if 43<x<W-43 and 43<y<H-43:continue
        if (x<32 or x>W-32) and (y<32 or y>H-32):continue
        v=rng.randrange(47,102);d.line((x,y,min(W-13,x+rng.randrange(1,8)),y),fill=(v,v+8,v+14))
    # Structural brackets, inset vents and fasteners.
    for x in (62,W-145):
        for y in (12,H-26):
            d.polygon([(x,y),(x+78,y),(x+69,y+12),(x+9,y+12)],fill='#12202a',outline='#85949d')
            for i in range(6):d.line((x+12+i*9,y+3,x+8+i*9,y+9),fill='#526875',width=2)
    for x in (23,W-24):
        for y in (77,H-77):
            d.ellipse((x-5,y-5,x+5,y+5),fill='#0b1420',outline='#a2b2bc')
            d.line((x-2,y+2,x+2,y-2),fill='#667d88',width=2)
    glow=Image.new('RGB',(W,H));g=ImageDraw.Draw(glow)
    strips=[(W//2-70,17,W//2+70,17),(W//2-70,H-18,W//2+70,H-18),(27,194,27,309),(W-28,194,W-28,309),(47,40,65,22),(W-48,40,W-66,22),(47,H-40,65,H-22),(W-48,H-40,W-66,H-22)]
    for l in strips:g.line(l,fill='#39e5eb',width=7)
    from PIL import ImageChops
    im=ImageChops.screen(im,glow.filter(ImageFilter.GaussianBlur(8)));d=ImageDraw.Draw(im)
    for l in strips:d.line(l,fill='#39e5eb',width=4);d.line(l,fill='#c4ffff',width=1)
    # Header, left scanner bay, right instructions, lower action rail.
    plate(70,52,760,58,18,'#183b4c','#081722','#39e5eb')
    plate(54,128,316,391,13,'#102a3a','#071827','#3c7182')
    plate(382,128,464,391,13,'#102a3a','#071827','#3c7182')
    plate(54,531,792,52,10,'#0b2131','#06111e','#1c5267')
    # Four luminous scanner corners outside the white quiet zone.
    for x,y,sx,sy in ((77,147,1,1),(347,147,-1,1),(77,417,1,-1),(347,417,-1,-1)):
        d.line([(x,y+sy*24),(x,y+sy*10),(x+sx*10,y),(x+sx*24,y)],fill='#39e5eb',width=4)
    return im
def button_art(w,h,active=False):
    im=Image.new('RGB',(w,h),BG);d=ImageDraw.Draw(im)
    d.polygon(chamfer(1,1,w-3,h-3,9),fill='#153449' if active else '#0b2333',outline=CYAN)
    d.line(chamfer(4,4,w-9,h-9,7)+[chamfer(4,4,w-9,h-9,7)[0]],fill='#1c5267',width=2)
    d.line((12,3,w-13,3),fill='#b6ffff',width=1)
    return im
def _native_titlebar(win):
    """Match this window's default palette without changing Windows settings."""
    import sys
    if sys.platform != 'win32':
        return
    try:
        import ctypes
        from ctypes import wintypes
        get_root=ctypes.windll.user32.GetAncestor
        get_root.argtypes=(wintypes.HWND,wintypes.UINT)
        get_root.restype=wintypes.HWND
        hwnd=get_root(win.winfo_id(),2)
        if not hwnd:
            return
        setter=ctypes.windll.dwmapi.DwmSetWindowAttribute
        setter.argtypes=(wintypes.HWND,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD)
        setter.restype=ctypes.c_long
        dark=ctypes.c_int(1)
        if setter(hwnd,20,ctypes.byref(dark),ctypes.sizeof(dark)) != 0:
            setter(hwnd,19,ctypes.byref(dark),ctypes.sizeof(dark))
        for attr,color in ((35,BG),(36,INK),(34,EDGE)):
            r,g,b=bytes.fromhex(color[1:])
            value=ctypes.c_uint32(r | (g << 8) | (b << 16))
            setter(hwnd,attr,ctypes.byref(value),ctypes.sizeof(value))
    except (OSError,AttributeError,tk.TclError):
        pass

def show_install(root,value,expires,refresh=None):
    win=tk.Toplevel(root);win.title('Install Flight Deck MFD');win.transient(root);win.resizable(False,False)
    win.configure(bg=fixed(BG));win.withdraw()
    # Keep scale modest on small monitors; never stretch the QR bitmap.
    scale=min(1.0,(root.winfo_screenwidth()-50)/W,(root.winfo_screenheight()-90)/H)
    scale=max(.65,scale)
    sw,sh=round(W*scale),round(H*scale)
    canvas=tk.Canvas(win,width=sw,height=sh,bg=fixed(BG),highlightthickness=0,bd=0);canvas.pack()
    pics=[];buttons=[]
    def pt(x,y):return round(x*scale),round(y*scale)
    def pic(im):
        p=ImageTk.PhotoImage(im,master=win);pics.append(p);return p
    bg=artwork()
    if scale!=1:bg=bg.resize((sw,sh),Image.Resampling.LANCZOS)
    canvas.create_image(0,0,anchor='nw',image=pic(bg))
    def text(x,y,s,size=12,col=INK,bold=False,anchor='center',width=None):
        opts=dict(text=s,fill=fixed(col),font=('Segoe UI',max(8,round(size*scale)),'bold' if bold else 'normal'),anchor=anchor)
        if width:opts['width']=round(width*scale)
        return canvas.create_text(*pt(x,y),**opts)
    def line(x,y,x2,y2,col=EDGE):
        canvas.create_line(*pt(x,y),*pt(x2,y2),fill=fixed(col),width=1)
    text(450,81,'INSTALL FLIGHT DECK MFD',24,INK,True)
    text(450,117,'FLIGHT NEXUS  /  PRIVATE DEVICE ACCESS',9,MUTED,True)
    # Preserve the unmodified live QR. Resize by an integer number of pixels per module.
    qr=Image.open(io.BytesIO(qr_image_png(value))).convert('RGB')
    modules=qr.width//6; limit=round(246*scale); factor=max(1,limit//modules)
    qr=qr.resize((modules*factor,modules*factor),Image.Resampling.NEAREST)
    white=Image.new('RGB',(limit,limit),'white');white.paste(qr,((limit-qr.width)//2,(limit-qr.height)//2))
    qr_item=canvas.create_image(*pt(212,282),image=pic(white))
    status=text(212,447,'INVITATION READY',15,CYAN,True)
    timer=text(212,480,'',14,INK,True)
    text(408,151,'ANDROID COMPANION',19,CYAN,True,'nw')
    text(408,190,'SCAN TO INSTALL',12,MUTED,True,'nw')
    line(408,216,819,216)
    for i,(s,y) in enumerate([('Scan the QR with your Android device.',230),('Allow Android to install the signed APK.',276),('Pair Flight Deck from Flight Nexus Settings.',322)],1):
        x1,y1=pt(409,y);x2,y2=pt(438,y+29)
        canvas.create_rectangle(x1,y1,x2,y2,outline=fixed(CYAN),width=1,fill=fixed(PANEL))
        text(423,y+14,str(i),13,CYAN,True)
        text(449,y+14,s,11,INK,False,'w',355)
    line(408,365,819,365)
    text(408,382,'PRIVATE INVITATION',14,CYAN,True,'nw')
    text(408,410,'Single-use link. Expires after five minutes.\nDo not share the QR or link.',11,MUTED,False,'nw',410)
    text(408,477,'Signed Android APK  /  Flight Nexus',10,MUTED,False,'nw')
    def button(x,y,w,label,action):
        h=39; im=pic(button_art(round(w*scale),round(h*scale)))
        hover=pic(button_art(round(w*scale),round(h*scale),True))
        b=tk.Button(canvas,image=im,compound='center',text=label,command=action,fg=fixed(INK),activeforeground=fixed(CYAN),bg=fixed(BG),activebackground=fixed(BG),font=('Segoe UI',max(9,round(12*scale)),'bold'),relief='flat',bd=0,highlightthickness=1,highlightbackground=fixed(BG),highlightcolor=fixed(CYAN),cursor='hand2',takefocus=True)
        b.bind('<Enter>',lambda e:b.configure(image=hover) if str(b.cget('state'))!='disabled' else None)
        b.bind('<Leave>',lambda e:b.configure(image=im))
        canvas.create_window(*pt(x,y),window=b,anchor='nw',width=round(w*scale),height=round(h*scale));buttons.append(b);return b
    def copy():
        if time.time()>=expires:return
        win.clipboard_clear();win.clipboard_append(value)
        canvas.itemconfigure(status,text='PRIVATE LINK COPIED')
    def renew():
        if refresh:win.destroy();refresh()
    renew_btn=button(65,537,248,'REFRESH QR',renew)
    copy_btn=button(326,537,248,'COPY LINK',copy)
    close_btn=button(587,537,248,'CLOSE',win.destroy)
    if refresh is None:renew_btn.configure(state='disabled')
    def tick():
        if not win.winfo_exists():return
        remaining=max(0,math.ceil(expires-time.time()))
        if remaining==0:
            canvas.itemconfigure(qr_item,state='hidden')
            text(212,282,'Invitation expired.\nGenerate a new QR.',14,MUTED,True,width=230)
            canvas.itemconfigure(status,text='INVITATION EXPIRED')
            canvas.itemconfigure(timer,text='00:00')
            copy_btn.configure(state='disabled');return
        canvas.itemconfigure(timer,text=f'EXPIRES IN  {remaining//60:02d}:{remaining%60:02d}')
        win.after(500,tick)
    win._art_pictures=pics
    win._art_canvas=canvas
    win._art_buttons=buttons
    win.bind('<Escape>',lambda e:win.destroy())
    win.protocol('WM_DELETE_WINDOW',win.destroy)
    win.update_idletasks()
    x=max(0,root.winfo_rootx()+(root.winfo_width()-sw)//2)
    y=max(0,root.winfo_rooty()+(root.winfo_height()-sh)//2)
    x=min(x,max(0,root.winfo_screenwidth()-sw-20));y=min(y,max(0,root.winfo_screenheight()-sh-65))
    win.geometry(f'{sw}x{sh}+{x}+{y}')
    win.deiconify();win.update_idletasks();_native_titlebar(win);win.lift();close_btn.focus_set();tick()
    return win
