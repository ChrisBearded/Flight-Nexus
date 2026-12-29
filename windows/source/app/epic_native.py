"""Native Epic Arrival v1.4.17 frame. Standalone source and binaries stay intact."""
import sys, types
from pathlib import Path
ROOT=Path(__file__).resolve().parent
SOURCE=ROOT/'epic_module'/'src'

def create(parent, passive_test=False):
    sys.path.insert(0,str(SOURCE))
    path=SOURCE/'serenity_desktop.py'
    s=path.read_text(encoding='utf-8-sig')
    old='class App(tk.Tk):\n    def __init__(self) -> None:\n        super().__init__()'
    new='''class App(tk.Frame):
    def title(self,*args): pass
    def geometry(self,*args): pass
    def minsize(self,*args): pass
    def protocol(self,*args): pass
    def iconbitmap(self,*args): pass
    def __init__(self,parent):
        super().__init__(parent)'''
    assert old in s
    s=s.replace(old,new,1).replace('.transient(self)', '.transient(self.winfo_toplevel())')
    # Do not enable broadcast or global hotkey automatically during construction.
    # Existing configured values remain unchanged on disk.
    s=s.replace("if self._broadcast_config['enabled']:\n            try:\n                self._broadcast.start(self._broadcast_config)", "if False:\n            try:\n                self._broadcast.start(self._broadcast_config)",1)
    s=s.replace("if not self._warhorn_hotkey.start() and sys.platform == 'win32':","if False:",1)
    mod=types.ModuleType('nexus_epic_impl')
    mod.__file__=str(path); sys.modules[mod.__name__]=mod
    exec(compile(s,str(path),'exec'),mod.__dict__)
    frame=mod.App(parent)
    frame.pack(fill='both',expand=True)
    return frame
