"""Flight Nexus appearance preferences; no flight-engine dependencies."""
import colorsys, json, os
from pathlib import Path
PALETTES={
 'Flight Nexus (Default)':('#06111e','#0e2335','#39e5eb','#1c5267'),
 'Drake Interplanetary':('#17130e','#302219','#ff9b36','#79502b'),
 'RSI':('#091225','#132947','#64baff','#345e96'),
 'Aegis Dynamics':('#0b191b','#163134','#79dcd9','#35676a'),
 'Anvil Aerospace':('#111910','#243320','#9bdc81','#4e7141'),
 'Origin Jumpworks':('#f6f8fa','#ffffff','#416f8f','#c5d1d9'),
 'Argo Astronautics':('#1a0d0b','#301916','#df562b','#884029'),
 'Crusader Industries':('#12162b','#242c4c','#99afff','#4b5990'),
 'Gatac Manufacture':('#1c1029','#35214c','#d493ff','#69478b'),
 'Banu':('#180f24','#332044','#d6a1ff','#72538c'),
 'MISC':('#18201e','#293831','#b8d7ae','#536d50'),
 'Kruger Intergalactic':('#101418','#202830','#bbd6e8','#566675'),
 "Grey's Market":('#141911','#252e1c','#b4c47a','#56643a'),
}
DEFAULT=next(iter(PALETTES))
def preference():
    return Path(os.environ['FLIGHT_NEXUS_DATA_DIR'])/'nexus_appearance.json'
_active=None
def selected():
    if _active is not None:return _active
    try: name=json.loads(preference().read_text(encoding='utf-8'))['theme']
    except (OSError,ValueError,KeyError,TypeError): return DEFAULT
    return name if name in PALETTES else DEFAULT
def save(name):
    if name not in PALETTES: raise ValueError('Unknown theme')
    p=preference();p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps({'theme':name},indent=2),encoding='utf-8');tmp.replace(p)
def rgb(h):return tuple(int(h[i:i+2],16) for i in (1,3,5))
def hexrgb(rgb):return '#'+''.join(f'{max(0,min(255,round(x))):02x}' for x in rgb)
def color(value,name):
    if name==DEFAULT:return value
    if name=='Origin Jumpworks':
        # Origin's light UI requires explicit accessible text tones; simply
        # changing background tokens would leave white text unreadable.
        origin_tokens = {
            '#06111e':'#f6f8fa',  # pearl canvas
            '#071827':'#edf2f5',  # silver sidebar
            '#0e2335':'#ffffff',  # porcelain cards
            '#153449':'#e3edf3',  # hover and input surfaces
            '#39e5eb':'#416f8f',  # restrained ice-blue control accent
            '#e2f3fb':'#23394b',  # legible navy primary text
            '#97bbd0':'#556d7f',  # slate secondary text
            '#1c5267':'#c5d1d9',  # platinum borders
            '#76dceb':'#416f8f',  # scrollbar thumb
            '#a6eff7':'#2c6184',  # scrollbar hover
            '#0b2232':'#e7edf1',  # scrollbar channel
            '#e6f7ff':'#23394b',  # banner text fallback
            '#8bbcd3':'#556d7f',  # banner subtext fallback
            '#edf3f6':'#23394b',  # standard Tk text
            '#ffffff':'#23394b',  # control text (not approved images)
        }
        known = origin_tokens.get(value.lower())
        if known is not None:
            return known
        # Keep success, warning, and error colors semantically distinct.
        return value
    bg,panel,accent,edge=PALETTES[name]
    v=value.lower()
    exact={'#06111e':bg,'#0e2335':panel,'#39e5eb':accent,'#1c5267':edge}
    if v in exact:return exact[v]
    h,l,s=colorsys.rgb_to_hls(*(c/255 for c in rgb(v)))
    # Keep all functional greens, amber and red, and neutral whites.
    if s<.10 or not .475<=h<=.76:return value
    ah,al,asat=colorsys.rgb_to_hls(*(c/255 for c in rgb(accent)))
    bh,bl,bs=colorsys.rgb_to_hls(*(c/255 for c in rgb(bg)))
    if l<.27:
        nh=bh;ns=min(.8,max(.08,bs*.70+s*.20));nl=max(.025,l+(bl-.071)*.55)
    else:
        nh=ah;ns=min(1,max(.08,s*(.45+.55*asat)))
        nl=min(.95,l+(al-.57)*min(1,s*1.25))
    return hexrgb([c*255 for c in colorsys.hls_to_rgb(nh,nl,ns)])
def themed_rgb(values):
    return rgb(color(hexrgb(values),selected()))
def artwork(image):
    if selected()==DEFAULT:return image
    from PIL import ImageOps
    bg,panel,accent,edge=PALETTES[selected()]
    return ImageOps.colorize(ImageOps.grayscale(image),black=bg,mid=accent,white='#f5f7fa',midpoint=180)
