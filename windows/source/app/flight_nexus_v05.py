"""Flight Nexus native Voice Command integration candidate."""
import sys
import tkinter as tk
from pathlib import Path
import flight_nexus_v04 as prior
import dashboard as base
import voice_native

base.VERSION='0.5'
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'voice_deps'))
class Nexus(prior.Nexus):
    def __init__(self,root,modules,sound=True,auto=True):
        self.voice=None
        super().__init__(root,modules,sound,auto)
        root.geometry('1580x880')
    def begin(self,m):
        if m['name']!='Voice Command':
            return super().begin(m)
        if self.voice is not None: return
        name=m['name']
        try:
            if base.process_ids(Path(m['path'])):
                self.notes[name].set('Close standalone Voice Command before opening this page.')
                return
            self.voice=voice_native.create(self.hosts[name],self.sound.play)
            self.notes[name].set('Native controls | microphone starts only when requested')
        except Exception as e:
            self.notes[name].set('Voice interface could not load: '+str(e))
            import traceback
            with (ROOT/'native_voice_errors.log').open('a',encoding='utf-8') as f: traceback.print_exc(file=f)
            for child in self.hosts[name].winfo_children(): child.destroy()
    def close(self):
        if self.voice is not None:
            self.voice._stop_all_repeats(silent=True)
            self.voice.listener.stop()
        return super().close()

def main():
    modules=base.load_modules()
    checking='--voice-check' in sys.argv
    root=tk.Tk()
    if checking: root.withdraw()
    app=Nexus(root,modules,sound=not checking,auto=not checking)
    if checking:
        try:
            app.show('Voice Command',quiet=True)
            app.begin(next(m for m in modules if m['name']=='Voice Command'))
            assert app.voice is not None,app.notes['Voice Command'].get()
            root.update_idletasks()
            v=app.voice
            assert v.status.get()=='MUTED',v.status.get()
            assert v.listener.thread is None or not v.listener.thread.is_alive()
            for key in ('recognition_select','mic_select','tree','logbox'):
                assert hasattr(v,key),key
            app.show('Overview',quiet=True); app.show('Voice Command',quiet=True)
            assert app.voice is v
            root.update()
            print('Native voice page constructed, controls present, microphone muted; tab reuse passed.')
        finally: app.close()
    else: root.mainloop()
if __name__=='__main__': main()
