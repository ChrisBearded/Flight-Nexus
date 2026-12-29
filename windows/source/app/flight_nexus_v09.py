import sys, time, json, struct, tempfile, shutil
from pathlib import Path
import tkinter as tk
import flight_nexus_v07 as prior
import dashboard as base
import head_native_v09 as head
import docking
base.VERSION='0.9'
class Nexus(prior.Nexus):
    def begin(self,m):
        if m['name']!='Head Tracker': return super().begin(m)
        if self.head is None: self.head=head.HeadPage(self,self.hosts[m['name']])
        self.notes[m['name']].set('Native controls | camera preview and profile settings')
def main():
    test='--head-check' in sys.argv
    root=tk.Tk()
    if test: root.withdraw()
    modules=base.load_modules()
    app=Nexus(root,modules,sound=not test,auto=not test)
    if test:
        try:
            app.show('Head Tracker',quiet=True)
            app.begin(next(m for m in modules if m['name']=='Head Tracker'))
            h=app.head; h.settings(); root.update_idletasks()
            assert len(h.fields)>=20
            h.view()
            f=head.profile.fields(head.profile.read(head.PROFILE))
            print('Profile fields:',len(f))
            for sec,key,label,value,kind in f:
                if isinstance(kind,tuple) or kind=='curve':
                    encoded=head.profile.validate(value,kind)
                    if kind=='curve': head.profile.curve(encoded)
                    else: head.profile.slider(encoded)
            fake=bytearray(22); struct.pack_into('<IIII',fake,0,2,2,1,6); fake[16:]=bytes([0,0,255,0,255,0])
            seq,img=head.read_frame(fake); assert img.getpixel((0,0))==(255,0,0)
            # No real engine starts in this test; the previous dashboard may own it.
            app.show('Overview',quiet=True); app.show('Head Tracker',quiet=True)
            assert app.head is h and not h.running
            print('Split view, profile settings, synthetic preview decoder and tab reuse passed; camera off.')
        finally: app.close()
    else: root.mainloop()
if __name__=='__main__': main()
