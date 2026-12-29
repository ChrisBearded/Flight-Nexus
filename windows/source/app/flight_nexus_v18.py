"""Optional setup guide and hover help; existing engines unchanged."""
import os,sys,json,tempfile,shutil
from pathlib import Path
import tkinter as tk
from tkinter import ttk
import flight_nexus_v17 as prior
import dashboard as base
base.VERSION='0.18'
GUIDE=Path(os.environ["FLIGHT_NEXUS_DATA_DIR"])/"nexus_setup_guide.json"
STEPS=[
 ('Welcome','Flight Nexus combines quantum music, head tracking and offline voice commands. Configure only the features you need. Nothing starts automatically from this guide.','Overview','OPEN FLIGHT CONTROL'),
 ('Quantum music','Choose your ship profile and game monitor in Epic Arrival. Import or select a soundtrack. Start the scanner yourself, then test a quantum jump in Star Citizen.','Epic Arrival','OPEN EPIC ARRIVAL'),
 ('Head tracking','Choose your camera in Head Tracker settings. Save changes while tracking is off. Start tracking manually, check the camera and helmet preview, then center while looking straight ahead. Verify head tracking is enabled in Star Citizen.','Head Tracker','OPEN TRACKER SETTINGS'),
 ('Voice commands','Select your microphone and wake phrase, then save settings. With listening muted, use Test Mic. Enable Test Mode or Speech test (no keys) for your first recognition trial. Enable live key output only after checking bindings. Mute and restart listening after vocabulary changes.','Voice Command','OPEN VOICE SETTINGS'),
 ('Optional Warhorn','Configure your sound effect and hotkey. Proximity Broadcast is optional. Get VB-CABLE from https://vb-audio.com/Cable/ (see START HERE for setup). Extract the download, run its installer as administrator, restart Windows, and select the matching playback and recording endpoints. Enable broadcast only when intended.','Epic Arrival','OPEN WARHORN SETTINGS'),
 ('Ready to fly','In Overview, check Include for your desired modules, then press Start All. Green is active, cyan standby, amber transitioning, red error. Stop All also stops Warhorn routes. Reopen this guide from Settings anytime.','Overview','OPEN FLIGHT CONTROL')]
