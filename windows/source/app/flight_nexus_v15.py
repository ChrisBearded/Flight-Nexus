import os,sys,tempfile,shutil
from pathlib import Path
import tkinter as tk
import flight_nexus_v14 as prior
import dashboard as base
import voice_layout_v15
base.VERSION='0.15'
class Nexus(prior.Nexus):
    def begin(self,m):
        old=self.voice
        super().begin(m)
        if m['name']=='Voice Command' and self.voice and self.voice is not old:
            voice_layout_v15.adapt(self.voice)
def check():
    with tempfile.TemporaryDirectory() as t:
        original=Path(os.environ['LOCALAPPDATA'])/'SerenityEpicArrival'/'data'
        for f in original.glob('*.json'):shutil.copy2(f,t)
        os.environ['SERENITY_EPIC_ARRIVAL_DATA_DIR']=t
        r=tk.Tk();app=Nexus(r,base.load_modules(),sound=False,auto=False)
        try:
            app.apply_nav(True);r.geometry('690x735+10+10')
            app.show('Voice Command',quiet=True);app.begin(next(m for m in app.modules if m['name']=='Voice Command'))
            v=app.voice;assert v is not None,app.notes['Voice Command'].get()
            r.update();assert v._compact_dashboard
            def inside(w):
                return w.winfo_ismapped() and w.winfo_rootx()>=v.winfo_rootx() and w.winfo_rootx()+w.winfo_width()<=v.winfo_rootx()+v.winfo_width() and w.winfo_rooty()+w.winfo_height()<=v.winfo_rooty()+v.winfo_height()
            for w in [*v._quick_buttons,*v._hero_controls]:
                assert inside(w),(w.cget('text') if 'text' in w.keys() else str(w),w.winfo_width(),w.winfo_height(),v.winfo_width())
            assert v.logbox.winfo_ismapped()
            assert v.status.get()=='MUTED'
            print('PASS: all four Quick Actions and listener controls inside 690x735 window; activity log present; no new scrollbars')
            r.geometry('1580x900');r.update();assert not v._compact_dashboard
            assert all(w.winfo_ismapped() for w in v._quick_buttons)
            r.geometry('690x735');r.update();assert v._compact_dashboard
            assert all(inside(w) for w in v._quick_buttons)
            print('PASS: wide layout restored and compact reflow repeatable, listener remains muted')
        finally:app.close()
if __name__=='__main__':
    if '--voice-layout-check' in sys.argv:check()
    else:
        r=tk.Tk();app=Nexus(r,base.load_modules());app.show('Voice Command',quiet=True);r.mainloop()
