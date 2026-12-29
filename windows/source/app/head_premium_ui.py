"""Head Tracker presentation skin. Native tracker variables and callbacks are retained."""
import tkinter as tk
from tkinter import ttk
from pathlib import Path
import sys
voice_path=Path(__file__).resolve().parent/'voice_module'
if str(voice_path) not in sys.path:sys.path.insert(0,str(voice_path))
from serenity_modern_ui import rounded_chrome, round_native_button, BG, PANEL, PANEL2, DEEP, CYAN, TEXT, MUTED, EDGE, GREEN, GOLD, RED

def label(parent,text,size=10,color=TEXT,bold=False,**kwargs):
    return tk.Label(parent,text=text,bg=parent.cget('bg'),fg=color,font=('Segoe UI',size,'bold' if bold else 'normal'),**kwargs)

def walk(w):
    yield w
    for c in w.winfo_children():
        yield from walk(c)

def rounded_button(b,accent=False):
    from serenity_modern_ui import play_ui_sound
    face=round_native_button(b,accent)
    original=b.cget('command')
    caption=str(b.cget('text')).upper()
    kind='start' if caption=='START CAMERA' else 'stop' if caption=='STOP' else 'click'
    if original and not getattr(b,'_head_sound_wrapped',False):
        def invoke():
            play_ui_sound(kind)
            return b.tk.call(original)
        b.configure(command=invoke)
        b._head_sound_wrapped=True
    b._head_face=face
    return face


def wrap_label(w,margin=22):
    parent=w.master
    def resize(e=None):
        if w.winfo_exists():
            w.configure(wraplength=max(120,parent.winfo_width()-margin))
    parent.bind('<Configure>',resize,add='+')
    w.after_idle(resize)

def set_plate(w,accent=False):
    w.configure(bg=PANEL,highlightthickness=0)
    rounded_chrome(w,fill=PANEL,radius=14,accent=accent)

def decorate_tree(w):
    # Keep all native Tk variables, range limits, command callbacks and bindings.
    for x in list(walk(w)):
        if getattr(x,'_nexus_decor',False):continue
        if isinstance(x,tk.Frame):
            x.configure(bg=PANEL)
        elif isinstance(x,tk.Label):
            try:
                color=str(x.cget('fg')).lower()
                if color in ('#66daa4','#5aedaa'):new=GREEN
                elif color in ('#f4c56a','#ffcb79'):new=GOLD
                elif color in ('#fa8585','#f3a3a6'):new=RED
                elif color in ('#a7b8ca','#a5bbcc','#97bbd0'):new=MUTED
                elif color in ('#54e3df','#5aeaff','#76dceb'):new=CYAN
                else:new=TEXT
                x.configure(bg=PANEL,fg=new)
            except tk.TclError:pass
        elif isinstance(x,tk.Scale):
            x.configure(bg=PANEL2,fg=TEXT,troughcolor=DEEP,activebackground=CYAN,
                        highlightthickness=0,relief='flat',borderwidth=1,sliderrelief='raised',
                        font=('Segoe UI',10))
        elif isinstance(x,tk.Button) and not hasattr(x,'_head_face'):
            rounded_button(x,'SAVE' in str(x.cget('text')).upper() or 'BIND' in str(x.cget('text')).upper() and 'CLEAR' not in str(x.cget('text')).upper())
        elif isinstance(x,tk.Canvas):
            x.configure(bg=DEEP,highlightbackground=EDGE)