TIPS={'START ALL':'Start only the checked modules. Warhorn routes stay separate.','STOP ALL':'Stop every module, including Warhorn routes.','INCLUDE':'Choose whether Start All includes this module. Saved automatically.','START':'Start this module using its saved settings.','STOP':'Stop this module; other modules keep running.','OPEN':'Open full module controls without stopping other modules.','CENTER':'Look straight ahead, then reset the tracking center.','START TRACKING':'Open the configured camera and start head tracking.','TRACKING VIEW':'Show camera preview and mapped head pose.','SAVE CHANGES':'Save tracker profile changes while tracking is off.','START LISTENING':'Start offline speech recognition.','MUTE':'Stop listening and repeating commands.','MUTE MICROPHONE':'Stop listening and repeating commands.','MICROPHONE SETTINGS':'Choose microphone, wake phrase and recognition safety.','TEST MIC':'Test the selected microphone while listening is muted.','SAVE ALL SETTINGS':'Save voice settings; restart listening after vocabulary or device changes.','+ ADD CUSTOM COMMAND':'Add spoken phrases for a keyboard shortcut. Restart listening after saving.','SETUP GUIDE':'Open the optional step-by-step guide.','RETRY':'Try loading this module again.','WARHORN  /  SOUND EFFECTS':'Configure sound effects and optional proximity broadcast.','TEST LAB: ETA + FLASH':'Experimental timing sensors; leave unchanged if normal scanning works.','+ NEW SHIP':'Create a quantum timing profile for another ship.','INTERFACE SOUNDS':'Adjust interface effects, not game or music volume.','NEXT':'Continue without automatically activating anything.','BACK':'Return to the previous step.','FINISH':'Close the guide and remember completion.','SKIP GUIDE':'Dismiss the guide; reopen from Settings anytime.'}
class Hover:
    def __init__(self,app):
        self.app=app;self.root=app.root;self.job=None;self.tip=None;self.target=None
        for seq,fn in [('<Enter>',self.enter),('<Leave>',self.leave),('<ButtonPress>',self.leave),('<Destroy>',self.destroy)]:
            self.root.bind_all(seq,fn,add='+')
    def wording(self,w):
        if w is getattr(self.app,'nav_toggle',None):return 'Collapse or expand navigation. Ctrl+B.'
        if not isinstance(w,(tk.Button,tk.Checkbutton,ttk.Button,ttk.Checkbutton)):return ''
        t=str(w.cget('text')).strip().upper()
        if t.startswith('HOTKEY:'):return 'Enable the configured Warhorn hotkey. Does not enable broadcast.'
        if t.startswith('BROADCAST:'):return 'Explicitly enable the saved virtual audio route for Warhorn.'
        return TIPS.get(t,'')
    def enter(self,e):
        self.hide()
        if self.wording(e.widget):
            self.target=e.widget;self.job=self.root.after(700,self.show)
    def leave(self,e):self.hide()
    def destroy(self,e):
        if e.widget is self.target:self.hide()
    def hide(self):
        if self.job:self.root.after_cancel(self.job);self.job=None
        if self.tip:
            t=self.tip;self.tip=None
            try:t.destroy()
            except tk.TclError:pass
        self.target=None
    def show(self):
        self.job=None;w=self.target
        if not w or not w.winfo_exists() or not w.winfo_ismapped():return
        text=self.wording(w)
        if not text:return
        t=tk.Toplevel(self.root);self.tip=t;t.wm_overrideredirect(True)
        # Anchor above the control so it cannot cover the pointer.
        tk.Label(t,text=text,bg=base.PANEL,fg=base.TEXT,highlightbackground=base.CYAN,highlightthickness=1,wraplength=265,justify='left',padx=9,pady=6,font=('Segoe UI',9)).pack()
        t.update_idletasks();t.geometry('+%d+%d'%(w.winfo_rootx(),w.winfo_rooty()-t.winfo_reqheight()-5))
