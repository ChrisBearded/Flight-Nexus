"""Flight Nexus 0.11: responsive Epic Arrival and real activation indicators."""
import os,sys,tempfile,shutil
from pathlib import Path
import tkinter as tk
import flight_nexus_v10 as prior
import dashboard as base
import epic_native
import epic_native_v11
base.VERSION='0.11'
epic_native.create=epic_native_v11.create
class Nexus(prior.Nexus):
    def begin(self,m):
        previous=self.epic
        super().begin(m)
        if m['name']!='Epic Arrival' or self.epic is None or self.epic is previous: return
        self._warhorn_buttons={}
        for w in prior.descendants(self.hosts[m['name']]):
            if not isinstance(w,tk.Button): continue
            name=w.cget('text')
            if name=='ENABLE WARHORN HOTKEY':
                self._warhorn_buttons['hotkey']=w
                w.configure(command=self.enable_hotkey)
            elif name=='ENABLE SAVED BROADCAST':
                self._warhorn_buttons['broadcast']=w
                w.configure(command=self.enable_broadcast)
        self.refresh_warhorn()
    def warhorn_state(self):
        h=self.epic._warhorn_hotkey
        return {'hotkey':bool(h._enabled and h._thread and h._thread.is_alive()),
                'broadcast':bool(self.epic._broadcast.active)}
    def refresh_warhorn(self,schedule=True):
        if self.closing or self.epic is None: return
        for key,on in self.warhorn_state().items():
            b=self._warhorn_buttons.get(key)
            if b is None: continue
            label='HOTKEY' if key=='hotkey' else 'BROADCAST'
            color=base.GREEN if on else base.MUTED
            b.configure(text=label+(': ENABLED' if on else ': DISABLED | ENABLE'),fg=color,bg=base.HOVER)
            # Override the legacy generic hover handler so green remains meaningful.
            b.bind('<Enter>',lambda e,w=b:w.configure(bg=base.EDGE))
            b.bind('<Leave>',lambda e,w=b:w.configure(bg=base.HOVER))
            b.bind('<FocusIn>',lambda e,w=b:w.configure(bg=base.EDGE))
            b.bind('<FocusOut>',lambda e,w=b:w.configure(bg=base.HOVER))
        if schedule: self._warhorn_job=self.root.after(600,self.refresh_warhorn)
    def enable_hotkey(self):
        self.sound.play('click')
        note=self.notes['Epic Arrival']
        try:
            if not self.epic._warhorn_hotkey._enabled:
                note.set('Hotkey disabled in saved Warhorn settings. Enable it there first.')
            else:
                self.epic._warhorn_hotkey.start()
                note.set('Warhorn hotkey enabled' if self.warhorn_state()['hotkey'] else 'Hotkey unavailable')
        except Exception as e: note.set('Hotkey error: '+str(e))
        self.refresh_warhorn(False)
    def enable_broadcast(self):
        self.sound.play('click')
        note=self.notes['Epic Arrival']
        try:
            if self.warhorn_state()['broadcast']:
                note.set('Saved broadcast already enabled')
            elif not self.epic._broadcast_config['enabled']:
                note.set('Configure and enable broadcast in Proximity Warhorn settings first.')
            else:
                self.epic._broadcast.start(self.epic._broadcast_config)
                note.set('Configured broadcast enabled' if self.warhorn_state()['broadcast'] else 'Broadcast unavailable')
            self.epic.broadcast_status_var.set(self.epic._broadcast_status_text())
        except Exception as e: note.set('Broadcast error: '+str(e))
        self.refresh_warhorn(False)
    def close(self):
        job=getattr(self,'_warhorn_job',None)
        if job:
            self.root.after_cancel(job)
            self._warhorn_job=None
        return super().close()
def check():
    with tempfile.TemporaryDirectory() as temp:
        original=Path(os.environ['LOCALAPPDATA'])/'SerenityEpicArrival'/'data'
        for f in original.glob('*.json'): shutil.copy2(f,temp)
        os.environ['SERENITY_EPIC_ARRIVAL_DATA_DIR']=temp
        r=tk.Tk()
        app=Nexus(r,base.load_modules(),sound=False,auto=False)
        try:
            for m in app.modules:
                app.show(m['name'],quiet=True); app.begin(m); r.update_idletasks()
            assert app.voice and app.epic and app.head
            assert not app.epic._running and not app.head.running and app.voice.status.get()=='MUTED'
            app.show('Epic Arrival',quiet=True)
            e=app.epic
            r.geometry('864x950'); r.update()
            assert e._layout_mode=='stacked',e._layout_mode
            assert e._main_scroll_canvas.winfo_height()>20 and e._sidebar_scroll_canvas.winfo_height()>20
            assert e._travel_panel
            if not e._travel_panel._estimate_open: e._travel_panel.toggle_estimate()
            if not e._logs_visible: e._toggle_logs()
            r.update()
            c=e._main_scroll_canvas
            assert c.yview()[1]<1,c.yview()
            c.yview_moveto(1); r.update()
            assert c.yview()[1]>.99
            assert e._log.winfo_ismapped()
            assert e._sidebar_scroll_canvas.yview()[0]==0
            print('PASS: 864px stacked layout, expanded estimator/logs reachable, independent scrolling')
            r.geometry('1580x900'); r.update()
            assert e._layout_mode=='wide'
            print('PASS: wide layout restored')
            assert set(app._warhorn_buttons)=={'hotkey','broadcast'}
            assert not any(app.warhorn_state().values())
            assert all('DISABLED' in b.cget('text') for b in app._warhorn_buttons.values())
            real=app.warhorn_state
            app.warhorn_state=lambda:{'hotkey':True,'broadcast':True}
            app.refresh_warhorn(False)
            assert all(b.cget('fg')==base.GREEN and 'ENABLED' in b.cget('text') for b in app._warhorn_buttons.values())
            app.warhorn_state=real; app.refresh_warhorn(False)
            assert isinstance(e._ui_audio,prior.EpicSound)
            print('PASS: status color and text, shared volume preserved; no live hotkey or broadcast started')
        finally: app.close()
if __name__=='__main__':
    if '--layout-check' in sys.argv: check()
    else:
        r=tk.Tk(); app=Nexus(r,base.load_modules()); r.mainloop()
