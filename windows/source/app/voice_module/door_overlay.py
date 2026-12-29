"""Click-through command receipts, not game-state telemetry."""
import ctypes
from ctypes import wintypes as W
import re, time, tkinter as tk
from tkinter import ttk
DEFAULT = dict(enabled=True, position="Top right", size=100, opacity=94, seconds=3)
POSITIONS=("Top right","Top center","Top left","Bottom right","Bottom center","Bottom left")
STATES={
    "open":("ALL DOORS OPEN","#ffbc65"),
    "close":("ALL DOORS CLOSED","#4de2e9"),
    "lock":("DOORS LOCKED","#54e6a1"),
    "unlock":("DOORS UNLOCKED","#ffbc65"),
}
def intent(phrase):
    # The speech parser accepts these explicit door variants. Use the same
    # semantic action for the receipt, without treating it as actual game state.
    m=re.fullmatch(r"(open|close|closed|lock|unlock) (?:(?:the )?(?:all )?|all the )(?:ship )?doors",str(phrase).strip().lower())
    if not m:return None
    return "close" if m[1]=="closed" else m[1]

def options(raw):
    out=DEFAULT.copy()
    if not isinstance(raw,dict):return out
    out["enabled"]=raw.get("enabled") is not False
    if raw.get("position") in POSITIONS:out["position"]=raw["position"]
    for key,lo,hi in (("size",75,150),("opacity",45,100),("seconds",1,8)):
        try:out[key]=min(hi,max(lo,int(raw.get(key,out[key]))))
        except (TypeError,ValueError,OverflowError):pass
    return out

