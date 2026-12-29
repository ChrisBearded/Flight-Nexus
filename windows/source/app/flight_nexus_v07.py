"""Flight Nexus v0.7: native Head Tracker control bridge preview."""
import sys,time,json
import tkinter as tk
import flight_nexus_v06 as prior
import dashboard as base
import head_native
import docking
base.VERSION='0.7'
class Nexus(prior.Nexus):
    def __init__(self,root,modules,sound=True,auto=True):
        self.head=None
        super().__init__(root,modules,sound,auto)
    def begin(self,m):
        if m['name']!='Head Tracker': return super().begin(m)
        if self.head is None:
            self.head=head_native.HeadPage(self,self.hosts[m['name']])
        self.notes[m['name']].set('Native controls | independent tracking engine | preview')
    def close(self):
        if self.head:
            self.head.close()
        return super().close()
def main():
    testing='--head-check' in sys.argv
    root=tk.Tk()
    if testing: root.withdraw()
    modules=base.load_modules()
    app=Nexus(root,modules,sound=not testing,auto=not testing)
    if testing:
        try:
            app.show('Head Tracker',quiet=True)
            app.begin(next(m for m in modules if m['name']=='Head Tracker'))
            h=app.head; h.boot()
            deadline=time.monotonic()+12
            while time.monotonic()<deadline:
                root.update()
                if (h.path/'status.json').exists(): break
                time.sleep(.1)
            data=json.loads((h.path/'status.json').read_text())
            assert data['running'] is False
            assert data['profile']=='SC.ini',data
            assert len(data['mapped'])==6
            assert not [x for x in docking.windows() if x[1]==h.proc.pid], 'Unexpected visible tracker window'
            app.show('Overview',quiet=True); app.show('Head Tracker',quiet=True)
            assert app.head is h
            print('Real Qt bridge idle, SC.ini, six-axis telemetry, no visible tracker window; tab reuse passed')
        finally: app.close()
        print('Bridge closed cleanly')
    else: root.mainloop()
if __name__=='__main__': main()
