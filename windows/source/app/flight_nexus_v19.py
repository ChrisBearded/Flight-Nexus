"""Flight Nexus 0.19: native monitor-aware setup guide positioning."""
import sys,ctypes as C
from ctypes import wintypes as W
import tkinter as tk
import flight_nexus_v18 as prior
import dashboard as base
base.VERSION='0.19'
U=C.windll.user32
class MonitorInfo(C.Structure):
    _fields_=[('cbSize',W.DWORD),('rcMonitor',W.RECT),('rcWork',W.RECT),('dwFlags',W.DWORD)]
U.GetAncestor.argtypes=[W.HWND,W.UINT];U.GetAncestor.restype=W.HWND
U.GetWindowRect.argtypes=[W.HWND,C.POINTER(W.RECT)];U.GetWindowRect.restype=W.BOOL
U.MonitorFromWindow.argtypes=[W.HWND,W.DWORD];U.MonitorFromWindow.restype=W.HANDLE
U.GetMonitorInfoW.argtypes=[W.HANDLE,C.POINTER(MonitorInfo)];U.GetMonitorInfoW.restype=W.BOOL
U.SetWindowPos.argtypes=[W.HWND,W.HWND,C.c_int,C.c_int,C.c_int,C.c_int,W.UINT];U.SetWindowPos.restype=W.BOOL
def centered(parent,child,work):
    l,t,r,b=parent;w,h=child;wl,wt,wr,wb=work
    x=(l+r-w)//2;y=(t+b-h)//2
    return max(wl,min(x,wr-w)),max(wt,min(y,wb-h))
def hwnd(w):
    return U.GetAncestor(w.winfo_id(),2) or w.winfo_id()
def rect(h):
    r=W.RECT()
    if not U.GetWindowRect(h,C.byref(r)):raise OSError('Window bounds unavailable')
    return r.left,r.top,r.right,r.bottom
class Nexus(prior.Nexus):
    def open_guide(self):
        super().open_guide()
        self.root.after_idle(self.center_guide)
    def center_guide(self):
        g=self.guide
        if not g or not g.winfo_exists() or g.state()=='withdrawn':return
        self.root.update_idletasks()
        try:
            a=hwnd(self.root);b=hwnd(g);p=rect(a);q=rect(b)
            m=MonitorInfo();m.cbSize=C.sizeof(m)
            if not U.GetMonitorInfoW(U.MonitorFromWindow(a,2),C.byref(m)):return
            z=m.rcWork
            x,y=centered(p,(q[2]-q[0],q[3]-q[1]),(z.left,z.top,z.right,z.bottom))
            U.SetWindowPos(b,None,x,y,0,0,0x15)
        except (OSError,tk.TclError):pass
def check():
    assert centered((82,39,1175,1006),(506,459),(0,0,2560,1040))==(375,293)
    assert centered((-1080,-836,0,131),(506,459),(-1080,-836,0,1084))==(-793,-582)
    assert centered((-1080,-836,-700,-400),(506,459),(-1080,-836,0,1084))==(-1080,-836)
    prior.check()
    print('PASS: signed portrait coordinates, main monitor centering, work-area clamp')
if __name__=='__main__':
    if '--center-check' in sys.argv:check()
    else:
        r=tk.Tk();app=Nexus(r,base.load_modules());r.mainloop()
