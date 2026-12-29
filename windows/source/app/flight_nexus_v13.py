"""Flight Nexus 0.13: cyan themed Epic Arrival scrollbars."""
import os,sys,tempfile,shutil
from pathlib import Path
import tkinter as tk
from tkinter import ttk
import flight_nexus_v12 as prior
import dashboard as base
import epic_native_v11 as adapter
base.VERSION='0.13'
old_patch=adapter.patch_layout
def patch_layout(s):
    s=old_patch(s)
    for name,parent,orientation in [('main_scroll','left_host','vertical'),('main_hscroll','left_host','horizontal'),('sidebar_scroll','right','vertical')]:
        old=f"tk.Scrollbar({parent}, orient='{orientation}', bg=PANEL_LIGHT)"
        new=f"ttk.Scrollbar({parent}, orient='{orientation}', style='Nexus.{orientation.title()}.TScrollbar')"
        assert s.count(old)==1
        s=s.replace(old,new)
    return s
adapter.patch_layout=patch_layout
class Nexus(prior.Nexus):
    def __init__(self,root,modules,sound=True,auto=True):
        super().__init__(root,modules,sound,auto)
        self.scroll_images=[]
        self.scroll_theme()
    def scroll_theme(self):
        style=ttk.Style(self.root)
        def solid(w,h,color):
            i=tk.PhotoImage(master=self.root,width=w,height=h)
            i.put(color,to=(0,0,w,h))
            self.scroll_images.append(i)
            return i
        for orient in ('Vertical','Horizontal'):
            w,h=(12,28) if orient=='Vertical' else (28,12)
            prefix='Nexus.'+orient+'.Scrollbar.'
            track=solid(12,12,base.PANEL)
            thumb=solid(w,h,base.CYAN)
            hover=solid(w,h,'#79f5f8')
            pressed=solid(w,h,'#1bb5c2')
            style.element_create(prefix+'trough','image',track,border=2,sticky='nsew')
            style.element_create(prefix+'thumb','image',thumb,('pressed',pressed),('active',hover),border=2,sticky='nsew')
            style.layout('Nexus.'+orient+'.TScrollbar',[(prefix+'trough',{'sticky':'nswe','children':[(prefix+'thumb',{'expand':'1','sticky':'nswe'})]})])
def check():
    with tempfile.TemporaryDirectory() as temp:
        original=Path(os.environ['LOCALAPPDATA'])/'SerenityEpicArrival'/'data'
        for f in original.glob('*.json'): shutil.copy2(f,temp)
        os.environ['SERENITY_EPIC_ARRIVAL_DATA_DIR']=temp
        r=tk.Tk(); app=Nexus(r,base.load_modules(),sound=False,auto=False)
        try:
            app.show('Epic Arrival',quiet=True)
            app.begin(next(m for m in app.modules if m['name']=='Epic Arrival'))
            e=app.epic; assert e is not None,app.notes['Epic Arrival'].get()
            r.geometry('800x700'); app.apply_nav(True); r.update()
            bars=[w for w in prior.prior.prior.descendants(e) if isinstance(w,ttk.Scrollbar)]
            assert len(bars)==3,len(bars)
            if not e._travel_panel._estimate_open:e._travel_panel.toggle_estimate()
            if not e._logs_visible:e._toggle_logs()
            r.update()
            c=e._main_scroll_canvas
            assert c.yview()[1]<1,c.yview()
            v=next(w for w in bars if str(w.cget('orient'))=='vertical' and w.master==c.master)
            v.update_idletasks()
            assert v.cget('style')=='Nexus.Vertical.TScrollbar'
            # Verify the styled thumb is a real native ttk hit target and dragging moves the canvas.
            x=v.winfo_width()//2
            ys=[y for y in range(v.winfo_height()) if 'thumb' in v.identify(x,y)]
            assert ys, 'No visible thumb'
            y=ys[len(ys)//2]
            before=c.yview()[0]
            v.event_generate('<ButtonPress-1>',x=x,y=y); r.update()
            v.event_generate('<B1-Motion>',x=x,y=min(v.winfo_height()-3,y+60)); r.update()
            v.event_generate('<ButtonRelease-1>',x=x,y=min(v.winfo_height()-3,y+60)); r.update()
            assert c.yview()[0]>before,(before,c.yview())
            assert e._sidebar_scroll_canvas.yview()[0]==0
            assert app.sound.volume>=0 and not e._running
            print('PASS: three cyan scrollbars, native thumb drag, independent scrolling, compact layout; no capture or broadcast')
        finally: app.close()
if __name__=='__main__':
    if '--scroll-check' in sys.argv:check()
    else:
        r=tk.Tk();app=Nexus(r,base.load_modules());r.mainloop()
