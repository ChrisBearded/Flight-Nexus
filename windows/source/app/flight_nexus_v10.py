"""Flight Nexus 0.10: shared interface sound level, isolated from game/audio engines."""
import sys, os, json, tempfile, shutil, struct, math, importlib.util
from pathlib import Path
import tkinter as tk
import flight_nexus_v09 as prior
import dashboard as base
base.VERSION='0.10'
ROOT=Path(__file__).resolve().parent
SETTINGS=Path(os.environ["FLIGHT_NEXUS_DATA_DIR"])/"nexus_ui_settings.json"
spec=importlib.util.spec_from_file_location('nexus_local_feedback',ROOT/'epic_module'/'src'/'interface_feedback.py')
feedback=importlib.util.module_from_spec(spec)
spec.loader.exec_module(feedback)
class MasterSound:
    def __init__(self,enabled=True,path=None,player=None):
        self.enabled=enabled
        self.path=path or SETTINGS
        self.volume=.35
        self.player=player if player is not None else feedback.InterfaceSounds(SETTINGS.parent/'epic'/'interface_sfx', fallback_folder=ROOT/'assets'/'nexus_interface_sfx')
        try:
            v=float(json.loads(self.path.read_text(encoding='utf-8'))['interface_volume'])
            if math.isfinite(v): self.volume=max(0.,min(1.,v))
        except (OSError,ValueError,KeyError,TypeError): pass
    def set_volume(self,value):
        v=float(value)
        if not math.isfinite(v): return
        self.volume=max(0.,min(1.,v))
        if self.enabled:
            tmp=self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps({'interface_volume':self.volume}),encoding='utf-8')
            tmp.replace(self.path)
    def play(self,name='click'):
        if self.enabled and self.volume: self.player.play(self.volume,name)
class EpicSound:
    def __init__(self,master): self.master=master
    def play(self,volume,confirm=False): self.master.play(feedback.action_name(confirm))
base.Sound=MasterSound
def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)
class Nexus(prior.Nexus):
    def begin(self,m):
        was=self.epic
        super().begin(m)
        if m['name']=='Epic Arrival' and self.epic is not None and was is not self.epic:
            self.epic._ui_audio=EpicSound(self.sound)
            self.epic._interface_sound_dialog=lambda:self.show('Settings')
            for w in descendants(self.epic):
                if isinstance(w,tk.Button) and w.cget('text')=='INTERFACE SOUNDS':
                    w.configure(command=lambda:self.show('Settings'))
    def button(self,parent,text,action,nav=False):
        # Head start/stop already play their own effects; other controls share click.
        if text in ('CENTER','TRACKING VIEW','SETTINGS','SAVE CHANGES','ENABLE WARHORN HOTKEY','ENABLE SAVED BROADCAST','RETRY'):
            original=action
            def action():
                self.sound.play('click')
                return original()
        return super().button(parent,text,action,nav)
    def show(self,page,quiet=False):
        super().show(page,quiet)
        if page!='Settings' or self.closing: return
        for w in self.body.winfo_children(): w.destroy()
        self.label(self.body,'SETTINGS',25,base.CYAN,True).pack(anchor='w')
        self.label(self.body,'GLOBAL / INTERFACE AUDIO',10,base.MUTED).pack(anchor='w',pady=(2,20))
        card=tk.Frame(self.body,bg=base.PANEL,highlightbackground=base.EDGE,highlightthickness=1)
        card.pack(fill='x',pady=6)
        inner=tk.Frame(card,bg=base.PANEL,padx=20,pady=18); inner.pack(fill='x')
        self.label(inner,'Master interface volume',17,base.TEXT,True).pack(anchor='w')
        self.label(inner,'Dashboard, Epic Arrival, Voice Command and Head Tracker',11,base.MUTED).pack(anchor='w',pady=(3,12))
        self.level=tk.IntVar(value=round(self.sound.volume*100))
        self.volume_status=tk.StringVar(value=f'{self.level.get()}%')
        tk.Label(inner,textvariable=self.volume_status,bg=base.PANEL,fg=base.CYAN,font=('Segoe UI',18,'bold')).pack(anchor='w')
        def changed(value):
            self.volume_status.set(f'{round(float(value))}%')
            try: self.sound.set_volume(float(value)/100)
            except OSError: self.volume_status.set('Volume changed; could not save')
        self.volume_slider=tk.Scale(inner,from_=0,to=100,orient='horizontal',variable=self.level,command=changed,showvalue=False,bg=base.PANEL,fg=base.TEXT,troughcolor=base.HOVER,activebackground=base.CYAN,highlightthickness=0)
        self.volume_slider.pack(fill='x',pady=8)
        self.label(inner,'0% mutes interface effects. Changes apply immediately and are saved automatically.',10,base.MUTED).pack(anchor='w')
        self.label(inner,'Quantum music, warhorn, game audio and microphone levels are unaffected.',10,base.MUTED).pack(anchor='w',pady=(3,12))
        row=tk.Frame(inner,bg=base.PANEL); row.pack(anchor='w')
        for name in ('click','start','stop'):
            self.button(row,'PREVIEW '+name.upper(),lambda n=name:self.sound.play(n)).pack(side='left',padx=(0,8))
def check():
    global SETTINGS
    with tempfile.TemporaryDirectory() as folder:
        SETTINGS=Path(folder)/'settings.json'
        class Fake:
            def __init__(self): self.calls=[]
            def play(self,*args): self.calls.append(args)
        f=Fake(); m=MasterSound(path=SETTINGS,player=f)
        m.set_volume(.2); m.play('click'); EpicSound(m).play(.9,'start')
        assert f.calls==[(.2,'click'),(.2,'start')]
        m.set_volume(0); m.play('stop'); assert len(f.calls)==2
        assert MasterSound(path=SETTINGS).volume==0
        m.set_volume(.35)
        original=Path(os.environ['LOCALAPPDATA'])/'SerenityEpicArrival'/'data'
        for file in original.glob('*.json'): shutil.copy2(file,folder)
        os.environ['SERENITY_EPIC_ARRIVAL_DATA_DIR']=folder
        r=tk.Tk(); r.withdraw(); app=Nexus(r,base.load_modules(),sound=False,auto=False)
        try:
            for module in app.modules:
                app.show(module['name'],quiet=True); app.begin(module); r.update_idletasks()
            assert app.voice is not None,app.notes['Voice Command'].get()
            assert app.epic is not None,app.notes['Epic Arrival'].get()
            assert isinstance(app.epic._ui_audio,EpicSound)
            assert app.epic._ui_audio.master is app.sound
            import serenity_modern_ui as ui
            assert ui.play_ui_sound==app.sound.play
            assert app.head.app.sound is app.sound
            assert not app.epic._running and app.voice.status.get()=='MUTED' and not app.head.running
            app.head.draw(); assert len(app.head.canvas.find_all())==26
            app.show('Settings',quiet=True); app.volume_slider.set(62); r.update()
            app.sound.set_volume(.62); app.show('Overview',quiet=True); app.show('Settings',quiet=True)
            assert app.level.get()==62
            print('PASS: shared audio routing, mute, persistence, all three inactive native pages, helmet, slider and navigation')
        finally: app.close()
    try:
        import sounddevice as sd
        idx=feedback.local_output(sd)
        print('Physical sound endpoint:',sd.query_devices(idx)['name'] if idx is not None else 'unavailable; fail silent')
    except Exception as e: print('Audio endpoint check:',e)
if __name__=='__main__':
    if '--volume-check' in sys.argv: check()
    else:
        root=tk.Tk(); app=Nexus(root,base.load_modules()); root.mainloop()
