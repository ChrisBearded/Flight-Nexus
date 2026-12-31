"""Tester release: existing navigation footer and offline release notes."""
import tkinter as tk
from pathlib import Path
import webbrowser
from tkinter import ttk
import dashboard as base
from flightdeck_setup_nexus_v62 import SetupNexus as Previous

PAGE = 'Updates & Hotfixes'
TOOLS = 'Tools'

class SetupNexus(Previous):
    def __init__(self, root, modules, setup, **kw):
        super().__init__(root, modules, setup, **kw)
        settings = self.nav['Settings']
        opts = dict(next(info for w, info in self.nav_items if w is settings))
        button = self.button(self.nav_side, PAGE, lambda: self.show(PAGE), nav=True)
        button.configure(font=('Segoe UI',10,'bold'))
        self.nav[PAGE] = button
        self.pages[PAGE] = tk.Frame(self.outer,bg=base.BG)
        separator = tk.Frame(self.nav_side,bg=base.EDGE,height=1)
        old = [(w,dict(info)) for w,info in self.nav_items if w is not settings]
        # Reserve footer space first. Existing footer stays at its original bottom edge.
        bottom = [(w,info) for w,info in old if info.get('side')=='bottom']
        top = [(w,info) for w,info in old if info.get('side')!='bottom']
        footer = dict(opts,side='bottom')
        self.nav_items = bottom+[(settings,dict(footer)),(button,dict(footer)),
            (separator,{'side':'bottom','fill':'x','padx':(10,26),'pady':(6,3)})]+top
        tool_button = self.button(self.nav_side, TOOLS, lambda: self.show(TOOLS), nav=True)
        self.nav[TOOLS] = tool_button
        self.pages[TOOLS] = tk.Frame(self.outer,bg=base.BG)
        self.nav_items.append((tool_button, dict(opts,side='top')))
        self.apply_nav(self.nav_compact)

        self._footer_original = [(w,dict(info),w.cget('font') if 'font' in w.keys() else None,
                                  w.cget('pady') if 'pady' in w.keys() else None) for w,info in self.nav_items]
        self._footer_short = None
        self.nav_side.bind('<Configure>',self._fit_footer,add='+')
        self.root.after_idle(self._fit_footer)

    def _fit_footer(self,event=None):
        if self.closing:return
        h=self.nav_side.winfo_height()
        if h<100:return
        short=h<700
        if short==self._footer_short:return
        self._footer_short=short
        items=[]
        top_label=0
        for w,info,font,pady in self._footer_original:
            opts=dict(info)
            if font is not None:w.configure(font=font)
            if pady is not None:w.configure(pady=pady)
            if short:
                if w in self.nav.values():
                    w.configure(font=('Segoe UI',10,'bold'),pady=3)
                    opts['pady']=1
                elif w.winfo_class()=='Label':
                    if opts.get('side')=='bottom':
                        w.configure(font=('Segoe UI',8,'bold'))
                        opts['pady']=5
                    else:
                        sizes=(17,12,8)
                        w.configure(font=('Segoe UI',sizes[min(top_label,2)],'bold' if top_label<2 else 'normal'))
                        opts['pady']=(8,0) if top_label==0 else ((0,8) if top_label==2 else 0)
                        top_label+=1
                else:opts['pady']=(3,2)
            items.append((w,opts))
        self.nav_items=items
        self.apply_nav(self.nav_compact)
 

    def show(self,page,quiet=False):
        if page not in (PAGE,TOOLS):
            return super().show(page,quiet)
        if self.closing:return
        if self._command_center is not None:self._command_center.unmount()
        if self.overview_job:
            self.root.after_cancel(self.overview_job);self.overview_job=None
        old=self.active
        if old and old in self.pages and old!=page:self.pages[old].pack_forget()
        self.body=self.pages[page];self.body.pack(fill='both',expand=True)
        self.active=page
        for name,button in self.nav.items():
            button.configure(bg=base.HOVER if name==page else base.SIDE,fg=base.CYAN if name==page else base.TEXT)
        if not quiet:self.sound.play('click')
        if not self.body.winfo_children():
            if page==TOOLS:self.build_tools()
            else:self.build_release_history()
        self.position_deck_dot()

    def build_tools(self):
        self.label(self.body,'TOOLS',25,base.CYAN,True).pack(anchor='w')
        self.label(self.body,'Star Citizen companions',10,base.MUTED).pack(anchor='w',pady=(2,12))
        cargo=(Path(__file__).resolve().parent/'assets'/'nexus-cargo-organizer.html').as_uri()
        links=(('Nexus Hangar','https://nexus-hangar-guest.fabledhaven2048.chatgpt.site/'),('Nexus Beacon','https://nexus-beacon.fabledhaven2048.chatgpt.site/'),('Nexus Cargo Organizer',cargo))
        for name, url in links:
            row=tk.Frame(self.body,bg=base.PANEL,highlightbackground=base.EDGE,highlightthickness=1)
            row.pack(fill='x',pady=(0,8))
            self.label(row,name,13,base.TEXT,True).pack(side='left',padx=12,pady=10)
            self.button(row,'Open',lambda target=url:webbrowser.open_new(target)).pack(side='right',padx=8,pady=6)

    def build_release_history(self):
        self.label(self.body,'UPDATES & HOTFIXES',25,base.CYAN,True).pack(anchor='w')
        self.label(self.body,'RELEASE HISTORY  /  OFFLINE NOTES',10,base.MUTED).pack(anchor='w',pady=(2,12))
        self.label(self.body,'Installed base: '+base.VERSION,11,base.TEXT,True).pack(anchor='w',pady=(0,8))
        box=tk.Frame(self.body,bg=base.PANEL,highlightbackground=base.EDGE,highlightthickness=1)
        box.pack(fill='both',expand=True)
        scroll=ttk.Scrollbar(box,orient='vertical')
        from nexus_scroll_theme import apply_scrollbar_theme
        apply_scrollbar_theme(self.root,box)
        scroll.pack(side='right',fill='y')
        notes=tk.Text(box,wrap='word',bg=base.PANEL,fg=base.TEXT,relief='flat',bd=0,padx=16,pady=12,
                      font=('Segoe UI',11),yscrollcommand=scroll.set,takefocus=True)
        notes.pack(side='left',fill='both',expand=True);scroll.configure(command=notes.yview)
        notes.tag_configure('title',font=('Segoe UI',16,'bold'),foreground=base.CYAN,spacing1=8,spacing3=6)
        notes.tag_configure('category',font=('Segoe UI',11,'bold'),foreground=base.CYAN,spacing1=10,spacing3=3)
        def line(text,tag=None):
            notes.insert('end',text+'\n',tag or ())
        line('0.28.3 | Local connection reliability','title')
        line('Stable firewall identity across updates and local-only first-run consent; Windows network profiles are unchanged.')
        line('0.28.2 | Paired Flight Deck update','title')
        line('Cargo Organizer: combined 2D and 3D grids for the Ironclad, Ironclad Assault and Polaris.')
        line('Beta 43 | Cargo, Flight Assistant and Flight Deck','title')
        line('Flight Assistant: updated navigation tab, Skyline search, routing and reply pacing.')
        line('Tools: Nexus Hangar, Nexus Beacon and standalone Cargo Organizer.')
        line('Flight Deck: Cargo Auto-organize, Emma and Onyx holograms, vehicle/FPS vitals and optional AFK reminder.')
        line('Connection repair and global Refresh improvements. Update Windows first, then Flight Deck; keep existing pairing.')
        line('Beta 40 | Windows cockpit polish','title')
        line('Private Windows tester update. Flight Deck is unchanged.')
        line('Epic Arrival: sharper timer dial, with a larger countdown inside the ring in portrait Command Center.')
        line('Voice Command: animated microphone and Ship AI reply portraits. In Command Center, Last heard clears after four seconds.')
        line('Head Tracker: 3D orientation sphere, compass marks, and live yaw and pitch meters. Camera and settings panels resize as needed.')
        line('After updating, check your existing audio, voice commands, tracker profile and Flight Deck pairing. No tablet update is required.')
        line('Beta 39 | Automatic manufacturer themes','title')
        line('Windows palette follows supported ship telemetry and returns to the saved palette when on foot.')
        line('Beta 38 | Read-only ship telemetry','title')
        line('Established the ship-status feed used by Flight Deck indicators.')
        line('Beta 37 | Private QA candidate','title')
        line('Flight Deck Keybind Manager, Mining, Salvage, Shields and independent tablet-update authorization. Test only; service rollout not yet approved.')
        line('Beta 36 | December 6, 2026','title')
        line('Notes-only follow-up: full Beta 35 tester instructions added. No functional changes.')
        line('Beta 35 | December 6, 2026','title')
        line('Private tester update.')
        line('NEW FEATURES','category')
        line('• Flight Deck installation QR opens the Android download page.')
        line('• Updates & Hotfixes provides in-app release notes.')
        line('IMPROVEMENTS','category')
        line('• Settings and Updates & Hotfixes moved to the bottom of the existing sidebar.')
        line('• Flight Deck download page uses the metallic cockpit-inspired design.')
        line('BUG FIXES','category')
        line('• Scrollbar follows the active manufacturer palette.')
        line('KNOWN ISSUES / TESTING','category')
        line('• Clean Android installation and tester pairing still require validation.')
        line('• Android may display its normal APK installation warning.')
        line('• Custom keybinding configuration is not included.')
        line('BETA 35 TESTER INSTRUCTIONS','category')
        line("Hey everyone, Beta 35 is now available through your usual Flight Nexus updater. What's new? Flight Deck install via QR code, redesigned Android download page, and the new Updates & Hotfixes section. Settings and Updates & Hotfixes moved to the bottom of the sidebar, and scrollbars match the manufacturer colour palette. Please update to Beta 35, check your settings, soundtracks, voice commands and Head Tracker profiles are preserved, open Flight Deck inside Nexus, generate a QR code, scan it with your Android phone or tablet, install, pair, then test buttons, navigation, responsiveness and colour sync. If anything breaks or feels off, send device model and screenshots. No private QR codes or credentials. Keybind customisation comes later. Thanks for helping us get ready for public release. Flight Nexus, powered by Serenity.")
        line('Beta 34 | Flight Deck Integration','title')
        line('Previous private tester release.')
        notes.configure(state='disabled')