class Nexus(prior.Nexus):
    def __init__(self,root,modules,sound=True,auto=True):
        self.guide=None;self.guide_index=0;self.hover=None
        super().__init__(root,modules,sound,auto)
        self.hover=Hover(self)
        if auto and not GUIDE.exists():root.after(800,self.open_guide)
    def show(self,page,quiet=False):
        super().show(page,quiet)
        if page in ('Overview','Settings') and not self.closing:
            self.button(self.body,'SETUP GUIDE',self.open_guide).pack(anchor='w',pady=4)
    def open_guide(self):
        if self.guide and self.guide.winfo_exists():self.guide.deiconify();self.guide.lift();return
        self.guide_index=0
        g=tk.Toplevel(self.root);self.guide=g;g.title('Flight Nexus | Setup Guide');g.configure(bg=base.BG)
        g.transient(self.root);g.geometry('490x420%+d%+d'%(self.root.winfo_rootx()+30,self.root.winfo_rooty()+30))
        g.minsize(420,360);g.protocol('WM_DELETE_WINDOW',self.dismiss_guide)
        self.render_guide()
    def render_guide(self):
        g=self.guide
        for w in g.winfo_children():w.destroy()
        title,desc,page,action=STEPS[self.guide_index]
        box=tk.Frame(g,bg=base.BG,padx=20,pady=16);box.pack(fill='both',expand=True)
        self.label(box,'SETUP GUIDE   /   %d OF %d'%(self.guide_index+1,len(STEPS)),10,base.CYAN,True).pack(anchor='w')
        self.label(box,title,21,base.TEXT,True).pack(anchor='w',pady=(8,6))
        msg=tk.Label(box,text=desc,bg=base.BG,fg=base.TEXT,justify='left',anchor='nw',font=('Segoe UI',11),wraplength=430)
        msg.pack(fill='both',expand=True);box.bind('<Configure>',lambda e:msg.configure(wraplength=max(250,e.width-40)))
        self.button(box,action,self.guide_action).pack(anchor='w',pady=5)
        self.label(box,'Open the module to configure it; reopen the guide to resume.',9,base.MUTED,wraplength=430,justify='left').pack(anchor='w',pady=4)
        controls=tk.Frame(box,bg=base.BG);controls.pack(fill='x',pady=4)
        b=self.button(controls,'BACK',lambda:self.move(-1));b.pack(side='left');b.configure(state='normal' if self.guide_index else 'disabled')
        self.button(controls,'SKIP GUIDE',self.dismiss_guide).pack(side='left',padx=5)
        self.button(controls,'FINISH' if self.guide_index==len(STEPS)-1 else 'NEXT',self.dismiss_guide if self.guide_index==len(STEPS)-1 else lambda:self.move(1)).pack(side='right')
    def move(self,delta):
        self.guide_index=max(0,min(len(STEPS)-1,self.guide_index+delta));self.render_guide()
    def guide_action(self):
        i=self.guide_index;page=STEPS[i][2]
        self.guide.withdraw()
        self.show(page);self.ensure(page) if page in prior.NAMES else None
        if i==2:self.head.settings()
        elif i==3:self.voice.navigate(self.voice.settings_page)
        elif i==4:self.epic._warhorn_dialog()
        # Guide remains nonmodal and can be resumed through Overview/Settings.
    def dismiss_guide(self):
        if self.guide:self.guide.destroy();self.guide=None
        if not self.testing:
            try:GUIDE.write_text(json.dumps({'seen':True}),encoding='utf-8')
            except OSError:pass
    def close(self):
        if self.hover:self.hover.hide()
        if self.guide:self.guide.destroy();self.guide=None
        return super().close()
def check():
    with tempfile.TemporaryDirectory() as t:
        p=Path(t)
        for f in (Path(os.environ['LOCALAPPDATA'])/'SerenityEpicArrival'/'data').glob('*.json'):shutil.copy2(f,p)
        os.environ['SERENITY_EPIC_ARRIVAL_DATA_DIR']=t
        src=Path(os.environ['APPDATA'])/'Voice Command Recognition Preview'/'settings.json'
        dst=p/'Voice Command Recognition Preview'/'settings.json';dst.parent.mkdir()
        if src.exists():shutil.copy2(src,dst)
        os.environ['APPDATA']=t
        r=tk.Tk();r.withdraw();app=Nexus(r,base.load_modules(),sound=False,auto=False)
        try:
            app.open_guide()
            for i in range(6):
                assert app.guide_index==i
                if i<5:app.move(1)
            app.move(-1);assert app.guide_index==4
            app.guide_index=3;app.guide_action()
            assert app.voice.status.get()=='MUTED' and app.active=='Voice Command'
            app.open_guide();assert app.guide_index==3
            app.guide_index=2;app.guide_action()
            assert not app.head.running and app.head.editor
            app.guide_index=1;app.guide_action();assert not app.epic._running and not any(app.warhorn_state().values())
            app.dismiss_guide();app.show('Overview',quiet=True)
            assert app.hover.wording(app.overview_rows['Head Tracker'][2])
            app.show('Settings',quiet=True)
            assert any(isinstance(w,tk.Button) and w.cget('text')=='SETUP GUIDE' for w in app.body.winfo_children())
            print('PASS: six guide steps, resume, existing settings links, standby engines, hover text, Settings entry')
        finally:app.close()
if __name__=='__main__':
    if '--guide-check' in sys.argv:check()
    else:
        r=tk.Tk();app=Nexus(r,base.load_modules());r.mainloop()
