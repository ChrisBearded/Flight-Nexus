"""Flight Nexus v0.6: no external window reparenting."""
import os,sys,tempfile,shutil
from pathlib import Path
import tkinter as tk
import flight_nexus_v05 as prior
import dashboard as base
import epic_native
import docking

base.VERSION='0.6'
ROOT=Path(__file__).resolve().parent
class Nexus(prior.Nexus):
    def __init__(self,root,modules,sound=True,auto=True):
        self.epic=None; self.head_image=None
        super().__init__(root,modules,sound,auto)
        root.geometry('1580x940')
    def begin(self,m):
        name=m['name']
        if name=='Voice Command': return super().begin(m)
        host=self.hosts[name]; note=self.notes[name]
        if name=='Epic Arrival':
            if self.epic is not None: return
            try:
                if base.process_ids(docking.active_exe(m)):
                    note.set('Close standalone Epic Arrival first to avoid competing engines.'); return
                controls=tk.Frame(host,bg=base.BG); controls.pack(fill='x')
                self.epic=epic_native.create(host)
                def arm():
                    try:
                        ok=self.epic._warhorn_hotkey.start()
                        note.set('Warhorn hotkey enabled' if ok else 'Hotkey unavailable')
                    except Exception as e: note.set(str(e))
                def route():
                    try:
                        if not self.epic._broadcast_config['enabled']:
                            note.set('Configure broadcast in Epic Arrival settings first.'); return
                        self.epic._broadcast.start(self.epic._broadcast_config)
                        note.set('Configured warhorn broadcast enabled.')
                    except Exception as e: note.set(str(e))
                self.button(controls,'ENABLE WARHORN HOTKEY',arm).pack(side='left',padx=6,pady=3)
                self.button(controls,'ENABLE SAVED BROADCAST',route).pack(side='left',padx=6,pady=3)
                note.set('Native controls | Monitoring idle; warhorn routes require explicit activation')
            except Exception as e:
                note.set('Native Epic Arrival could not load: '+str(e))
                import traceback
                with (ROOT/'native_epic_errors.log').open('a',encoding='utf-8') as f: traceback.print_exc(file=f)
                if self.epic:
                    self.epic.close_app(); self.epic=None
                for child in host.winfo_children(): child.destroy()
        else:
            if host.winfo_children(): return
            self.label(host,'HEAD TRACKER',20,base.CYAN,True).pack(anchor='w',padx=20,pady=(20,8))
            self.label(host,'Native Qt engine | SC.ini profile',12,base.TEXT).pack(anchor='w',padx=20)
            self.label(host,'Full controls remain in the original tracker until the native control bridge is ready.',11,base.MUTED,wraplength=850,justify='left').pack(anchor='w',padx=20,pady=8)
            preview=ROOT/'assets'/'head_helmet_preview.png'
            if preview.is_file():
                try:
                    from PIL import Image,ImageTk
                    im=Image.open(preview); im.thumbnail((700,390))
                    self.head_image=ImageTk.PhotoImage(im)
                    tk.Label(host,image=self.head_image,bg=base.PANEL).pack(pady=10)
                    self.label(host,'Saved interface preview - not live tracking',9,base.MUTED).pack()
                except Exception: pass
            def launch():
                self.sound.play('click')
                try: note.set(base.open_module(m))
                except Exception as e: note.set(str(e))
            self.button(host,'OPEN ORIGINAL HEAD TRACKER',launch).pack(anchor='w',padx=20,pady=12)
            note.set('Safe fallback | external docking disabled')
    def close(self):
        if self.epic is not None:
            self.epic.close_app(); self.epic=None
        return super().close()
def main():
    test='--integration-check' in sys.argv
    temp=None
    if test:
        temp=tempfile.TemporaryDirectory()
        original=Path(os.environ['LOCALAPPDATA'])/'SerenityEpicArrival'/'data'
        for f in original.glob('*.json'): shutil.copy2(f,temp.name)
        os.environ['SERENITY_EPIC_ARRIVAL_DATA_DIR']=temp.name
    root=tk.Tk()
    if test: root.withdraw()
    modules=base.load_modules()
    app=Nexus(root,modules,sound=not test,auto=not test)
    if test:
        try:
            for m in modules:
                app.show(m['name'],quiet=True); app.begin(m); root.update_idletasks()
            assert app.voice is not None,app.notes['Voice Command'].get()
            assert app.epic is not None,app.notes['Epic Arrival'].get()
            assert not app.epic._running and app.voice.status.get()=='MUTED'
            assert not app.docks
            ep=app.epic; vo=app.voice
            for name in ('Epic Arrival','Head Tracker','Voice Command','Overview','Epic Arrival'):
                app.show(name,quiet=True); root.update()
            assert app.epic is ep and app.voice is vo
            print('Native Epic and Voice pages built, inactive; Head Tracker fallback built; navigation passed; no docking.')
        finally:
            app.close()
            if temp: temp.cleanup()
    else: root.mainloop()
if __name__=='__main__': main()
