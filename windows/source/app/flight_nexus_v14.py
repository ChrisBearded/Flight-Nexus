"""Flight Nexus 0.14: install scrollbar artwork in the actual shared theme."""
import sys
import tkinter as tk
from tkinter import ttk
import flight_nexus_v13 as prior
import dashboard as base
base.VERSION='0.14'
class Nexus(prior.Nexus):
    def scroll_theme(self):
        style=ttk.Style(self.root)
        previous=style.theme_use()
        # Epic and Voice both use clam. Custom ttk elements are theme-local.
        for theme in dict.fromkeys((previous,'clam')):
            style.theme_use(theme)
            super().scroll_theme()
        style.theme_use(previous)
def check():
    import os,tempfile,shutil
    from pathlib import Path
    from PIL import ImageGrab
    with tempfile.TemporaryDirectory() as temp:
        original=Path(os.environ['LOCALAPPDATA'])/'SerenityEpicArrival'/'data'
        for f in original.glob('*.json'): shutil.copy2(f,temp)
        os.environ['SERENITY_EPIC_ARRIVAL_DATA_DIR']=temp
        r=tk.Tk(); app=Nexus(r,base.load_modules(),sound=False,auto=False)
        try:
            r.geometry('900x700+20+20')
            app.show('Epic Arrival',quiet=True);app.begin(next(m for m in app.modules if m['name']=='Epic Arrival'))
            e=app.epic;assert e is not None
            app.apply_nav(True)
            if not e._travel_panel._estimate_open:e._travel_panel.toggle_estimate()
            if not e._logs_visible:e._toggle_logs()
            r.lift();r.attributes('-topmost',True);r.update()
            style=ttk.Style(r)
            assert style.theme_use()=='clam'
            bars=[w for w in prior.prior.prior.prior.descendants(e) if isinstance(w,ttk.Scrollbar)]
            assert len(bars)==3
            for b in bars:
                layout=style.layout(b.cget('style'))
                assert layout[0][0].startswith('Nexus.'),layout
            from collections import Counter
            # Inspect actual screenshot of the horizontal thumb; capture only the widget.
            h=next(b for b in bars if str(b.cget('orient'))=='horizontal')
            r.update()
            x,y=h.winfo_rootx(),h.winfo_rooty()
            im=ImageGrab.grab(bbox=(x,y,x+h.winfo_width(),y+h.winfo_height()))
            n=Counter(im.convert('RGB').getdata())[(57,229,235)]
            print('Rendered horizontal cyan pixels:',n)
            assert n>30,n
            c=e._main_scroll_canvas
            v=next(b for b in bars if str(b.cget('orient'))=='vertical' and b.master==c.master)
            x=v.winfo_width()//2
            ys=[y for y in range(v.winfo_height()) if 'thumb' in v.identify(x,y)]
            assert ys
            y=ys[len(ys)//2]; before=c.yview()[0]
            v.event_generate('<ButtonPress-1>',x=x,y=y);r.update()
            v.event_generate('<B1-Motion>',x=x,y=min(v.winfo_height()-3,y+60));r.update()
            v.event_generate('<ButtonRelease-1>',x=x,y=min(v.winfo_height()-3,y+60));r.update()
            assert c.yview()[0]>before
            print('PASS: actual cyan pixels in clam theme; scrolling works')
        finally: app.close()
if __name__=='__main__':
    if '--color-check' in sys.argv:check()
    else:
        r=tk.Tk();app=Nexus(r,base.load_modules())
        if '--epic-page' in sys.argv:app.show('Epic Arrival',quiet=True)
        r.mainloop()