def tune_layout(page):
    # Reflow the existing slider rows vertically, never replace any slider.
    details=page.tuning_details
    groups=[g for g in details.winfo_children() if isinstance(g,tk.Frame) and any(isinstance(w,tk.Scale) for w in g.winfo_children())]
    for i,g in enumerate(groups):
        g.configure(padx=12,pady=8)
        g.pack_configure(padx=8,pady=4)
        children=[w for w in g.winfo_children() if not getattr(w,'_nexus_decor',False)]
        for w in children:w.pack_forget()
        for w in children:
            if isinstance(w,tk.Scale):
                w.pack(fill='x',expand=True,pady=(0,4))
            elif isinstance(w,tk.Label):
                w.pack(fill='x',anchor='w',pady=(2,0))
                w.configure(anchor='w',justify='left',width=0)
                wrap_label(w)
        set_plate(g)
    for g in details.winfo_children():
        if g.__class__.__name__!='CurvePreview':continue
        g.configure(padx=12,pady=10)
        g.pack_configure(padx=8,pady=4)
        set_plate(g)
        title,plots=[x for x in g.winfo_children() if isinstance(x,tk.Frame)][:2]
        for x in title.winfo_children():
            x.pack_forget()
            x.pack(fill='x',anchor='w',pady=2)
            x.configure(anchor='w',justify='left')
            wrap_label(x)
        groups=[x for x in plots.winfo_children() if isinstance(x,tk.Frame)]
        def reflow(e=None):
            width=plots.winfo_width()
            if width<50:return
            wide=width>=640
            if getattr(plots,'_head_wide',None)==wide:return
            plots._head_wide=wide
            for group in groups:
                group.pack_forget()
                group.pack(side='left' if wide else 'top',fill='both' if wide else 'x',expand=wide,padx=4,pady=4)
                for c in group.winfo_children():
                    if isinstance(c,tk.Canvas):c.configure(width=180,height=158,bg=DEEP,highlightbackground=EDGE)
        plots.bind('<Configure>',reflow,add='+')
        plots.after_idle(reflow)
    # Preserve save row and its native callback; make the hint wrap on portrait.
    for g in details.winfo_children():
        if not isinstance(g,tk.Frame):continue
        for w in g.winfo_children():
            if isinstance(w,tk.Button) and 'SAVE SETTINGS' in w.cget('text'):
                for c in g.winfo_children():
                    if isinstance(c,(tk.Button,tk.Label)):
                        c.pack_forget();c.pack(fill='x',pady=3)
                        if isinstance(c,tk.Label):c.configure(anchor='w',justify='left');wrap_label(c)
                g.configure(padx=8,pady=6);set_plate(g,True)

