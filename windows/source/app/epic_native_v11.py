"""Integrated-only layout patch; original Epic Arrival source is unchanged."""
from pathlib import Path
import epic_native as original
import types,sys
def create(parent,passive_test=False):
    # Use the existing native integration adapter, adding the responsive layout
    # to its in-memory source before construction.
    source=Path(original.__file__).read_text(encoding='utf-8-sig')
    needle="    mod=types.ModuleType('nexus_epic_impl')"
    assert source.count(needle)==1
    source=source.replace(needle,"    s=patch_layout(s)\n"+needle)
    before="    frame=mod.App(parent)"
    assert source.count(before)==1
    source=source.replace(before,"    mod.App._owner_timer_dial = owner_timer_dial\n"+before)
    ns={'__file__':original.__file__,'patch_layout':lambda s: patch_timer_dial(patch_layout(s)), 'owner_timer_dial':_owner_timer_dial}
    exec(compile(source,original.__file__,'exec'),ns)
    return ns['create'](parent,passive_test)
def patch_layout(s):
    start=s.index('        left = tk.Frame(row, bg=BG)')
    end=s.index('        viewer_frame = tk.Frame(left',start)
    replacement="""        # Both panes scroll separately; stack when the available width is narrow.
        left_host = tk.Frame(row, bg=BG)
        right = tk.Frame(row, bg=PANEL)
        main_scroll = tk.Scrollbar(left_host, orient='vertical', bg=PANEL_LIGHT)
        main_scroll.pack(side='right', fill='y')
        main_hscroll = tk.Scrollbar(left_host, orient='horizontal', bg=PANEL_LIGHT)
        main_hscroll.pack(side='bottom', fill='x')
        main_canvas = tk.Canvas(left_host, bg=BG, borderwidth=0, highlightthickness=0,
                                width=1, height=1, yscrollcommand=main_scroll.set, xscrollcommand=main_hscroll.set)
        main_canvas.pack(side='left', fill='both', expand=True)
        main_scroll.configure(command=main_canvas.yview)
        main_hscroll.configure(command=main_canvas.xview)
        left = tk.Frame(main_canvas, bg=BG)
        main_window = main_canvas.create_window((0,0), window=left, anchor='nw')
        sidebar_scroll = tk.Scrollbar(right, orient='vertical', bg=PANEL_LIGHT)
        sidebar_scroll.pack(side='right', fill='y')
        sidebar_canvas = tk.Canvas(right, bg=PANEL, borderwidth=0, highlightthickness=0,
                                   width=1, height=1, yscrollcommand=sidebar_scroll.set)
        sidebar_canvas.pack(side='left', fill='both', expand=True)
        sidebar_scroll.configure(command=sidebar_canvas.yview)
        sidebar_content = tk.Frame(sidebar_canvas, bg=PANEL)
        sidebar_window = sidebar_canvas.create_window((0,0), window=sidebar_content, anchor='nw')
        def main_region(_e=None):
            main_canvas.configure(scrollregion=main_canvas.bbox('all'))
        left.bind('<Configure>',main_region)
        main_canvas.bind('<Configure>',lambda e: main_canvas.itemconfigure(main_window,width=max(620,e.width)))
        sidebar_content.bind('<Configure>',lambda _e: sidebar_canvas.configure(scrollregion=sidebar_canvas.bbox('all')))
        sidebar_canvas.bind('<Configure>',lambda e: sidebar_canvas.itemconfigure(sidebar_window,width=e.width))
        self._main_scroll_canvas=main_canvas
        self._sidebar_scroll_canvas=sidebar_canvas
        self._responsive_row=row
        self._layout_mode=None
        def layout(_e=None):
            mode='stacked' if row.winfo_width()<980 else 'wide'
            if mode==self._layout_mode: return
            self._layout_mode=mode
            left_host.grid_forget(); right.grid_forget()
            for i in (0,1):
                row.grid_rowconfigure(i,weight=0,minsize=0)
                row.grid_columnconfigure(i,weight=0,minsize=0)
            row.grid_rowconfigure(0,weight=1)
            row.grid_columnconfigure(0,weight=1)
            if mode=='wide':
                row.grid_columnconfigure(1,minsize=333)
                left_host.grid(row=0,column=0,sticky='nsew',padx=(0,10))
                right.grid(row=0,column=1,sticky='nsew')
                right.grid_propagate(False)
            else:
                right.grid_propagate(True)
                row.grid_rowconfigure(1,weight=1)
                left_host.grid(row=0,column=0,sticky='nsew',pady=(0,6))
                right.grid(row=1,column=0,sticky='nsew')
        row.bind('<Configure>',layout)
        layout()
        self._sidebar(sidebar_content)

"""
    s=s[:start]+replacement+s[end:]
    marker='        bottom = tk.Frame(shell, bg=BG)'
    assert s.count(marker)==1
    wheel="""        # Local wheel bindings, no bind_all: never scroll a hidden page or other module.
        def bind_wheel_tree(widget,canvas):
            if not isinstance(widget,(tk.Text,tk.Scale,ttk.Combobox,tk.Entry)):
                def wheel(event):
                    if event.delta:
                        canvas.yview_scroll(-int(event.delta/120) or (-1 if event.delta>0 else 1),'units')
                    return 'break'
                widget.bind('<MouseWheel>',wheel,add='+')
            for child in widget.winfo_children():
                bind_wheel_tree(child,canvas)
        bind_wheel_tree(left_host,main_canvas)
        bind_wheel_tree(right,sidebar_canvas)
        # Hidden estimate widgets already exist and are included in the bindings.
        self._main_scroll_canvas.yview_moveto(0)

"""
    s=s.replace(marker,wheel+marker,1)
    # The countdown and three HUD status tiles remain outside the scrollable row.
    anchor="        row.pack(fill='both', expand=True)"
    assert s.count(anchor)==1
    s=s.replace(anchor,anchor+"\n        fixed_header = tk.Frame(shell, bg=BG)\n        fixed_header.pack(fill='x', before=row)\n        self._nexus_fixed_header = fixed_header",1)
    assert s.count('viewer_frame = tk.Frame(left,')==1
    assert s.count('stats = tk.Frame(left,')==1
    s=s.replace('viewer_frame = tk.Frame(left,','viewer_frame = tk.Frame(fixed_header,',1)
    s=s.replace('stats = tk.Frame(left,','stats = tk.Frame(fixed_header,',1)
    # Adaptive PRESENTATION of the radar (140-210 px depending on window).
    # ETA and soundtrack timing calculations remain untouched.
    tweaks={
        'max(600,c.winfo_width()), max(290,c.winfo_height())':
            'max(340,c.winfo_width()), max(140,c.winfo_height())',
        'cx,cy = w*.50, h*.51':
            'cx,cy = w*.50, h*.51\n        orbit_scale=min(1.0,h/310.0)',
        'for i,r in enumerate((89,110,136)):':
            'for i,r0 in enumerate((89,110,136)):\n            r=r0*orbit_scale',
        'for j,r in enumerate((99,122)):':
            'for j,r0 in enumerate((99,122)):\n            r=r0*orbit_scale',
        'rr=129': 'rr=129*orbit_scale',
        'cx-155,cy,cx+155,cy':
            'cx-155*orbit_scale,cy,cx+155*orbit_scale,cy',
        'cx,cy-154,cx,cy+154':
            'cx,cy-154*orbit_scale,cx,cy+154*orbit_scale',
        "cx,38,text='EPIC ARRIVAL  /  QUANTUM SYNC'":
            "cx,(30 if h<170 else 50 if w<620 else 38),text='EPIC ARRIVAL  /  QUANTUM SYNC'",
        "c.create_text(19,20,anchor='nw',text='HUD SENSOR ARRAY  //  PASSIVE'":
            "c.create_text(19,5 if w<620 else 20,anchor='nw',text='HUD SENSOR ARRAY  //  PASSIVE'",
        'cx,cy-42,text=label': 'cx,cy-42*orbit_scale,text=label',
        'cx,cy+49,text=desc': 'cx,cy+49*orbit_scale,text=desc',
    }
    for before,after in tweaks.items():
        if s.count(before)!=1:
            raise RuntimeError('Epic compact radar layout marker missing: '+before)
        s=s.replace(before,after,1)
    return s



