"""Flight Nexus Epic Arrival premium presentation. No engine or setting edits."""
import tkinter as tk
from tkinter import ttk
from pathlib import Path
import sys
vp=Path(__file__).resolve().parent/'voice_module'
if str(vp) not in sys.path:sys.path.insert(0,str(vp))
from serenity_modern_ui import rounded_chrome, round_native_button, BG, PANEL, PANEL2, DEEP, CYAN, TEXT, MUTED, EDGE, GREEN, GOLD, RED

def walk(w):
    yield w
    for c in w.winfo_children():yield from walk(c)

def plate(w,accent=False):
    w.configure(bg=PANEL,highlightthickness=0)
    rounded_chrome(w,fill=PANEL,radius=14,accent=accent)

def caption(b):
    v=b.cget('textvariable')
    return str(b.getvar(v)) if v else str(b.cget('text'))

def button(b,accent=False):
    if hasattr(b,'_epic_face'):return
    face=round_native_button(b,accent)
    original=face.draw
    def paint(e=None):
        if not b.winfo_exists():return
        face.caption=caption(b)
        disabled=str(b.cget('state'))=='disabled'
        face.accent=accent and not disabled
        original(e)
        # Native button state and current caption are the source of truth.
        w,h=face.winfo_width(),face.winfo_height()
        if w<4 or h<4:return
        # Replace just the original text item so long labels fit narrow panels.
        items=face.find_all()
        if items and face.type(items[-1])=='text':face.delete(items[-1])
        fg=MUTED if disabled else (GREEN if ': ENABLED' in face.caption or face.caption in ('MUSIC ON','POPUPS ON') else TEXT)
        from tkinter.font import Font
        size=10
        weight='bold' if face.accent else 'normal'
        while size>7 and Font(root=b,font=('Segoe UI',size,weight)).measure(face.caption)>w-10:size-=1
        face.create_text(w/2,h/2,text=face.caption,fill=fg,font=('Segoe UI',size,weight),width=max(10,w-8),justify='center')
    face.draw=paint
    face.bind('<Configure>',paint)
    b._epic_face=face
    b._epic_state=None
    return face

def wrap(w,parent=None,margin=20):
    parent=parent or w.master
    def resize(e=None):
        if w.winfo_exists():
            w.configure(wraplength=max(90,parent.winfo_width()-margin))
    parent.bind('<Configure>',resize,add='+')
    parent.after_idle(resize)

def skin_tree(w):
    for c in list(walk(w)):
        if getattr(c,'_nexus_decor',False) or getattr(c,'_epic_face',False):continue
        if isinstance(c,tk.Frame):
            c.configure(bg=PANEL)
        elif isinstance(c,tk.Label):
            old=str(c.cget('fg')).lower()
            color={'#829bae':MUTED,'#76dceb':CYAN,'#efc17b':GOLD,'#7be2ad':GREEN,'#ee8f8f':RED}.get(old,TEXT)
            c.configure(bg=PANEL,fg=color)
        elif isinstance(c,tk.Button):
            name=caption(c).upper()
            button(c,('START MONITORING' in name or name.startswith(('SAVE','SHOW ESTIMATE','ESTIMATE'))))
        elif isinstance(c,tk.Scale):
            c.configure(bg=PANEL2,fg=TEXT,troughcolor=DEEP,activebackground=CYAN,sliderrelief='raised',borderwidth=1,highlightthickness=0)
        elif isinstance(c,tk.Entry) and not isinstance(c,ttk.Widget):
            c.configure(bg=DEEP,fg=TEXT,insertbackground=CYAN,relief='flat',highlightbackground=EDGE,highlightcolor=CYAN,highlightthickness=1)
        elif isinstance(c,tk.Checkbutton):
            c.configure(bg=PANEL,fg=TEXT,activebackground=PANEL,activeforeground=TEXT,selectcolor=DEEP)

def group_sidebar(pad):
    # Tk permits a widget to remain a child of pad while packed into a child
    # container. Preserve all widget identities, commands, variables and events.
    widgets=list(pad.pack_slaves())
    groups=[]
    for w in widgets:
        heading=w.cget('text') if isinstance(w,tk.Label) else ''
        if heading in ('FLIGHT PROFILE','SOUNDTRACK','ARRIVAL TIMING','SYSTEM CONTROLS'):
            groups.append((heading,[]))
        if not groups:groups.append(('FLIGHT PROFILE',[]))
        groups[-1][1].append((w,dict(w.pack_info())))
    for w in widgets:w.pack_forget()
    pad.configure(bg=BG)
    for i,(heading,items) in enumerate(groups,1):
        outer=tk.Frame(pad,bg=PANEL,padx=12,pady=10)
        outer.pack(fill='x',pady=(0,8))
        plate(outer,accent=i==4)
        for w,info in items:
            opts={k:v for k,v in info.items() if k not in ('in','before','after')}
            opts['in_']=outer
            if isinstance(w,tk.Label):
                if w.cget('text')==heading:
                    w.configure(text=f'{i:02d}  /  {heading}',fg=CYAN,font=('Segoe UI',10,'bold'))
                    opts['pady']=(0,8)
                else:
                    w.configure(justify='left',anchor='w')
                    wrap(w,outer,26)
            w.pack(**opts)
            w.lift()
        # Original nested button rows still own their buttons.
    return groups