def style_native(root):
    if selected()==DEFAULT:return
    from tkinter import ttk
    bg,panel,accent,edge=PALETTES[selected()]
    root.option_add('*TCombobox*Listbox.background',panel)
    root.option_add('*TCombobox*Listbox.foreground','#edf3f6')
    root.option_add('*TCombobox*Listbox.selectBackground',edge)
    root.option_add('*TCombobox*Listbox.selectForeground','#ffffff')
    st=ttk.Style(root)
    for k in ('TFrame','TLabel','TCheckbutton','TRadiobutton','TButton','TLabelframe','TLabelframe.Label'):
        st.configure(k,background=panel,foreground='#edf3f6')
    for k in ('TEntry','TCombobox','TSpinbox'):
        st.configure(k,fieldbackground=panel,background=edge,foreground='#edf3f6',arrowcolor=accent,insertcolor=accent)
        st.map(k,fieldbackground=[('readonly',panel)],foreground=[('readonly','#edf3f6')])
    st.configure('TNotebook',background=bg);st.configure('TNotebook.Tab',background=panel,foreground='#edf3f6')
    st.map('TNotebook.Tab',background=[('selected',edge)],foreground=[('selected',accent)])
def attach(app):
    import tkinter as tk
    from tkinter import ttk,messagebox
    import dashboard as base
    parent=app.body
    if getattr(app,'_appearance_card',None) and app._appearance_card.winfo_exists():return
    card=tk.Frame(parent,bg=base.PANEL,highlightbackground=base.EDGE,highlightthickness=1,padx=12,pady=9)
    app._appearance_card=card
    siblings=parent.pack_slaves()
    opts={'fill':'x','pady':5}
    if len(siblings)>2:opts['before']=siblings[2]
    card.pack(**opts)
    app.label(card,'INTERFACE APPEARANCE',13,base.CYAN,True).pack(anchor='w')
    # The only appearance selector doubles as the on-foot return theme.
    # During automatic detection, keep showing the chosen base rather than
    # replacing its value with each detected manufacturer's appearance.
    from auto_cockpit_theme import settings as auto_settings
    ctl=getattr(app,'_auto_theme',None)
    config=auto_settings()
    choice=(ctl.base_theme if ctl and ctl.enabled else
            config['base_theme'] if config['enabled'] else selected())
    var=tk.StringVar(master=card,value=choice)
    row=tk.Frame(card,bg=base.PANEL);row.pack(fill='x',pady=(5,2))
    # Clam is already installed by the shared scrollbar theme.
    # Use source palette tokens so live_palette can repaint without double tinting.
    style=ttk.Style(card)
    style.configure('Nexus.Appearance.TCombobox',fieldbackground=base.PANEL,background=base.HOVER,
                    foreground=base.TEXT,arrowcolor=base.CYAN,bordercolor=base.EDGE,
                    lightcolor=base.EDGE,darkcolor=base.EDGE,padding=5)
    style.map('Nexus.Appearance.TCombobox',fieldbackground=[('readonly',base.PANEL)],
              foreground=[('readonly',base.TEXT)],background=[('active',base.HOVER)],
              selectbackground=[('readonly',base.PANEL)],selectforeground=[('readonly',base.TEXT)])
    combo=ttk.Combobox(row,values=list(PALETTES),textvariable=var,state='readonly',width=26,
                       style='Nexus.Appearance.TCombobox')
    app._appearance_combo=combo
    def dropdown_colors():
        from live_palette import paint
        popup=combo.tk.call('ttk::combobox::PopdownWindow',combo._w)
        combo.tk.call(popup+'.f.l','configure','-background',paint(base.PANEL),
                      '-foreground',paint(base.TEXT),'-selectbackground',paint(base.HOVER),
                      '-selectforeground',paint(base.CYAN),'-highlightbackground',paint(base.EDGE),
                      '-highlightcolor',paint(base.CYAN),'-borderwidth',0)
    def open_dropdown():
        app.sound.play('click')
        dropdown_colors()
    combo.configure(postcommand=open_dropdown)
    combo._theme_render=dropdown_colors
    dropdown_colors()
    combo.pack(side='left',fill='x',expand=True)
    swatches=tk.Frame(card,bg=base.PANEL);swatches.pack(fill='x',pady=4)
    def preview(event=None):
        for w in swatches.winfo_children():w.destroy()
        for c in PALETTES[var.get()]:
            from live_palette import swatch
            swatch(swatches,c).pack(side='left',padx=(0,4))
    def apply():
        from live_palette import switch
        try:
            ctl=getattr(app,'_auto_theme',None)
            if ctl:ctl.set_base(var.get())
            # Keep detection enabled while changing the home/on-foot choice.
            # A confirmed cockpit detection remains active until the next
            # detection; otherwise show the chosen appearance immediately.
            if getattr(ctl,'manual_override',False) or not (ctl and ctl.enabled and ctl.last_mode not in (None,'On foot')):
                switch(app.root,var.get())
            status.set('Active: '+selected())
        except Exception as exc:
            status.set('Appearance not changed')
            messagebox.showerror('Appearance',str(exc),parent=app.root)
    status=tk.StringVar(master=card,value='Active: '+selected())
    app._theme_choice=var
    app._theme_apply=apply
    app.button(row,'APPLY',apply).pack(side='right',padx=(6,0))
    app.button(card,'RESTORE DEFAULT',lambda:(var.set(DEFAULT),preview(),apply())).pack(anchor='w',pady=2)
    tk.Label(card,textvariable=status,bg=base.PANEL,fg=base.MUTED,font=('Segoe UI',9),anchor='w').pack(fill='x')
    app.label(card,'Your saved palette. Automatic theme can temporarily use ship colors.',9,base.MUTED,wraplength=420,justify='left').pack(anchor='w')
    def chosen(event=None):
        app.sound.play('click')
        preview()
    combo.bind('<<ComboboxSelected>>',chosen);preview()
    app._theme_preview=preview
    app._theme_active_status=status
    from auto_cockpit_theme import attach as attach_auto
    attach_auto(app,card)