def patch_timer_dial(s):
    """Owner-only presentation. Leave the native ETA and audio path intact."""
    def splice(start, end, replacement):
        nonlocal s
        a=s.index(start,s.index('    def _animate(self):'))
        b=s.index(end,a)
        s=s[:a]+replacement+s[b:]

    splice("        w, h =", "        age = ", """        if not c.winfo_ismapped():
            self.after(150, self._animate)
            return
        w,h=c.winfo_width(),c.winfo_height()
        locked=self._running and self._locked
        active=self._running
        color=GOLD if self._state == 'MUSIC PLAYING' else (GREEN if locked else CYAN)
""")
    splice("        c.create_text(cx,cy-42", "        status_text =", """        _owner_timer_dial(self,c,w,h,seconds,trip_start,label,desc)
""")
    # Refresh native status widgets at the original cadence; give only the dial 30 fps.
    splice('        status_text =', '        self.after(100, self._animate)', '''        now = time.monotonic()
        if now >= getattr(self, '_owner_readout_at', 0):
            self._owner_readout_at = now + .1
            self._pill.config(text=chr(9679)+'  '+self._state, fg=color)
            distance, speed, hud = self.owner_display_readouts(age)
            self._stat_widgets['DESTINATION DISTANCE'].config(text=distance)
            self._stat_widgets['QUANTUM SPEED'].config(text=speed)
            self._stat_widgets['HUD TRACKING'].config(text=hud,fg=GREEN if locked else (CYAN if active else MUTED))
''')
    k=s.index('    def _animate(self):')
    s=s[:k]+s[k:].replace('        self.after(100, self._animate)','        self.after(28, self._animate)',1)
    # Share the unchanged display-only calculation with Command Center.
    at=s.index('        age = ',s.index('    def _animate(self):'))
    end=s.index('        self._owner_timer_dial',at) if '        self._owner_timer_dial' in s[at:] else s.index('        _owner_timer_dial',at)
    math_block=s[at:end]
    replacement='        seconds,trip_start,label,desc,age = self.owner_display_eta()\n'
    s=s[:at]+replacement+s[end:]
    insert=s.index('    def _animate(self):')
    getter=('    def owner_display_eta(self):\n'+math_block+
            '        return seconds,trip_start,label,desc,age\n\n')
    getter += '''    def owner_display_readouts(self,age):
        return (
            readable_distance(self._current_distance) if age<7 else '--',
            f'{self._current_speed:,.0f} km/s' if self._current_speed and age<7 else '--',
            'LOCKED' if self._running and self._locked and age<7 else
            ('SCANNING' if self._running else 'OFFLINE'),
        )

'''
    s=s[:insert]+getter+s[insert:]
    # This injected import belongs to the embedded source, not the standalone app.
    # Call a bound drawing method so the embedded module needs no extra dependencies.
    s=s.replace("_owner_timer_dial(self,c,w,h,seconds,trip_start,label,desc)",
                "self._owner_timer_dial(c,w,h,seconds,trip_start,label,desc)",1)
    return s