def adapt(e,app):
    if getattr(e,'_epic_premium',False):return
    import serenity_modern_ui as ui
    ui.play_ui_sound=app.sound.play
    shell=e._responsive_row.master
    header=shell.pack_slaves()[0]
    shell.configure(bg=BG)
    shell.pack_configure(padx=10,pady=9)
    e.configure(bg=BG)
    header.configure(bg=PANEL,padx=12,pady=8)
    for w in header.winfo_children():
        if isinstance(w,tk.Frame):
            w.configure(bg=PANEL)
            labels=[x for x in w.winfo_children() if isinstance(x,tk.Label)]
            if labels:
                labels[0].configure(text='EPIC ARRIVAL',bg=PANEL,fg=TEXT,font=('Segoe UI',19,'bold'))
                if len(labels)>1:labels[1].configure(text='QUANTUM SYNC  /  FLIGHT NEXUS',bg=PANEL,fg=CYAN,font=('Segoe UI',9,'bold'))
        elif w is e._pill:
            w.configure(bg=PANEL2,padx=9,pady=7,font=('Segoe UI',10,'bold'))
    for child in header.pack_slaves():
        if isinstance(child,tk.Frame):
            child.pack_forget()
    from module_hero_banner import install_banner
    header.configure(padx=0,pady=0)
    artwork=install_banner(header,'EPIC ARRIVAL','QUANTUM MUSIC / ARRIVAL BROADCAST / OCR DETECTION')
    # Keep the approved art crisp while reserving room for fixed flight controls
    # and the horizontal tabs beneath the monitoring display.
    artwork.configure(height=82)
    e._nexus_epic_banner=artwork
    plate(header,True)
    header.pack_configure(pady=(0,7))
    row=e._responsive_row
    row.configure(bg=BG)
    for child in row.winfo_children():
        if isinstance(child,tk.Frame):child.configure(bg=BG)
    main=e._main_scroll_canvas
    side=e._sidebar_scroll_canvas
    main.configure(bg=BG);side.configure(bg=BG)
    left=main.nametowidget(main.itemcget(main.find_all()[0],'window'))
    right=side.nametowidget(side.itemcget(side.find_all()[0],'window'))
    left.configure(bg=BG);right.configure(bg=BG)
    pad=next(w for w in right.winfo_children() if isinstance(w,tk.Frame))
    skin_tree(pad)
    pad.pack_configure(padx=5,pady=3)
    group_sidebar(pad)
    # Keep the original animated countdown and all data calculations untouched.
    viewer=e._canvas.master
    viewer.configure(bg=PANEL,padx=7,pady=7)
    plate(viewer,False)
    e._canvas.pack_configure(padx=3,pady=3)
    stats=next(iter(e._stat_widgets.values())).master.master
    stats.configure(bg=BG)
    for name,val in e._stat_widgets.items():
        tile=val.master
        tile.configure(bg=PANEL)
        for lab in tile.winfo_children():
            if isinstance(lab,tk.Label):lab.configure(bg=PANEL)
        plate(tile)
    travel=e._travel_panel
    if travel:
        skin_tree(travel)
        plate(travel,True)
        # Long notes are wrapped, and existing estimator inputs are still native.
        for w in list(walk(travel)):
            if isinstance(w,tk.Label) and w.master==travel._estimate_body:
                w.configure(justify='left');wrap(w,travel,35)
        style=ttk.Style(e)
        style.configure('Epic.Premium.TCombobox',fieldbackground=PANEL2,background=PANEL2,foreground=TEXT,arrowcolor=CYAN,bordercolor=EDGE,padding=5)
        style.map('Epic.Premium.TCombobox',fieldbackground=[('readonly',PANEL2)],foreground=[('readonly',TEXT)])
        travel.drive_combo.configure(style='Epic.Premium.TCombobox')
    logs=e._log
    logs.configure(bg=DEEP,fg=MUTED,insertbackground=CYAN)
    for w in left.winfo_children():
        if isinstance(w,tk.Frame) and any(isinstance(c,tk.Button) and caption(c)=='COPY LOG' for c in w.winfo_children()):
            w.configure(bg=BG)
            for c in w.winfo_children():
                if isinstance(c,tk.Label):c.configure(bg=BG,fg=CYAN)
                elif isinstance(c,tk.Button):button(c,caption(c)!='COPY LOG')
    for b in getattr(app,'_warhorn_buttons',{}).values():button(b,True)
    from nexus_scroll_theme import apply_scrollbar_theme
    apply_scrollbar_theme(app.root,e)
    def decorate_top(top):
        top.configure(bg=PANEL)
        skin_tree(top)
        apply_scrollbar_theme(app.root,top)
        from dialog_chrome import install
        install(top)
        top._epic_dialog_skin=True
    # On-demand dialogs retain their original handlers and settings. Only the
    # created widgets are styled after opening; no preview or save is invoked.
    for name in ('_warhorn_dialog','_broadcast_dialog','_discord_dialog','_experiment_dialog'):
        original=getattr(e,name)
        def decorate_dialog(original=original):
            result=original()
            for w in e.winfo_children():
                if isinstance(w,tk.Toplevel) and not getattr(w,'_epic_dialog_skin',False):
                    decorate_top(w)
            return result
        setattr(e,name,decorate_dialog)
    # The original buttons captured callbacks before the skin. Observe newly
    # created dialogs and dynamic text/state without rewriting those callbacks.
    def refresh():
        if not e.winfo_exists():return
        for top in e.winfo_children():
            if isinstance(top,tk.Toplevel) and not getattr(top,'_epic_dialog_skin',False):
                decorate_top(top)
        for b in list(walk(e))+list(getattr(app,'_warhorn_buttons',{}).values()):
            if isinstance(b,tk.Button) and hasattr(b,'_epic_face'):
                state=(caption(b),str(b.cget('state')))
                if b._epic_state!=state:
                    b._epic_state=state;b._epic_face.draw()
        e.after(350,refresh)
    e.after_idle(refresh)
    from epic_accordion_ui import install as install_accordion
    install_accordion(e,app,globals())
    e._epic_premium=True