def show(parent, action, raw, preview=False):
    cfg=options(raw)
    if action not in STATES or (not cfg["enabled"] and not preview):return
    old=getattr(parent,"_door_overlay_window",None)
    if old is not None:
        try:old.destroy()
        except tk.TclError:pass
    w=tk.Toplevel(parent)
    parent._door_overlay_window=w
    w.withdraw()
    w.overrideredirect(True)
    w.configure(bg="#06111e")
    w.attributes("-topmost",True)
    w.attributes("-alpha",cfg["opacity"]/100)
    scale=cfg["size"]/100
    width,height=int(380*scale),int(94*scale)
    title,c=STATES[action]
    # Screen of the foreground game window (including non-primary monitors).
    u=ctypes.WinDLL("user32",use_last_error=True)
    u.GetForegroundWindow.restype=W.HWND
    u.MonitorFromWindow.argtypes=[W.HWND,W.DWORD]
    u.MonitorFromWindow.restype=W.HMONITOR
    class MI(ctypes.Structure):
        _fields_=[("cbSize",W.DWORD),("rcMonitor",W.RECT),("rcWork",W.RECT),("dwFlags",W.DWORD)]
    u.GetMonitorInfoW.argtypes=[W.HMONITOR,ctypes.POINTER(MI)]
    mi=MI();mi.cbSize=ctypes.sizeof(mi)
    if u.GetMonitorInfoW(u.MonitorFromWindow(u.GetForegroundWindow(),2),ctypes.byref(mi)):
        rect=mi.rcMonitor
        l,t,r,b=rect.left,rect.top,rect.right,rect.bottom
    else:l,t,r,b=0,0,w.winfo_screenwidth(),w.winfo_screenheight()
    pos=cfg["position"]
    x=l+24 if pos.endswith("left") else (r-width-24 if pos.endswith("right") else (l+r-width)//2)
    y=t+28 if pos.startswith("Top") else b-height-35
    w.geometry(f"{width}x{height}+0+0")
    cv=tk.Canvas(w,width=width,height=height,bg="#06111e",highlightthickness=0)
    cv.pack(fill="both",expand=True)
    cv.create_rectangle(1,1,width-2,height-2,outline=c,width=1)
    cv.create_rectangle(1,1,5,height-2,fill=c,outline="")
    def xy(a,b):return a*scale,b*scale
    def line(*coords):cv.create_line(*(v*scale for v in coords),fill=c,width=max(1,int(2*scale)),capstyle="round",joinstyle="round")
    if action in ("lock","unlock"):
        cv.create_rectangle(*xy(24,46),*xy(54,69),outline=c,width=max(1,int(2*scale)))
        line(30,46,30,34,34,27,45,27,49,34)
        if action=="lock":line(49,34,49,46)
        line(39,54,39,61)
    else:
        cv.create_rectangle(*xy(25,27),*xy(54,69),outline=c,width=max(1,int(2*scale)))
        if action=="open":line(26,28,43,36,43,77,26,69,26,28)
        else:line(39,27,39,69)
    cv.create_text(*xy(72,17),anchor="nw",text="FLIGHT NEXUS // SHIP SYSTEMS",fill="#91b6c9",font=("Segoe UI",max(8,int(9*scale)),"bold"))
    cv.create_text(*xy(72,34),anchor="nw",text=title,fill=c,font=("Segoe UI",max(12,int(18*scale)),"bold"))
    cv.create_text(*xy(72,65),anchor="nw",text="PREVIEW / NO INPUT" if preview else "COMMAND SENT / STATE NOT VERIFIED",fill="#91b6c9",font=("Segoe UI",max(8,int(9*scale))))
    w.update_idletasks()
    u.GetAncestor.argtypes=[W.HWND,W.UINT];u.GetAncestor.restype=W.HWND
    u.GetWindowLongW.argtypes=[W.HWND,ctypes.c_int];u.GetWindowLongW.restype=ctypes.c_long
    u.SetWindowLongW.argtypes=[W.HWND,ctypes.c_int,ctypes.c_long];u.SetWindowLongW.restype=ctypes.c_long
    u.SetWindowPos.argtypes=[W.HWND,W.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,W.UINT]
    u.SetWindowPos.restype=W.BOOL
    hwnd=u.GetAncestor(w.winfo_id(),2)
    if not hwnd:
        w.destroy();return
    style=u.GetWindowLongW(hwnd,-20)
    u.SetWindowLongW(hwnd,-20,style|0x20|0x80|0x80000|0x08000000)
    w.deiconify()
    u.SetWindowPos(hwnd,W.HWND(-1),x,y,width,height,0x10|0x40)
    deadline=time.monotonic()+cfg["seconds"]+0.35
    def fade():
        if not w.winfo_exists():return
        left=deadline-time.monotonic()
        if left<=0:w.destroy();return
        if left<0.35:w.attributes("-alpha",max(0.01,cfg["opacity"]/100*left/0.35))
        w.after(40,fade)
    w.after(40,fade)

def add_settings(app,frame):
    cfg=options(app.config_data.get("door_overlay"))
    app.door_overlay_vars={
        "enabled":tk.BooleanVar(value=cfg["enabled"]),
        "position":tk.StringVar(value=cfg["position"]),
        **{k:tk.IntVar(value=cfg[k]) for k in ("size","opacity","seconds")}
    }
    v=app.door_overlay_vars
    bg=frame.cget("bg")
    tk.Label(frame,text="SHIP DOOR COMMAND OVERLAY",fg="#76dceb",bg=bg,font=("Segoe UI",13,"bold")).pack(anchor="w",pady=(18,6))
    tk.Checkbutton(frame,text="Show overlay after successful door key submission",variable=v["enabled"],bg=bg,fg="#e2edf6",selectcolor="#153449",activebackground=bg,activeforeground="#76dceb").pack(anchor="w")
    tk.Label(frame,text="Command receipt only; Star Citizen door state is not verified.",fg="#97bbd0",bg=bg,wraplength=350,justify="left").pack(anchor="w")
    ttk.Combobox(frame,textvariable=v["position"],values=POSITIONS,state="readonly",width=21).pack(anchor="w",pady=4)
    for key,title,lo,hi in (("size","Size (%)",75,150),("opacity","Opacity (%)",45,100),("seconds","Duration (seconds)",1,8)):
        tk.Scale(frame,label=title,from_=lo,to=hi,orient="horizontal",variable=v[key],bg=bg,fg="#e2edf6",troughcolor="#153449",highlightthickness=0,length=210).pack(anchor="w")
    row=tk.Frame(frame,bg=bg);row.pack(anchor="w",fill="x",pady=5)
    for action in STATES:
        tk.Button(row,text=action.upper(),command=lambda a=action:show(app,a,{k:x.get() for k,x in v.items()},True),bg="#153449",fg="#76dceb",relief="flat").pack(side="left",padx=2)
