"""Windows native dialog chrome, with live palette updates."""
import ctypes
from ctypes import wintypes
import theme_engine as theme
def install(top):
    def update():
        try:
            if not top.winfo_exists():return
            top.update_idletasks()
            u=ctypes.WinDLL('user32',use_last_error=True)
            u.GetAncestor.argtypes=[wintypes.HWND,wintypes.UINT]
            u.GetAncestor.restype=wintypes.HWND
            hwnd=u.GetAncestor(top.winfo_id(),2) or top.winfo_id()
            dwm=ctypes.windll.dwmapi
            def set_attr(attr,value):
                v=ctypes.c_uint32(value)
                return dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd),attr,ctypes.byref(v),ctypes.sizeof(v))
            def bgr(h):
                r,g,b=theme.rgb(h)
                return r|(g<<8)|(b<<16)
            bg,panel,accent,edge=theme.PALETTES[theme.selected()]
            set_attr(20,1)
            top._chrome_results=(set_attr(34,bgr(edge)),set_attr(35,bgr(bg)),set_attr(36,bgr('#edf3f6')))
        except Exception:pass
    top._theme_render=update
    top.after_idle(update)