def _owner_timer_dial(self,c,w,h,seconds,trip_start,label,desc):
    import math,time
    now=time.monotonic()
    cx,cy=w/2,h/2
    r=max(16,min((h-16)*.47,(w-16)*.46,137))
    accent='#64d9ff'
    idle=not self._running or self._state=='READY' or (
        trip_start is None and seconds is None and self._state in ('STANDBY','MONITORING','SEARCHING HUD'))
    positive=seconds is not None and math.isfinite(seconds) and seconds>0
    visual='quiet'
    amount=0
    if idle:
        self._owner_dial_first=None
        label='STANDBY'
        desc='AWAITING QUANTUM' if self._state!='ERROR' else 'SCANNER ERROR'
        if self._state=='ERROR':
            label='OFFLINE'
        else:
            visual='standby'
            amount=int((now%4.8)/4.8*144)%144
    elif positive:
        if getattr(self,'_owner_dial_first',None) is None:
            self._owner_dial_first=now
        anchor=trip_start if trip_start is not None else self._owner_dial_first
        frac=max(0,min(1,seconds/max(seconds,seconds+max(0,now-anchor))))
        accent='#ffbd68' if seconds<=3 else '#64d9ff'
        visual='final' if seconds<=3 else 'progress'
        amount=max(.25,round(frac*1440)/4)
        label='IN QUANTUM'
    elif label=='AWAITING ARRIVAL':
        visual='awaiting'
        accent='#ffbd68'
        desc='WAITING FOR HUD'
    from PIL import ImageTk
    try:
        from live_palette import active as palette
    except ImportError:
        palette=None
    shape=(w,h,palette)
    if getattr(c,'_owner_dial_shape',None)!=shape or not c.find_withtag('owner-dial'):
        c.delete('all')
        c.create_image(cx,cy,tags='owner-dial')
        c.create_text(cx,cy-r*.43,font=('Consolas',-max(8,min(13,int(r*.13))),'bold'),tags='owner-phase')
        c.create_text(cx,cy,tags='owner-digits')
        c.create_text(cx,cy+r*.47,font=('Consolas',-max(8,min(12,int(r*.105)))),tags='owner-detail')
        c._owner_dial_shape=shape
        c._owner_dial_key=None
        c._owner_dial_text=None
    key=(round(r),visual,amount,palette)
    if c._owner_dial_key!=key:
        photo=ImageTk.PhotoImage(_owner_dial_bitmap(*key),master=c)
        c.itemconfigure('owner-dial',image=photo,tags=('owner-dial','owner-'+visual))
        c._owner_dial_photo=photo
        c._owner_dial_key=key
    digits=f'{int(seconds)//60:02d}:{int(seconds)%60:02d}' if positive else '--:--'
    font_size=max(15,min(49,int(r*.43)))
    # Negative sizes use pixel units, keeping text within the ring at high DPI.
    font_size=min(font_size,max(10,int(r*2.25/len(digits))))
    if positive:
        desc='EST. TIME REMAINING' if len(desc)>27 else desc
    bottom=desc if r>=79 else ('EST. REMAINING' if positive else ('AWAITING QUANTUM' if idle and label=='STANDBY' else ''))
    text=(label,digits,font_size,bottom,accent if positive else '#9cbbd0')
    if c._owner_dial_text!=text:
        c.itemconfigure('owner-phase',text=label,fill=text[-1])
        c.itemconfigure('owner-digits',text=digits,fill='#edf8ff',font=('Consolas',-font_size,'bold'))
        c.itemconfigure('owner-detail',text=bottom,fill='#9cbbd0')
        c._owner_dial_text=text


