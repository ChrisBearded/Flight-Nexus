"""Integrated voice dashboard reflow, without new scrollbars or engine changes."""
import tkinter as tk
from tkinter import ttk
def adapt(frame):
    # Modern compact UI owns its own responsive layout; legacy widget tree no longer applies.
    if hasattr(frame, "_compact_nav") and hasattr(frame, "_compact_hero"):
        return
    page=frame.dashboard_page
    heading,stats,lower=page.winfo_children()[:3]
    left,right=lower.winfo_children()[:2]
    live=left.winfo_children()[0]; quick=right.winfo_children()[0]
    qtitle,*qitems=quick.winfo_children()
    buttons=qitems[:4]; hint=qitems[4]
    content=frame.tabs.master
    hero_border=content.winfo_children()[0]; hero=hero_border.winfo_children()[0]
    orb,hero_text,hero_buttons=hero.winfo_children()
    status,mode,start,mute=hero_buttons.winfo_children()
    hlabels=hero_text.winfo_children()
    cards=stats.winfo_children()
    widgets=[heading,stats,lower,left,right,qtitle,*buttons,hint,orb,hero_text,hero_buttons,status,mode,start,mute,*cards]
    saved={w:w.pack_info() for w in widgets}
    oldconfig={w:{key:w.cget(key) for key in ('font','padx','pady','wraplength') if key in w.keys()} for w in [heading,qtitle,*buttons,hint,*hlabels,orb,status,start,mute]}
    for card in cards:
        for w in card.winfo_children()[0].winfo_children():
            oldconfig[w]={key:w.cget(key) for key in ('font','wraplength') if key in w.keys()}
            saved[w]=w.pack_info()
    original_mode_width=mode.cget('width')
    original_log_height=frame.logbox.cget('height')
    frame._compact_dashboard=None
    frame._quick_buttons=buttons
    frame._hero_controls=(mode,start,mute)
    def restore(w):
        w.pack(**{k:v for k,v in saved[w].items() if k!='in'})
    def reflow(event=None):
        width=content.winfo_width()
        compact=width<760
        if frame._compact_dashboard==compact:
            if compact:
                for w in hlabels:
                    if isinstance(w,tk.Label):w.configure(wraplength=max(180,width-30))
            return
        frame._compact_dashboard=compact
        if not compact:
            for w in [left,right,qtitle,*buttons,hint,orb,hero_text,hero_buttons,status,mode,start,mute,*cards]:
                w.pack_forget();w.grid_forget()
            for w,config in oldconfig.items():w.configure(**config)
            for card in cards:
                for w in card.winfo_children()[0].winfo_children():
                    w.pack_forget();restore(w)
            mode.configure(width=original_mode_width);frame.logbox.configure(height=original_log_height)
            quick.configure(width=305);quick.pack_propagate(False)
            for w in [orb,hero_text,hero_buttons,status,mode,start,mute,*cards,left,right,qtitle,*buttons,hint]:restore(w)
            heading.pack_configure(pady=(6,12));stats.pack_configure(pady=(0,12))
            return
        for w in [left,right,qtitle,*buttons,hint,orb,hero_text,hero_buttons,status,mode,start,mute,*cards]:
            w.pack_forget()
        # Keep listener controls above the notebook, using rows rather than clipping.
        hero_text.pack(fill='x',padx=8,pady=(4,0))
        for w in hlabels:
            if isinstance(w,tk.Label):w.configure(wraplength=max(180,width-30),font=('Segoe UI',9,'bold' if w==hlabels[0] else 'normal'))
        hero_buttons.pack(fill='x',padx=8,pady=(3,5))
        status.grid(row=0,column=0,sticky='w',padx=2)
        mode.configure(width=19);mode.grid(row=0,column=1,sticky='ew',padx=2)
        hero_buttons.columnconfigure(0,weight=1);hero_buttons.columnconfigure(1,weight=1)
        for col,w in enumerate((start,mute)):
            w.configure(font=('Segoe UI',9,'bold'),padx=3,pady=4)
            w.grid(row=1,column=col,sticky='ew',padx=2,pady=(3,0))
        heading.configure(font=('Segoe UI',11,'bold'));heading.pack_configure(pady=(2,4))
        stats.pack_configure(pady=(0,4))
        for col,card in enumerate(cards):
            stats.columnconfigure(col,weight=1,uniform='stat')
            card.grid(row=0,column=col,sticky='nsew',padx=2)
            for idx,w in enumerate(card.winfo_children()[0].winfo_children()):
                w.configure(font=('Segoe UI',8 if idx==0 else 12,'bold'),wraplength=110)
                w.pack_configure(padx=3,pady=(3,1) if idx==0 else (0,3))
        # Quick actions get priority over the expanding activity log.
        right.pack(side='top',fill='x',padx=2,pady=(0,4))
        quick.pack_propagate(True)
        qtitle.configure(font=('Segoe UI',10,'bold'))
        qtitle.grid(row=0,column=0,columnspan=2,sticky='w',padx=5,pady=(3,2))
        for col in range(2):quick.columnconfigure(col,weight=1,uniform='action')
        for idx,b in enumerate(buttons):
            b.configure(font=('Segoe UI',9,'bold'),padx=3,pady=4,wraplength=130)
            b.grid(row=1+idx//2,column=idx%2,sticky='ew',padx=3,pady=2)
        left.pack(side='top',fill='both',expand=True,padx=2)
        frame.logbox.configure(height=4)
    content.bind('<Configure>',reflow,add='+')
    frame.after_idle(reflow)