def adapt(page):
    import serenity_modern_ui as ui
    ui.play_ui_sound=page.app.sound.play
    shell=page.shell
    shell.configure(bg=BG,padx=12,pady=8)
    top,info,actions,video,area=[x for x in shell.winfo_children() if isinstance(x,(tk.Frame,tk.Label))][:5]
    # The original state variable, info variable and buttons stay in place.
    top.configure(bg=PANEL,padx=12,pady=8)
    for x in top.winfo_children():
        if isinstance(x,tk.Label):
            x.configure(bg=PANEL)
            if x.cget('textvariable'):
                x.configure(fg=GREEN,font=('Segoe UI',10,'bold'),anchor='e')
            else:
                x.pack_forget()
    from module_hero_banner import install_banner
    top.configure(padx=0,pady=0)
    install_banner(top,'HEAD TRACKER','REAL-TIME 6DOF TRACKING / STAR CITIZEN READY')
    set_plate(top,True)
    info.configure(bg=BG,fg=MUTED,font=('Segoe UI',10),justify='left')
    wrap_label(info)
    actions.configure(bg=BG)
    for b in actions.winfo_children():
        if isinstance(b,tk.Button):
            b.pack_configure(fill='x',expand=True,padx=3)
            rounded_button(b,'START' in b.cget('text'))
    video.configure(bg=PANEL)
    set_plate(video,True)
    page.preview.video.configure(bg=DEEP,fg=MUTED,font=('Segoe UI',13),text='CAMERA OFF')
    camera_title=label(video,'LIVE CAMERA  /  LOCAL PREVIEW',10,CYAN,True,anchor='w')
    camera_title.pack(fill='x',padx=13,pady=(8,0),before=page.preview.video)
    from head_optical_ui import install
    install(page,video,camera_title)
    # Keep camera fixed above the original scrollable controls.
    area.configure(bg=BG)
    page.canvas.configure(bg=BG)
    page.surface.configure(bg=BG)
    for title,(b,details) in page.accordion_controls.items():
        outer=b.master
        outer.configure(bg=BG)
        outer.pack_configure(padx=4,pady=(5,3))
        b.configure(pady=10,padx=12)
        rounded_button(b,True)
        decorate_tree(details)
        details.configure(padx=6,pady=5)
        set_plate(details)
    # Existing camera picker and search button, portrait-safe layout.
    row=page.camera_select.master
    for c in row.winfo_children():
        if isinstance(c,(tk.Label,tk.Button,ttk.Combobox)):
            c.pack_forget()
            c.pack(fill='x',pady=3)
    row.configure(padx=8,pady=5)
    for c in page.camera_details.winfo_children():
        if isinstance(c,tk.Label):c.configure(justify='left');wrap_label(c)
    tune_layout(page)
    # Live diagnostics use the original FPS, face-lock and mapped-pose variables.
    diag=page.diagnostics_details
    for group in list(diag.winfo_children()):
        if isinstance(group,tk.Frame) and any(isinstance(c,tk.Label) for c in group.winfo_children()):
            group.configure(padx=10,pady=8)
            group.pack_configure(padx=8,pady=5)
            set_plate(group,True)
            for c in walk(group):
                if isinstance(c,tk.Label):
                    if c.cget('textvariable') in (str(page.preview.status),str(page.preview.fps_var)):wrap_label(c)
                if isinstance(c,tk.Canvas) and not getattr(c,'_nexus_decor',False):c.configure(bg=DEEP)
            for c in list(group.winfo_children()):
                if isinstance(c,tk.Frame):
                    for r in c.winfo_children():
                        if isinstance(r,tk.Frame):
                            labels=[x for x in r.winfo_children() if isinstance(x,tk.Label)]
                            for lab in labels:lab.configure(width=0,font=('Segoe UI',9))
                            for lab in labels:lab.pack_configure(padx=(0,5))
        elif isinstance(group,tk.Label):
            group.configure(anchor='w',justify='left')
            wrap_label(group)
    page.recenter_section.configure(bg=BG)
    page.recenter_section.pack_configure(padx=4,pady=(5,10))
    rounded_button(page.recenter_toggle,True)
    decorate_tree(page.recenter_details)
    for x in walk(page.recenter_details):
        if isinstance(x,tk.Label) and x.cget('wraplength') not in ('0',0):wrap_label(x)
    for x in page.recenter_details.winfo_children():
        if isinstance(x,tk.Frame):set_plate(x)
    # Horizontal, exclusive tabs live outside the settings scroll area.
    # Keep the exact existing panel widgets and tracker variables.
    from serenity_modern_ui import ConceptButton
    nav=tk.Frame(shell,bg=BG)
    nav.pack(fill='x',before=area,pady=(0,6))
    for i in range(4):nav.columnconfigure(i,weight=1,uniform='headtabs')
    keys=list(page.accordion_controls)
    recenter_key='RECENTER BUTTON CONFIGURATION'
    tabs=[(keys[0],'Camera'),(keys[1],'Tracking'),(keys[2],'Diagnostics'),(recenter_key,'Recenter')]
    panels={k:(b.master,details,b) for k,(b,details) in page.accordion_controls.items()}
    panels[recenter_key]=(page.recenter_section,page.recenter_details,page.recenter_toggle)
    page._head_tabs={}
    page._head_active_tab=None
    page._head_tab_row=nav
    for outer,details,b in panels.values():
        b.pack_forget()
        b._head_face.place_forget()
        details.pack_forget()
        outer.pack_forget()
    def fit_viewer(_event=None):
        if page._head_active_tab is None:
            video.pack_configure(fill='both',expand=True)
        else:
            compact=max(165,min(230,round(shell.winfo_height()*.34)))
            if int(video.cget('height'))!=compact:
                video.configure(height=compact)
            video.pack_configure(fill='x',expand=False)
    shell.bind('<Configure>',fit_viewer,add='+')
    def select(key,toggle=False):
        if key not in panels:return
        previous=page._head_active_tab
        if previous==key:
            if not toggle:return
            key=None
        if previous==recenter_key:
            page.recenter_editor._stop()
        for outer,details,b in panels.values():
            details.pack_forget()
            outer.pack_forget()
        if key is None:
            area.pack_forget()
        else:
            if not area.winfo_manager():area.pack(fill='both',expand=True,after=nav)
            outer,details,b=panels[key]
            outer.pack(fill='x',padx=4,pady=(2,8))
            details.pack(fill='x')
        page.recenter_expanded=(key==recenter_key)
        if page.recenter_expanded:page.recenter_editor.refresh()
        page._head_active_tab=key
        fit_viewer()
        for k,tab in page._head_tabs.items():
            tab.accent=(key==k)
            tab.draw()
        def reset_scroll():
            if page.canvas.winfo_exists():
                page.canvas.configure(scrollregion=page.canvas.bbox('all'))
                page.canvas.yview_moveto(0)
        shell.after_idle(reset_scroll)
    for i,(key,name) in enumerate(tabs):
        tab=ConceptButton(nav,name,lambda k=key:select(k,toggle=True),width=72)
        tab.configure(height=36)
        tab.grid(row=0,column=i,sticky='ew',padx=2)
        page._head_tabs[key]=tab
    page._head_select_tab=select
    # Setup guide and existing module API continue to select their target.
    page.toggle_section=select
    page.toggle_recenter_controls=lambda:select(recenter_key)
    # Start with every optional panel collapsed, retaining all tracker values.
    area.pack_forget()
    fit_viewer()

    # Camera search toggles native disabled state. The face mirrors it on refresh.
    def tick():
        if not shell.winfo_exists():return
        b=page.camera_scan_button
        state=str(b.cget('state'))
        if getattr(b,'_head_state',None)!=state:
            b._head_state=state;b._head_face.draw()
        shell.after(400,tick)
    shell.after_idle(tick)
    page._head_premium=True





