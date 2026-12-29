"""Scoped Flight Deck dialog styles; live_palette maps these source tokens."""
from tkinter import ttk
BG='#06111e';PANEL='#0e2335';INK='#e2f3fb';MUTED='#97bbd0';ACCENT='#39e5eb';EDGE='#1c5267';HOVER='#153449'
def prepare_dialog(w):
    w.configure(bg=BG)
    s=ttk.Style(w)
    # The Flight Deck page already selects clam for its themed scrollbar.
    # Do not change the process-wide theme here.
    for n in ('TFrame','TLabel','TCheckbutton','TButton','TCombobox','TSpinbox','Treeview','Treeview.Heading','Vertical.TScrollbar','Horizontal.TScrollbar'):
        name='FlightDeck.'+n
        opts={'background':PANEL,'foreground':INK}
        if n=='TFrame':opts={'background':BG}
        elif n=='TLabel':opts['background']=BG
        elif n=='TCheckbutton':opts.update(background=BG,indicatorcolor=PANEL)
        elif n=='Treeview':opts.update(fieldbackground=PANEL,bordercolor=EDGE,lightcolor=EDGE,darkcolor=EDGE,rowheight=25)
        elif n in ('TButton','Treeview.Heading'):opts.update(background=HOVER,bordercolor=EDGE,lightcolor=EDGE,darkcolor=EDGE)
        elif n in ('TCombobox','TSpinbox'):opts.update(fieldbackground=PANEL,arrowcolor=ACCENT,bordercolor=EDGE,insertcolor=ACCENT)
        elif 'Scrollbar' in n:opts={'background':HOVER,'troughcolor':BG,'arrowcolor':ACCENT,'bordercolor':EDGE}
        s.configure(name,**opts)
    s.map('FlightDeck.Treeview',background=[('selected',HOVER)],foreground=[('selected',INK)])
    for n in ('TButton','Treeview.Heading','TCheckbutton'):
        s.map('FlightDeck.'+n,background=[('active',HOVER),('pressed',EDGE)],foreground=[('disabled',MUTED),('!disabled',INK)])
    for n in ('TCombobox','TSpinbox'):
        s.map('FlightDeck.'+n,fieldbackground=[('readonly',PANEL),('disabled',PANEL),('!disabled',PANEL)],foreground=[('disabled',MUTED),('!disabled',INK)])
