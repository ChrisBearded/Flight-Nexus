"""Opt-in native window docking. Does not start tracking or listening."""
import ctypes as c
from ctypes import wintypes as w
import json
from pathlib import Path
import subprocess
import time
import tkinter as tk

u=c.WinDLL('user32',use_last_error=True)
def bind(name,restype,*args):
    f=getattr(u,name); f.restype=restype; f.argtypes=args; return f
H=w.HWND; I=c.c_int; L=c.c_long; B=w.BOOL
get_style=bind('GetWindowLongW',L,H,I)
set_style=bind('SetWindowLongW',L,H,I,L)
set_parent=bind('SetParent',H,H,H)
get_parent=bind('GetParent',H,H)
is_window=bind('IsWindow',B,H)
get_rect=bind('GetWindowRect',B,H,c.POINTER(w.RECT))
move=bind('MoveWindow',B,H,I,I,I,I,B)
show=bind('ShowWindow',B,H,I)
visible=bind('IsWindowVisible',B,H)
get_title_len=bind('GetWindowTextLengthW',I,H)
get_title=bind('GetWindowTextW',I,H,w.LPWSTR,I)
get_pid=bind('GetWindowThreadProcessId',w.DWORD,H,c.POINTER(w.DWORD))
position=bind('SetWindowPos',B,H,H,I,I,I,I,w.UINT)
callback=c.WINFUNCTYPE(B,H,w.LPARAM)
enum=bind('EnumWindows',B,callback,w.LPARAM)
GWL_STYLE=-16; WS_CHILD=0x40000000; WS_POPUP=0x80000000
WS_CAPTION=0x00c00000; WS_THICKFRAME=0x00040000
def checked(fn,*args):
    c.set_last_error(0)
    result=fn(*args)
    if not result and c.get_last_error(): raise c.WinError(c.get_last_error())
    return result

def windows():
    found=[]
    @callback
    def visit(hwnd,unused):
        if visible(hwnd) and get_title_len(hwnd):
            pid=w.DWORD(); get_pid(hwnd,c.byref(pid))
            title=c.create_unicode_buffer(get_title_len(hwnd)+1)
            get_title(hwnd,title,len(title))
            found.append((hwnd,pid.value,title.value))
        return True
    enum(visit,0)
    return found

def active_exe(module):
    # Native integrated modules do not launch the standalone executables.
    # Retain their basenames for the duplicate-process guard.
    if module['name']=='Head Tracker':
        return Path(__file__).resolve().parent.parent/'engines'/'head'/'opentrack.exe'
    return Path(module['path'])


class Dock:
    def __init__(self,host,hwnd):
        self.host=host; self.hwnd=hwnd
        self.parent=get_parent(hwnd); self.style=get_style(hwnd,GWL_STYLE)
        if self.parent or self.style & WS_CHILD: raise RuntimeError('Window already has a parent')
        rect=w.RECT()
        if not get_rect(hwnd,c.byref(rect)): raise RuntimeError('Cannot read window geometry')
        self.rect=(rect.left,rect.top,rect.right-rect.left,rect.bottom-rect.top)
        self.binding=None
        try:
            host.update_idletasks()
            checked(set_style,hwnd,GWL_STYLE,(self.style & ~(WS_POPUP|WS_CAPTION|WS_THICKFRAME))|WS_CHILD)
            checked(set_parent,hwnd,host.winfo_id())
            if get_parent(hwnd)!=host.winfo_id(): raise RuntimeError('Docking was refused')
            self.binding=host.bind('<Configure>',lambda e:self.resize(),add='+')
            self.resize()
            show(hwnd,5)
        except Exception:
            self.detach()
            raise
    def resize(self):
        if is_window(self.hwnd):
            move(self.hwnd,0,0,max(1,self.host.winfo_width()),max(1,self.host.winfo_height()),True)
    def detach(self):
        if self.binding:
            self.host.unbind('<Configure>',self.binding); self.binding=None
        if is_window(self.hwnd):
            checked(set_parent,self.hwnd,self.parent)
            checked(set_style,self.hwnd,GWL_STYLE,self.style)
            x,y,width,height=self.rect
            checked(position,self.hwnd,None,x,y,width,height,0x0010|0x0004|0x0020)
            show(self.hwnd,5)

def smoke(root):
    # A harmless synthetic window in an independent process; never opens a real module.
    import sys
    child=subprocess.Popen([sys.executable,'-c',"import tkinter as t; r=t.Tk(); r.title('Flight Nexus docking smoke'); r.geometry('320x200'); t.Label(r,text='Synthetic module').pack(); r.mainloop()"])
    try:
        deadline=time.monotonic()+8; hwnd=None
        while time.monotonic()<deadline:
            root.update()
            for handle,pid,title in windows():
                if pid==child.pid and title=='Flight Nexus docking smoke': hwnd=handle; break
            if hwnd: break
            time.sleep(.1)
        if not hwnd: raise RuntimeError('Synthetic window not found')
        host=tk.Frame(root,width=500,height=300); host.pack(fill='both',expand=True)
        root.update()
        d=Dock(host,hwnd)
        assert get_parent(hwnd)==host.winfo_id()
        d.detach()
        assert not get_parent(hwnd)
        assert is_window(hwnd)
        print('Independent synthetic window docked and restored successfully')
    finally:
        child.terminate(); child.wait(timeout=5)