from functools import lru_cache as _dial_cache

@_dial_cache(maxsize=32)
def _owner_dial_layer(r,visual,amount,palette):
    """Render the small ring tile at 3x, then downsample its edges."""
    import math
    from PIL import Image,ImageDraw
    from theme_engine import color as themed
    s=3 if visual=='base' else 2
    center=r+9
    size=center*2+1
    im=Image.new('RGBA',(size*s,size*s))
    d=ImageDraw.Draw(im)
    def shade(value):
        return themed(value,palette) if palette else value
    def b(rr):
        return tuple(round(n*s) for n in (center-rr,center-rr,center+rr,center+rr))
    def coord(rr,a):
        a=math.radians(a)
        return center+rr*math.cos(a),center-rr*math.sin(a)
    def arc(rr,a,span,pen,width):
        start=(-a-span)%360
        d.arc(b(rr),start=start,end=start+span,fill=shade(pen),width=max(1,round(width*s)))
    def dot(rr,a,pen,p):
        x,y=coord(rr,a)
        d.ellipse(tuple(round(n*s) for n in (x-p,y-p,x+p,y+p)),fill=shade(pen))
    rr=r*.917
    if visual=='base':
        for f,col,width in ((1,'#2b4862',1),(.917,'#233e52',max(2,r*.028)),(.73,'#1c3447',1)):
            d.ellipse(b(r*f),outline=shade(col),width=max(1,round(width*s)))
        for a in range(0,360,6):
            p=(*coord(r+2,a),*coord(r+(8 if a%30==0 else 4),a))
            d.line(tuple(round(n*s) for n in p),fill=shade('#608299' if a%30==0 else '#355268'),width=s)
    if visual=='standby':
        a=90-amount*360/144
        for j,col in enumerate(('#7ee3ff','#62b5d1','#4089ab','#305675')):
            arc(rr,a+j*12,13,col,max(1.8,r*.027))
        dot(rr,a,'#d5faff',max(1.9,r*.021))
    elif visual in ('progress','final'):
        amber=visual=='final'
        span=min(359.7,amount)
        a=90-span
        arc(rr,a,span,'#ffbd68' if amber else '#64d9ff',max(2.5,r*.032))
        bright='#fff2d7' if amber else '#e2f8ff'
        arc(rr,a,min(5,span),bright,max(2.8,r*.036))
        dot(rr,a,bright,max(1.9,r*.022))
    elif visual=='awaiting':
        arc(rr,84,12,'#ffbd68',max(3,r*.044))
    return im.resize((size,size),Image.Resampling.LANCZOS)


def _owner_dial_bitmap(r,visual,amount,palette):
    from PIL import Image
    base=_owner_dial_layer(r,'base',0,palette)
    if visual=='quiet':
        return base
    return Image.alpha_composite(base,_owner_dial_layer(r,visual,amount,palette))
