"""Flight Nexus development-only integration of the user-approved v20 tracker.

Extends the existing QA Flight Nexus navigation without modifying its
OpenTrack page, published archives, live RC2, or global settings.
"""
import flight_nexus_v19 as prior
import flight_nexus_v18 as guide_v18
import tkinter as tk
from tkinter import messagebox
import head_privacy
import dashboard as base
from head_integrated_owner_v26 import HeadPage
from nexus_scroll_theme import apply_scrollbar_theme
from voice_command_portrait_v28 import adapt as adapt_voice_commands

base.VERSION = "0.28 Owner"
guide_v18.TIPS['START ALL'] = (
    'Start checked modules; if Epic Arrival is included, also activate the saved '
    'Warhorn hotkey and virtual-cable broadcast settings.'
)

class Nexus(prior.Nexus):
    def button(self,parent,text,action,nav=False):
        # These settings actions previously bypassed the shared click sound.
        # Existing navigation, system toggle and preview sounds stay unchanged.
        if text in ('APPLY','RESTORE DEFAULT','SETUP GUIDE','HEAD TRACKER PRIVACY',
                    'WITHDRAW HEAD TRACKER CONSENT','CHECK MY SYSTEM',
                    'REVIEW PRIVACY & ENABLE','APPLY STABLE PROFILE','UNDO'):
            original=action
            def action():
                self.sound.play('click')
                return original()
        return super().button(parent,text,action,nav)

    def build_overview(self):
        super().build_overview()
        # State the new Start All behavior on the main dashboard instead
        # of claiming that both Warhorn routes must always be started manually.
        for child in self.body.winfo_children():
            if isinstance(child, tk.Label) and 'Warhorn hotkey and broadcast are enabled separately' in str(child.cget('text')):
                child.configure(text=(
                    'START ALL also enables the saved Warhorn hotkey and virtual-cable broadcast '
                    'when Epic Arrival is included. STOP ALL disables both routes.'
                ))

        self.button(self.body,'BUILD INFO',self.show_build_info).pack(anchor='w',pady=4)

    def show_build_info(self):
        from tkinter import messagebox
        messagebox.showinfo('Flight Nexus | Build information',
                            'Flight Nexus\nPublic stable channel\nInstalled application build',
                            parent=self.root)

    def start_all(self):
        # User explicitly invoked Start All; never activate Warhorn at startup,
        # during passive page navigation, or when Epic Arrival is unchecked.
        include_epic = self.selected['Epic Arrival'].get()
        super().start_all()
        if not include_epic:
            return
        epic = self.epic
        if epic is None or not epic._running or self.errors.get('Epic Arrival'):
            self.overview_message.set('Epic Arrival did not start; Warhorn routes left unchanged.')
            return
        result = []
        try:
            hotkey_on = bool(self.warhorn_state()['hotkey'])
            if not hotkey_on and epic._warhorn_hotkey._enabled:
                epic._warhorn_hotkey.start()
                hotkey_on = bool(self.warhorn_state()['hotkey'])
            result.append('Hotkey ' + ('ON' if hotkey_on else 'OFF (not configured)'))
        except Exception as exc:
            result.append('Hotkey ERROR: ' + str(exc))
        try:
            route_on = bool(epic._broadcast.active)
            if not route_on and epic._broadcast_config.get('enabled'):
                epic._broadcast.start(epic._broadcast_config)
                route_on = bool(epic._broadcast.active)
            result.append('Broadcast ' + ('ON' if route_on else 'OFF (not configured)'))
        except Exception as exc:
            result.append('Broadcast ERROR: ' + str(exc))
        try:
            epic.warhorn_status_var.set(epic._warhorn_status_text())
            epic.broadcast_status_var.set(epic._broadcast_status_text())
            self.refresh_warhorn(False)
        except Exception as exc:
            result.append('Status refresh ERROR: ' + str(exc))
        self.overview_message.set('Start All: selected modules requested | ' + ' | '.join(result))
        self.refresh_overview(False)

    def show(self, page, quiet=False):
        super().show(page, quiet)
        if page=="Settings" and not self.closing:
            self.button(self.body,"HEAD TRACKER PRIVACY",self.review_head_privacy).pack(anchor="w",pady=4)
            import system_requirements
            system_requirements.attach(self)
            from theme_engine import attach
            attach(self)
            from head_starter_profile import attach as attach_starter
            attach_starter(self)
            if head_privacy.decision() is True:
                self.button(self.body,"WITHDRAW HEAD TRACKER CONSENT",self.withdraw_head_privacy).pack(anchor="w",pady=4)
        # The earlier QA launcher uses auto=False. That prevented Epic and
        # Voice and Head Tracker from constructing controls on first selection.
        # Build only the selected module's UI, without activating scanner,
        # microphone or global Warhorn routes.
        if page in ('Epic Arrival', 'Voice Command', 'Head Tracker') and not self.closing:
            try:
                self.ensure(page)
            except Exception as exc:
                if page in self.notes:
                    self.notes[page].set('Privacy consent required. Review the notice to enable Head Tracker.' if page=='Head Tracker' and head_privacy.decision() is not True else 'Could not load module controls: ' + str(exc))

    def begin(self, module):
        if module["name"] != "Head Tracker":
            if module["name"] == "Voice Command":
                # Configure the color-capable theme before Voice builds its widgets.
                apply_scrollbar_theme(self.root, self.hosts["Voice Command"])
            result = super().begin(module)
            if module["name"] == "Voice Command" and self.voice is not None:
                apply_scrollbar_theme(self.root, self.voice)
                adapt_voice_commands(self.voice)
            if module['name'] == 'Epic Arrival' and self.epic is not None:
                from epic_premium_ui import adapt
                adapt(self.epic,self)
            return result
        if head_privacy.decision() is not True:
            self.notes["Head Tracker"].set("Head Tracker disabled. Review the privacy notice to enable it.")
            host=self.hosts["Head Tracker"]
            if not getattr(self,"privacy_placeholder",None) or not self.privacy_placeholder.winfo_exists():
                self.privacy_placeholder=tk.Frame(host,bg=base.PANEL)
                self.privacy_placeholder.pack(fill="x",padx=12,pady=12)
                self.button(self.privacy_placeholder,"REVIEW PRIVACY & ENABLE",self.review_head_privacy).pack(anchor="w")
            return
        if self.head is None:
            head_privacy.provision()
            placeholder=getattr(self,"privacy_placeholder",None)
            if placeholder is not None and placeholder.winfo_exists():placeholder.destroy()
            self.head = HeadPage(self, self.hosts["Head Tracker"])
            apply_scrollbar_theme(self.root, self.head.shell)
            from head_premium_ui import adapt
            adapt(self.head)
        self.notes["Head Tracker"].set(
            "Integrated markerless v26 QA | verified Google model | roll OFF | output starts with camera"
        )

    def review_head_privacy(self):
        if self.closing:return
        try:
            answer=head_privacy.dialog(self.root)
            if answer is None:return
            if answer is False and head_privacy.decision() is True:
                return
            head_privacy.record(answer)
            if answer:
                self.errors.pop("Head Tracker",None)
                self.show("Head Tracker")
            else:
                self.notes.get("Head Tracker") and self.notes["Head Tracker"].set("Head Tracker remains disabled.")
        except Exception as exc:
            messagebox.showerror("Head Tracker",str(exc),parent=self.root)

    def withdraw_head_privacy(self):
        if not messagebox.askyesno("Head Tracker","Withdraw consent and close Flight Nexus? You can reopen it and use the other modules.",parent=self.root):return
        try:
            if self.head is not None:self.head.stop()
            head_privacy.record(False)
        except Exception as exc:
            messagebox.showerror("Head Tracker","Could not save withdrawal. Tracking stopped. "+str(exc),parent=self.root)
            return
        try:self.close()
        finally:
            # End the process to unload the native SDK and prevent further use.
            try:self.root.destroy()
            except tk.TclError:pass

    def start_module(self,n):
        if n=="Head Tracker" and head_privacy.decision() is not True:
            self.errors[n]="Consent required. Open Head Tracker to review privacy."
            self.requests.pop(n,None)
            return
        return super().start_module(n)

    def raw_state(self, name):
        if name != "Head Tracker":
            return super().raw_state(name)
        head = self.head
        if head is None:
            return "STANDBY", "Consent required; open Head Tracker" if head_privacy.decision() is not True else "Integrated head-tracking controls not opened yet"
        if head.running:
            status = "Game Output ON" if head.preview.ft_writer is not None else "Game Output OFF"
            return "ACTIVE", "Camera active | " + status
        if head.state.get() == "TRACKER ERROR":
            return "ERROR", head.info.get()
        return "STANDBY", "Camera off | v20 saved head profile"

    def stop_module(self, name, full=False):
        if name != "Head Tracker":
            return super().stop_module(name, full)
        self.errors.pop(name, None)
        self.requests.pop(name, None)
        if self.head is not None:
            self.head.stop()

    def center_head(self):
        if self.head is not None and self.head.running:
            self.sound.play("click")
            self.head.recenter()

