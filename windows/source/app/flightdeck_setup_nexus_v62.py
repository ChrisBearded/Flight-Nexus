"""Dedicated Flight Deck navigation, isolated QA; V57 networking unchanged."""

import tkinter as tk

from tkinter import messagebox

import threading,queue,os,time,subprocess

import command_center_app as current

import dashboard as base
from nexus_workspace_refresh import WorkspaceRefresh

def confirm_flightdeck_permission(root,remote=False):

    """Explicit, local user consent. Never changes firewall policy itself."""

    result=[False]

    window=tk.Toplevel(root)

    window.title('Flight Nexus | Secure connection')

    window.transient(root)

    window.configure(bg=base.BG)

    window.resizable(False,False)

    panel=tk.Frame(window,bg=base.PANEL,padx=22,pady=18)

    panel.pack(fill='both',expand=True,padx=12,pady=12)

    def label(text,color,size=10,bold=False,pady=(0,8)):

        w=tk.Label(panel,text=text,bg=base.PANEL,fg=color,

                   font=('Segoe UI',size,'bold' if bold else 'normal'),

                   justify='left',anchor='w',wraplength=420)

        w.pack(fill='x',pady=pady)

        return w

    label('FLIGHT DECK MFD  /  DEVICE ACCESS',base.CYAN,10,True)

    label('Enable secure connection',base.TEXT,18,True)

    label('Allow Flight Nexus to communicate with your Flight Deck on a trusted local network.',base.TEXT)

    for text in (

        'Encrypted communication and secure device pairing.',

        'A scoped Windows Firewall rule for the companion, local network and required port.',

        'Windows Firewall stays enabled; the network profile is unchanged.',

        'Game commands are limited to approved manual controls while Star Citizen is in focus.'

    ):

        label('  -  '+text,base.TEXT,10,False,(0,6))

    if remote:

        label('Optional Tailscale route: display-only, with its own scoped permission.',base.MUTED)

    label('Only approve on a trusted home network, even if Windows labels it Public. Do not enable on hotel, airport or other untrusted Wi-Fi.',base.TEXT,10,True,(6,8))

    label('Windows may ask for administrator approval. Existing device pairing will be retained. If no device is paired, a secure pairing QR will open after the connection is verified.',base.MUTED)

    buttons=tk.Frame(panel,bg=base.PANEL);buttons.pack(fill='x',pady=(6,0))

    def finish(approved=False):

        result[0]=bool(approved)

        window.destroy()

    cancel=tk.Button(buttons,text='Not now',command=finish,bg=base.BG,fg=base.TEXT,

                     activebackground=base.HOVER,activeforeground=base.TEXT,relief='flat',padx=14,pady=7)

    cancel.pack(side='left')

    # Use the current theme's hover color plus text, not a hard-coded light accent.

    allow=tk.Button(buttons,text='Enable & Connect',command=lambda:finish(True),

                    bg=base.HOVER,fg=base.TEXT,activebackground=base.PANEL,

                    activeforeground=base.TEXT,relief='flat',padx=16,pady=7)

    allow.pack(side='right')

    window.protocol('WM_DELETE_WINDOW',finish)

    window.bind('<Escape>',lambda e:finish())

    window.update_idletasks()

    w=window.winfo_reqwidth();h=window.winfo_reqheight()

    x=max(0,root.winfo_rootx()+(root.winfo_width()-w)//2)

    y=max(0,root.winfo_rooty()+(root.winfo_height()-h)//2)

    window.geometry(f'+{x}+{y}')

    window.grab_set()

    cancel.focus_set()

    root.wait_window(window)

    return result[0]



class SetupNexus(current.Nexus):

    def __init__(self,root,modules,setup,release_provider=None,**kw):

        self.release_provider=release_provider
        self.deck_authorization_pending=False
        self.deck_focus=tk.StringVar(master=root,value='Star Citizen not focused | Controls paused')

        self.setup=setup;self.deck_card=None;self.results=queue.Queue();self.deck_busy=False;self.next_route_check=time.monotonic()+20;self.remote=tk.BooleanVar(master=root,value=setup.remote_enabled());self.deck_status=tk.StringVar(master=root,value='Flight Deck disabled')

        super().__init__(root,modules,**kw)

        self.deck_name='Flight Deck MFD'

        button=self.button(self.nav_side,self.deck_name,lambda:self.show(self.deck_name),nav=True)

        self.nav[self.deck_name]=button

        pos=next(i for i,(w,_) in enumerate(self.nav_items) if w is self.nav['Settings'])

        self.nav_items.insert(pos,(button,dict(self.nav_items[pos][1])))

        self.pages[self.deck_name]=tk.Frame(self.outer,bg=base.BG)

        self.deck_dot=tk.Canvas(self.nav_side,width=12,height=12,highlightthickness=0,bd=0,bg=base.SIDE,cursor='hand2')

        self.deck_dot_item=self.deck_dot.create_oval(2,2,10,10,fill='gray55',outline='')

        self.deck_dot.bind('<Button-1>',lambda e:self.show(self.deck_name))

        self.deck_dot.bind('<Enter>',lambda e:self.root.after_idle(self.position_deck_dot))

        for event in ('<Enter>','<Leave>','<FocusIn>','<FocusOut>'):

            button.bind(event,lambda e:self.root.after_idle(self.position_deck_dot),add='+')

        self.apply_nav(self.nav_compact)

        self._mount_workspace_refresh()
        self.deck_job=root.after(500,self.tick_deck)

        if setup.enabled() or not setup.config.exists():
            from flightdeck_setup_v60 import resume_home_connection
            self.run_deck(lambda:resume_home_connection(setup))

    def _mount_workspace_refresh(self):
        self._refreshing_epic=False
        self.workspace_refresh=WorkspaceRefresh(
            self.root.after,time.monotonic,self._workspace_module_state,
            lambda name:self.stop_module(name,full=False),self._restart_for_workspace_refresh,
            lambda:'busy' if self.deck_busy else 'active' if self.setup.running() else 'off',
            self._refresh_deck_for_workspace,self._workspace_refresh_report,lambda:self.closing)
        self.root.after_idle(self._mount_workspace_refresh_button)

    def _mount_workspace_refresh_button(self):
        top=getattr(self,'_approved_top',None)
        if top is None or self.closing or getattr(self,'workspace_refresh_button',None) is not None:return
        self.workspace_refresh_button=self.button(top,'Refresh Nexus',self.workspace_refresh.run)
        self.workspace_refresh_button.pack(side='right',padx=(5,0))
        self.workspace_refresh_button.configure(padx=8,pady=3)
        self.telemetry_badge_label=tk.Label(top,text='Telemetry launch unverified',
            bg=top.cget('bg'),fg=base.MUTED,font=('Segoe UI',9,'bold'),anchor='e')
        self.telemetry_badge_label.pack(side='right',padx=(6,8))
        self._tick_telemetry_badge()

    def _tick_telemetry_badge(self):
        if self.closing:return
        from telemetry_session import telemetry_badge
        label,tone=telemetry_badge(self.setup.profile)
        self.telemetry_badge_label.configure(text=label,fg={'green':base.GREEN,'gold':base.GOLD,'muted':base.MUTED}[tone])
        self.telemetry_job=self.root.after(1250,self._tick_telemetry_badge)

    def _workspace_module_state(self,name):
        state=self.raw_state(name)[0]
        if name=='Head Tracker' and state=='STANDBY':
            preview=getattr(getattr(self,'head',None),'preview',None)
            retired=getattr(preview,'_retired_capture',None)
            worker=getattr(retired,'thread',None)
            if worker is not None and worker.is_alive():return 'STOPPING'
        return state

    def _workspace_refresh_report(self,message,busy):
        button=getattr(self,'workspace_refresh_button',None)
        if button is not None:
            button.configure(state='disabled' if busy else 'normal',text='Refreshing…' if busy else 'Refresh Nexus')
        note=getattr(self,'overview_message',None)
        if note is not None:note.set(message)
        if not busy and getattr(self,'active',None)!='Overview' and ' Check ' in message:
            messagebox.showwarning('Refresh Nexus',message,parent=self.root)

    def _restart_for_workspace_refresh(self,name):
        self.requests.pop(name,None)
        self._refreshing_epic=name=='Epic Arrival'
        try:self.start_module(name)
        finally:self._refreshing_epic=False

    def _enable_overview_epic_hotkey(self,epic):
        # Repair only the scanner runtime; do not turn a previously off hotkey on.
        if not getattr(self,'_refreshing_epic',False):
            return super()._enable_overview_epic_hotkey(epic)

    def _refresh_deck_for_workspace(self,done):
        result={}
        def operation():
            try:
                msg=self.setup.refresh_existing()
                result['ok']=True
                return msg
            except Exception:
                result['ok']=False
                raise
        self.run_deck(operation,quiet=True)
        def finish():
            if self.closing:return
            if self.deck_busy:self.root.after(250,finish)
            else:done(result.get('ok') is True and self.setup.running())
        self.root.after(250,finish)

    def run_deck(self,operation,quiet=False):

        if self.deck_busy:return

        self.deck_busy=True

        if not quiet:self.deck_status.set('Working...')

        def run():

            try:self.results.put(operation())

            except subprocess.TimeoutExpired:self.results.put('Windows permission check timed out. No connection was authorized.')

            except subprocess.CalledProcessError:self.results.put('Windows permission check failed. Review firewall policy; no connection was authorized.')

            except (OSError,ValueError,RuntimeError) as e:self.results.put(str(e))

            except Exception:self.results.put('Setup not completed. Check Windows permissions and retry.')

        threading.Thread(target=run,daemon=True).start()

    def refresh_deck(self):
        if self.deck_busy:return
        self.run_deck(self.setup.refresh_existing)

    def enable_deck(self):
        if self.deck_busy:return
        remote=self.remote.get()
        def check_and_connect():
            if self.setup.repair_needs_consent(remote):
                return ('flightdeck-repair-consent',remote)
            return self._repair_deck(remote,False)
        self.run_deck(check_and_connect)

    def _repair_deck(self,remote,consent):
        result=self.setup.repair(remote,consent,allow_permission=consent)
        fresh,paired,active=self.setup.presence()
        if fresh and paired==0:return self.setup.pair()
        return result

    def _request_repair_consent(self,remote):
        if self.closing:return
        if not confirm_flightdeck_permission(self.root,remote):
            self.deck_status.set('Permission unchanged.')
            if not self.setup.config.exists():self.setup.save(False,False)
            return
        self.deck_authorization_pending=True
        self.run_deck(lambda:self._repair_deck(remote,True))

    def disable_deck_connection(self):
        self.deck_authorization_pending=False
        self.run_deck(self.setup.disable)
    def pair_deck_with_authorization(self):
        if self.deck_busy:return
        self.deck_authorization_pending=True
        self.run_deck(self.setup.pair)
    def tick_deck(self):

        if self.closing:return

        try:

            message=self.results.get_nowait();self.deck_busy=False

            if isinstance(message,tuple) and len(message)==2 and message[0]=='flightdeck-repair-consent':
                self.root.after(0,lambda remote=message[1]:self._request_repair_consent(remote))
            elif message:self.deck_status.set(message)

        except queue.Empty:pass

        if self.setup.running():

            fresh,paired,active=self.setup.presence()

            color='medium sea green' if fresh and active>0 else ('goldenrod' if not fresh or self.deck_busy else 'gray55')

        else:

            color='goldenrod' if self.deck_busy else 'gray55'

        label=getattr(self,'deck_focus_label',None)
        if label is not None and label.winfo_exists() and label.winfo_ismapped():
            focused=self.setup.game_focus_status()
            status='Star Citizen focused' if focused else 'Star Citizen not focused | Controls paused'
            if self.deck_focus.get()!=status:self.deck_focus.set(status)
            tone=base.GREEN if focused else base.MUTED
            if label.cget('fg')!=tone:label.configure(fg=tone)
        if self.deck_dot.itemcget(self.deck_dot_item,'fill')!=color:

            self.deck_dot.itemconfigure(self.deck_dot_item,fill=color)

        if not self.deck_busy and self.setup.running():

            fresh,paired,active=self.setup.presence()

            self.deck_status.set(f'Home Wi-Fi ({self.setup.home.category}) {self.setup.home.ip}'+(f' | Tailscale {self.setup.tail.ip}' if self.setup.tail else '')+f' | {paired} paired | {active} connected' if fresh else 'Companion starting or reconnecting')

        if self.deck_authorization_pending and not self.deck_busy and self.setup.running():
            if self.setup.control_authorization_needed():
                self.deck_authorization_pending=False
                if messagebox.askyesno('Flight Deck device access','Allow securely paired devices on your trusted local network to send manual cockpit inputs while Star Citizen is focused? This includes devices you pair later. You can disable the connection at any time.',parent=self.root):
                    self.run_deck(lambda:self.setup.manual(True),quiet=True)
            else:
                fresh,paired,active=self.setup.presence()
                if fresh and paired>=1 and active>=1:self.deck_authorization_pending=False
        if not self.deck_busy and self.setup.running() and time.monotonic()>=self.next_route_check:

            self.next_route_check=time.monotonic()+20

            self.run_deck(self.setup.check_route,quiet=True)

        self.deck_job=self.root.after(700,self.tick_deck)

    def apply_nav(self,compact):

        super().apply_nav(compact)

        if getattr(self,'deck_dot',None) is not None:self.position_deck_dot()

    def position_deck_dot(self):

        if self.closing or not getattr(self,'deck_dot',None):return

        button=self.nav[self.deck_name]

        self.deck_dot.place_forget()

        if self.nav_compact:

            self.deck_dot.configure(bg=base.SIDE)

            self.deck_dot.place(in_=self.nav_side,relx=.5,rely=0,x=0,y=18,anchor='center',width=12,height=12)

        else:

            self.deck_dot.configure(bg=button.cget('bg'))

            self.deck_dot.place(in_=button,relx=1,rely=.5,x=-12,y=0,anchor='center',width=12,height=12)

        self.deck_dot.tk.call("raise",self.deck_dot._w)

    def show(self,page,quiet=False):

        if page!=getattr(self,'deck_name',None):

            result=super().show(page,quiet)

            if getattr(self,'deck_dot',None):self.position_deck_dot()

            return result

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

        if self.deck_card is None or not self.deck_card.winfo_exists():self.build_deck()

        self.position_deck_dot()

    def build_deck(self):

        from tkinter import ttk

        self.label(self.body,'FLIGHT DECK MFD',25,base.CYAN,True).pack(anchor='w')

        self.label(self.body,'COMPANION MANAGEMENT  /  SECURE CONNECTION',10,base.MUTED).pack(anchor='w',pady=(2,10))

        viewport=tk.Frame(self.body,bg=base.BG);viewport.pack(fill='both',expand=True)

        canvas=tk.Canvas(viewport,bg=base.BG,highlightthickness=0,bd=0)

        bar=ttk.Scrollbar(viewport,orient='vertical',command=canvas.yview)

        from nexus_scroll_theme import apply_scrollbar_theme

        apply_scrollbar_theme(self.root,viewport)

        canvas.configure(yscrollcommand=bar.set);bar.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True)

        content=tk.Frame(canvas,bg=base.BG);self.deck_card=content

        window=canvas.create_window((0,0),window=content,anchor='nw')

        content.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')))

        canvas.bind('<Configure>',lambda e:canvas.itemconfigure(window,width=e.width))

        from visual_chrome_v2 import card, fit_columns, section_title, button as compact_button
        top=tk.Frame(content,bg=base.BG);top.pack(fill='x')
        secure=card(top); display=card(top);fit_columns(top,(secure,display))
        section_title(secure,'Secure Connection')
        section_title(display,'Controls & Display')
        recovery=card(content);recovery.pack(fill='x',pady=(0,10));section_title(recovery,'Setup & Recovery')
        tele=card(content);tele.pack(fill='x',pady=(0,10))
        masters={'Connection':secure,'Device pairing':secure,'Keybind settings':display,'Appearance':display,
                 'Network & recovery':recovery,'Installation / Updates':recovery,'Star Citizen telemetry':tele}
        cards=[]

        def section(title,description):

            wrap=tk.Frame(masters[title],bg=base.PANEL,padx=2,pady=3);wrap.pack(fill='x',pady=(0,4));cards.append(wrap)
            collapse=title in ('Network & recovery','Installation / Updates')
            f=tk.Frame(wrap,bg=base.PANEL) if collapse else wrap
            if collapse:
                opened=False
                def toggle():
                    nonlocal opened
                    self.sound.play('click')
                    opened=not opened
                    header.configure(text=('−  ' if opened else '+  ')+title,fg=base.CYAN if opened else base.TEXT)
                    if opened:f.pack(fill='x',pady=(4,0))
                    else:f.pack_forget()
                header=self.button(wrap,'+  '+title,toggle)
                header.configure(anchor='w',pady=7)
                header.pack(fill='x')
                if title=='Installation / Updates':self._sg_install_panel=lambda:toggle() if not opened else None
            else:self.label(f,title,13,base.CYAN,True).pack(anchor='w')

            if description and title not in ('Connection','Keybind settings','Device pairing'):

                label=tk.Label(f,text=description,bg=base.PANEL,fg=base.MUTED,justify='left',anchor='w',wraplength=500);label.pack(fill='x',pady=(3,4))

                f.bind('<Configure>',lambda e,l=label:l.configure(wraplength=max(220,e.width-36)))

            return f

        def actions(f,items):

            row=tk.Frame(f,bg=base.PANEL);row.pack(fill='x',pady=(4,0))

            for label,action in items:compact_button(self,row,label,action,label in ('Keybind Manager','Enable / repair')).pack(side='left',padx=(0,5),pady=2)

        f=section('Connection','Enable once on your trusted home network. Flight Nexus guides you through Windows permission and secure pairing. Existing approved connections reconnect automatically.')

        tk.Label(f,textvariable=self.deck_status,bg=base.PANEL,fg=base.TEXT,wraplength=500,justify='left').pack(anchor='w',pady=4)
        self.deck_focus_label=tk.Label(f,textvariable=self.deck_focus,bg=base.PANEL,fg=base.MUTED,font=('Segoe UI',10),anchor='w')
        self.deck_focus_label.pack(anchor='w',pady=(0,5))

        actions(f,[('Refresh',self.refresh_deck),('Enable / repair',self.enable_deck),('Disable',self.disable_deck_connection)])

        f=section('AFK reminder','Optional local keyboard, mouse and joystick activity estimate while Star Citizen is active. Only elapsed idle time goes to your paired Flight Deck; no raw input is retained or sent.')
        flag=self.setup.profile/'flightdeck_idle_enabled'
        idle_enabled=tk.BooleanVar(self.root,value=flag.is_file())
        def set_idle():
            try:
                if idle_enabled.get():flag.touch(exist_ok=True)
                else:flag.unlink(missing_ok=True)
                messagebox.showinfo('AFK reminder','Use Refresh to apply this setting.',parent=self.root)
            except OSError:
                idle_enabled.set(flag.is_file())
                messagebox.showerror('AFK reminder','Unable to save this setting.',parent=self.root)
        tk.Checkbutton(f,text='Enable local AFK reminder',variable=idle_enabled,command=set_idle,bg=base.PANEL,fg=base.TEXT,selectcolor=base.PANEL).pack(anchor='w')

        f=section('Star Citizen telemetry','Launch the RSI Launcher with telemetry for this session, then press Play. If the game or launcher is already open, quit both first.')
        from telemetry_session import start_session
        actions(f,[('Launch RSI with telemetry',lambda:self.run_deck(lambda:start_session(self.setup.profile)))])

        f=section('Keybind settings','Keyboard, mouse and joystick assignments for quick controls. Defaults preserved until you change them.')
        from universal_ui import open_universal
        actions(f,[('Keybind Manager',lambda:open_universal(self.root,self.setup.profile))])
        f=section('Device pairing','Scan a secure QR from Flight Deck on Android. Your existing pairing is remembered.')

        actions(f,[('Pair new device',self.pair_deck_with_authorization)])

        f=section('Network & recovery','If the PC address changes, enable / repair and scan the matching recovery QR. Tailscale is optional and display-only.')

        tk.Checkbutton(f,text='Optional Tailscale display-only route',variable=self.remote,bg=base.PANEL,fg=base.TEXT,selectcolor=base.PANEL).pack(anchor='w')

        actions(f,[('Home recovery QR',lambda:self.run_deck(self.setup.route_qr)),('Remote recovery QR',lambda:self.run_deck(lambda:self.setup.route_qr(True)))])

        actions(f,[('Windows network settings',lambda:os.startfile('ms-settings:network-status'))])

        f=section('Installation & updates','Install Flight Deck from the public Flight Nexus Releases page. Local pairing is separate.')

        from flightdeck_release_panel_v62 import mount

        mount(f,self.root,base,self.button,None,allowed_kinds=())

        f=section('Appearance','Flight Deck follows the Flight Nexus manufacturer palette automatically.')

        actions(f,[('Appearance settings',lambda:self.show('Settings')),('Updates & Hotfixes',lambda:self.show('Updates & Hotfixes'))])



    def close(self):

        if getattr(self,'deck_job',None):self.root.after_cancel(self.deck_job)
        if getattr(self,'telemetry_job',None):self.root.after_cancel(self.telemetry_job)

        self.setup.close()

        return super().close()



