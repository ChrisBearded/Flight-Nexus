import os,sys,traceback
from pathlib import Path
os.environ.setdefault("FLIGHT_NEXUS_EMMA_DECK","1")
root=Path(__file__).resolve().parent.parent
from starter_seed import seed_factory_defaults
sys.path.insert(0,str(root/"companion-deps"))
from public_bootstrap import public_root, MARKER, MARKER_TEXT, publish_health_from_environment
from apply_fixture import safe_dir, read_small
public_home=safe_dir(public_root(os.environ["LOCALAPPDATA"]))
if read_small(public_home / MARKER,100) != MARKER_TEXT:
    raise RuntimeError("Run the approved public installer before opening Flight Nexus.")
data=public_home / "profile"
if os.environ.get("FLIGHT_NEXUS_DATA_DIR") and Path(os.environ["FLIGHT_NEXUS_DATA_DIR"]).absolute() != data.absolute():
    raise RuntimeError("Public profile does not match its installer layout.")
if data.exists():
    safe_dir(data)
data.mkdir(parents=True,exist_ok=True)
os.environ['FLIGHT_NEXUS_DATA_DIR']=str(data)
seed_factory_defaults(root/'app'/'factory_defaults',data)
os.environ['SERENITY_EPIC_ARRIVAL_DATA_DIR']=str(data/'epic')
os.environ['FLIGHT_NEXUS_VOICE_SETTINGS']=str(data/'voice'/'settings.json')
import json
provider=Path(json.loads((root/'provider-dependencies.json').read_text())['tesseract'])
os.environ['FLIGHT_NEXUS_TESSERACT']=str(provider/'tesseract.exe')
os.environ['TESSDATA_PREFIX']=str(provider/'tessdata')
os.environ.pop('SD_ENABLE_ASIO',None)
import tkinter as tk
from live_palette import install
install()
from mfd_display_state import publish
from theme_engine import selected
publish(selected())
from flightdeck_setup_v60 import Setup
from updates_hotfixes_preview import SetupNexus
from public_update_provider import install_public_update_notice
# Local companion dependencies only; inherited by owned bridge subprocess.
extra=str(root/'companion-deps')
sys.path.insert(0,extra)
os.environ['PYTHONPATH']=extra+os.pathsep+os.environ.get('PYTHONPATH','')
import dashboard as base
base.VERSION='0.28.1'
try:
    import ctypes
    hr=ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('FlightNexus.Public')
    if hr: raise OSError('Could not assign Flight Nexus application identity')
    r=tk.Tk()
    icon=root/'app'/'assets'/'flight_nexus_logo.ico'
    r.iconbitmap(str(icon),default=str(icon))
    setup=Setup(data,root/'android-secure-test/secure_bridge_manual_v60.py',8769,exe=root/'runtime/python.exe')
    app=SetupNexus(r,base.load_modules(),setup,release_provider=None,sound=True,auto=False)
    install_public_update_notice(app,base,running_build_version=base.VERSION)
    r.iconbitmap(str(icon),default=str(icon))
    r.update_idletasks()
    from ctypes import wintypes as W
    u=ctypes.WinDLL('user32',use_last_error=True)
    u.GetAncestor.argtypes=[W.HWND,W.UINT]
    u.GetAncestor.restype=W.HWND
    u.LoadImageW.argtypes=[W.HINSTANCE,W.LPCWSTR,W.UINT,ctypes.c_int,ctypes.c_int,W.UINT]
    u.LoadImageW.restype=W.HANDLE
    u.SendMessageW.argtypes=[W.HWND,W.UINT,W.WPARAM,W.LPARAM]
    u.SendMessageW.restype=ctypes.c_ssize_t
    hwnd=u.GetAncestor(r.winfo_id(),2) or r.winfo_id()
    handles=[]
    for kind,size in ((0,16),(1,48)):
        h=u.LoadImageW(None,str(icon),1,size,size,0x10)
        if not h: raise ctypes.WinError(ctypes.get_last_error())
        handles.append(h)
        u.SendMessageW(hwnd,0x80,kind,h)
        assert u.SendMessageW(hwnd,0x7f,kind,0)==h,'Native icon verification failed'
    r._nexus_icon_handles=handles
    (data/'native-icon-status.txt').write_text('Verified Windows small and large window icons; HWND='+str(hwnd),encoding='utf-8')
    try:
        dark=ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd,20,ctypes.byref(dark),ctypes.sizeof(dark))
    except Exception:
        pass
    app.show('Overview',quiet=True)
    r.title('Flight Nexus | 0.28.1')
    from auto_cockpit_theme import install as install_auto
    install_auto(app)
    r.update_idletasks()
    publish_health_from_environment("v"+base.VERSION)
    r.mainloop()
    app=None
    r=None
    import gc
    gc.collect()
except Exception:
    (data/'startup-error.log').write_text(traceback.format_exc(),encoding='utf-8')
    raise





