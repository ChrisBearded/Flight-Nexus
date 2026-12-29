"""Epic Arrival: fixed HUD, faithful System Controls, four bottom tabs.

Presentation-only adapter. The original native buttons and callbacks remain
authoritative for OCR, soundtrack, arrival timing, Warhorn and audio routing.
"""
import tkinter as tk

AUDIO_TAB='SOUNDTRACK & ARRIVAL TIMING'
TABS=('FLIGHT PROFILE',AUDIO_TAB,'QUANTUM ESTIMATE','EVENT LOGS')


def install(e,app,colors):
    if getattr(e,'_epic_accordion_installed',False):
        return
    from epic_premium_ui import button as decorate_native_button, plate as round_panel
    from serenity_modern_ui import ConceptButton

    bg=colors['BG']; panel=colors['PANEL']; secondary=colors['PANEL2']
    cyan=colors['CYAN']; text=colors['TEXT']; muted=colors['MUTED']
    edge=colors['EDGE']
    row=e._responsive_row; shell=row.master; fixed=e._nexus_fixed_header
    fixed.configure(bg=bg)
    fixed.pack_configure(pady=(0,3))
    viewer=e._canvas.master
    stats=next(iter(e._stat_widgets.values())).master.master
    stat_items=list(e._stat_widgets.values())
    e._canvas.configure(height=238)

    # Existing premium settings: preserve all original widgets and handlers.
    side_canvas=e._sidebar_scroll_canvas
    side_host=side_canvas.master
    side_content=side_canvas.nametowidget(
        side_canvas.itemcget(side_canvas.find_all()[0],'window'))
    pad=next(w for w in side_content.winfo_children()
             if isinstance(w,tk.Frame))
    groups=[w for w in pad.pack_slaves() if isinstance(w,tk.Frame)
            and len(w.pack_slaves())>=2]
    if len(groups)!=4:
        raise RuntimeError('Epic settings groups changed from expected four')
    group_names=('FLIGHT PROFILE','SOUNDTRACK','ARRIVAL TIMING','SYSTEM CONTROLS')
    all_groups=dict(zip(group_names,groups))
    for group in groups:
        group.pack_forget()

    # Hide the obsolete row above the banner, but keep the original buttons
    # alive so dashboard status polling and explicit enable commands work.
    routes=getattr(app,'_warhorn_buttons',{})
    if set(routes)!={'hotkey','broadcast'}:
        raise RuntimeError('Hotkey/Broadcast controls missing')
    native_hotkey=routes['hotkey']; native_broadcast=routes['broadcast']
    if native_hotkey.master is not native_broadcast.master:
        raise RuntimeError('Hotkey/Broadcast original containers differ')
    route_row=native_hotkey.master
    route_row.pack_forget()

    # Fixed System Controls panel: same layout and labels as official Epic
    # Arrival, with each control directly invoking the ORIGINAL widget.
    toolbar=tk.Frame(fixed,bg=panel,highlightthickness=0,
                     padx=12,pady=10)
    # Use the exact rounded chrome used by the original Epic settings cards.
    round_panel(toolbar,accent=False)
    # Gridded beside the sensor after all original callbacks are attached.
    top=tk.Frame(toolbar,bg=panel)
    top.pack(fill='x',pady=(0,3))
    tk.Label(top,text='SYSTEM CONTROLS',bg=panel,fg=cyan,
             font=('Segoe UI',10,'bold')).pack(side='left')
    profile=tk.Frame(top,bg=panel)
    profile.pack(side='right')
    tk.Label(profile,text='SHIP',bg=panel,fg=muted,
             font=('Segoe UI',9,'bold')).pack(side='left',padx=(0,6))
    tk.Label(profile,textvariable=e.profile_var,bg=panel,fg=text,
             font=('Segoe UI',9,'bold')).pack(side='left',padx=(0,13))
    tk.Label(profile,text='DRIVE',bg=panel,fg=muted,
             font=('Segoe UI',9,'bold')).pack(side='left',padx=(0,6))
    if e._travel_panel is not None:
        tk.Label(profile,textvariable=e._travel_panel.selection,bg=panel,fg=cyan,
                 font=('Segoe UI',9,'bold')).pack(side='left')

    # Original-style stacked Start / Stop / Reset, Music and Popups paired,
    # Interface Sounds full-width. Kept in the compact right-hand control card.
    controls=tk.Frame(toolbar,bg=panel)
    controls.pack(fill='x',padx=6)
    mirrors={}
    def mirror(parent,key,source,accent=False,width=0):
        def invoke_source():
            if source.winfo_exists() and str(source.cget('state'))!='disabled':
                source.invoke()
        old=source.cget('textvariable')
        kwargs={'textvariable':old} if old else {'text':source.cget('text')}
        child=tk.Button(parent,command=invoke_source,bg=panel,relief='flat',
                        bd=0,font=('Segoe UI',9,'bold'),height=1,pady=4,
                        cursor='hand2',**kwargs)
        child.pack(side='left',fill='x',expand=True,padx=3,pady=2)
        decorate_native_button(child,accent)
        mirrors[key]=(child,source)
        return child

    original_sounds=next((w for w in pad.winfo_children()
        if isinstance(w,tk.Button) and str(w.cget('text'))=='INTERFACE SOUNDS'),None)
    if original_sounds is None:
        raise RuntimeError('Original Interface Sounds button missing')
    start_row=tk.Frame(controls,bg=panel)
    start_row.pack(fill='x')
    mirror(start_row,'start',e._start_btn,True)
    stop_row=tk.Frame(controls,bg=panel)
    stop_row.pack(fill='x')
    mirror(stop_row,'stop',e._stop_btn)
    reset_row=tk.Frame(controls,bg=panel)
    reset_row.pack(fill='x')
    mirror(reset_row,'reset',e._reset_btn)
    toggle_row=tk.Frame(controls,bg=panel)
    toggle_row.pack(fill='x')
    mirror(toggle_row,'music',e._music_btn)
    mirror(toggle_row,'popups',e._overlay_btn)
    sound_row=tk.Frame(controls,bg=panel)
    sound_row.pack(fill='x')
    mirror(sound_row,'sounds',original_sounds)

    # Warhorn route activators are now available inside SOUNDTRACK only,
    # retaining their original button commands and live status text.
    soundtrack_group=all_groups['SOUNDTRACK']
    route_panel=tk.Frame(soundtrack_group,bg=panel,padx=5,pady=7)
    route_panel.pack(fill='x',pady=(9,1))
    tk.Label(route_panel,text='WARHORN HOTKEY / PROXIMITY BROADCAST',
             bg=panel,fg=cyan,font=('Segoe UI',9,'bold'),anchor='w').pack(fill='x',pady=(0,4))
    route_line=tk.Frame(route_panel,bg=panel)
    route_line.pack(fill='x')
    mirror(route_line,'hotkey',native_hotkey)
    mirror(route_line,'broadcast',native_broadcast)
    tk.Label(route_panel,text='Optional audio routes; enable only when configured.',
             bg=panel,fg=muted,font=('Segoe UI',9),anchor='w').pack(fill='x',pady=(3,0))

    # Real shared-grid composition: all three existing widgets are direct
    # children of the SAME fixed_header. This avoids Tk/Win32 overlap caused
    # by pack(in_=...) with geometry masters other than actual parents.
    viewer.pack_forget()
    stats.pack_forget()
    fixed.grid_columnconfigure(0,weight=3)
    fixed.grid_columnconfigure(1,weight=2,minsize=350)
    fixed.grid_rowconfigure(0,weight=0)
    fixed.grid_rowconfigure(1,weight=1)
    viewer.grid(row=0,column=0,rowspan=2,sticky='nsew',padx=(0,8))
    stats.grid(row=0,column=1,sticky='ew',pady=(0,4))
    for index,value in enumerate(stat_items):
        tile=value.master
        tile.pack_forget()
        title=next(w for w in tile.winfo_children()
                   if isinstance(w,tk.Label) and w is not value)
        title.configure(font=('Segoe UI',8,'bold'))
        title.pack_configure(padx=5,pady=(4,1))
        value.configure(font=('Segoe UI',11,'bold'))
        value.pack_configure(padx=5,pady=(0,5))
        tile.pack(side='left',fill='both',expand=True,
                  padx=(0,4) if index<len(stat_items)-1 else 0)
    toolbar.grid(row=1,column=1,sticky='nsew')
    sensor_column=viewer
    control_column=toolbar

    # Resize the visualizer and banner only; never change OCR/ETA/audio data.
    def resize_fixed(event=None):
        if event is not None and event.widget is not app.root:
            return
        if not e.winfo_exists():
            return
        height=app.root.winfo_height()
        timer_height,banner_height=(
            (190,60) if height<760 else
            (226,70) if height<1000 else
            (252,82))
        if int(e._canvas.cget('height'))!=timer_height:
            e._canvas.configure(height=timer_height)
        banner=getattr(e,'_nexus_epic_banner',None)
        if banner is not None and banner.winfo_exists():
            if int(banner.cget('height'))!=banner_height:
                banner.configure(height=banner_height)
    app.root.bind('<Configure>',resize_fixed,add='+')
    app.root.after_idle(resize_fixed)

    # Real original estimate, catalog and log remain untouched. Simply open
    # the estimate body automatically; the bottom tab replaces Show/Hide.
    main_canvas=e._main_scroll_canvas
    main_host=main_canvas.master
    left=main_canvas.nametowidget(
        main_canvas.itemcget(main_canvas.find_all()[0],'window'))
    travel=e._travel_panel
    for child in list(left.pack_slaves()):
        child.pack_forget()
    if travel is not None:
        if not travel._estimate_open:
            travel.toggle_estimate()
        travel._estimate_toggle.pack_forget()
    logs_title=None
    for child in left.winfo_children():
        if isinstance(child,tk.Frame) and e._log_toggle_button in child.winfo_children():
            logs_title=child
            break
    if logs_title is None:
        raise RuntimeError('Original Epic event log toolbar missing')
    e._log_toggle_button.pack_forget()
    e._log.pack_forget()
    e._logs_visible=False

    # Full-width tabs scroll below the two-column fixed flight deck.
    row.unbind('<Configure>')
    main_host.grid_forget()
    side_host.grid_forget()
    row.grid_rowconfigure(0,weight=1,minsize=0)
    row.grid_rowconfigure(1,weight=0,minsize=0)
    row.grid_columnconfigure(0,weight=1,minsize=0)
    row.grid_columnconfigure(1,weight=0,minsize=0)
    side_host.grid_propagate(False)
    main_host.grid_propagate(False)
    swindow=side_canvas.find_all()[0]
    mwindow=main_canvas.find_all()[0]
    def resize_sidebar(event):
        width=max(300,min(820,event.width-18))
        side_canvas.itemconfigure(swindow,width=width)
        side_canvas.coords(swindow,max(0,(event.width-width)//2),0)
    def resize_main(event):
        width=max(620,min(1080,event.width-18))
        main_canvas.itemconfigure(mwindow,width=width)
        main_canvas.coords(mwindow,max(0,(event.width-width)//2),0)
    side_canvas.bind('<Configure>',resize_sidebar)
    main_canvas.bind('<Configure>',resize_main)

    nav=tk.Frame(shell,bg=bg)
    nav.pack(fill='x',before=row,pady=(0,5))
    tabs={}
    current={'name':None}
    def show_tab(name):
        if name not in TABS:
            raise ValueError('Invalid Epic Arrival tab: '+str(name))
        new=None if current['name']==name else name
        for group in groups:
            group.pack_forget()
        if travel is not None:
            travel.pack_forget()
        logs_title.pack_forget()
        e._log.pack_forget()
        side_host.grid_forget()
        main_host.grid_forget()
        current['name']=new
        if new==AUDIO_TAB:
            for section in ('SOUNDTRACK','ARRIVAL TIMING'):
                all_groups[section].pack(fill='x',padx=5,pady=(3,9))
            side_host.grid(row=0,column=0,sticky='nsew')
            side_canvas.yview_moveto(0)
        elif new in all_groups:
            all_groups[new].pack(fill='x',padx=5,pady=(3,9))
            side_host.grid(row=0,column=0,sticky='nsew')
            side_canvas.yview_moveto(0)
        elif new=='QUANTUM ESTIMATE' and travel is not None:
            if not travel._estimate_open:
                travel.toggle_estimate()
            travel._estimate_toggle.pack_forget()
            travel.pack(fill='x',padx=7,pady=(7,8))
            main_host.grid(row=0,column=0,sticky='nsew')
            main_canvas.yview_moveto(0)
        elif new=='EVENT LOGS':
            logs_title.pack(fill='x',padx=9,pady=(7,4))
            e._log.pack(fill='both',expand=True,padx=9,pady=(0,10))
            main_host.grid(row=0,column=0,sticky='nsew')
            main_canvas.yview_moveto(0)
        for label,tab in tabs.items():
            tab.accent=(label==new)
            tab.draw()
        return new

    for name in TABS:
        tab=ConceptButton(nav,name.title(),lambda x=name:show_tab(x),
                          accent=False,width=155)
        tab.pack(side='left',fill='x',expand=True,padx=2,pady=2)
        tabs[name]=tab

    def refresh_mirrors():
        if not e.winfo_exists():
            return
        for child,source in mirrors.values():
            if not child.winfo_exists() or not source.winfo_exists():
                continue
            caption=str(source.cget('text'))
            value_name=source.cget('textvariable')
            if value_name:
                child.configure(textvariable=value_name)
            else:
                if child.cget('text')!=caption:
                    child.configure(text=caption)
            if str(child.cget('state'))!=str(source.cget('state')):
                child.configure(state=source.cget('state'))
            # The existing Epic premium UI refresh paints dynamic labels and
            # green enabled states only when text or button state changes.
        e.after(350,refresh_mirrors)
    e.after_idle(refresh_mirrors)

    e._nexus_fixed_toolbar=toolbar
    e._nexus_quick_buttons=list(mirrors.values())
    e._nexus_system_mirrors=mirrors
    e._nexus_cockpit_columns=(sensor_column,control_column)
    e._nexus_status_tiles=stat_items
    e._nexus_route_panel=route_panel
    e._nexus_warhorn_actions={'hotkey':mirrors['hotkey'],
                             'broadcast':mirrors['broadcast']}
    e._nexus_original_route_row=route_row
    e._nexus_bottom_tabs=tabs
    e._nexus_bottom_show=show_tab
    e._nexus_bottom_state=current
    e._nexus_original_groups=dict(all_groups)
    e._epic_accordion_installed=True
