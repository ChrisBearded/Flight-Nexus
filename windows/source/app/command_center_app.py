"""Command Center sidebar immediately below Overview; real native module panels."""
import tkinter as tk
import dashboard as base
import flight_nexus_owner_head_v26 as previous
from command_center import CommandCenter

class Nexus(previous.Nexus):
    def __init__(self,root,modules,sound=True,auto=False):
        self._command_center=None
        super().__init__(root,modules,sound,auto)
        nav_parent=self.nav['Overview'].master
        button=self.button(nav_parent,'Command Center',lambda:self.show('Command Center'),nav=True)
        self.nav['Command Center']=button
        # v12 uses nav_items as THE source of truth when rebuilding the
        # expanded sidebar. Register the new item in that original list,
        # immediately after Overview and after the logo, before the modules.
        original=next((i for i,(w,info) in enumerate(self.nav_items)
                       if w is self.nav['Overview']),None)
        if original is None:
            raise RuntimeError('Overview missing from navigation order')
        opts=dict(self.nav_items[original][1])
        self.nav_items.insert(original+1,(button,opts))
        # Works both for a saved collapsed sidebar and an expanded sidebar.
        self.apply_nav(self.nav_compact)
        page=tk.Frame(self.outer,bg=base.BG)
        self.pages['Command Center']=page
        self._command_center=CommandCenter(self,page)

    def build_overview(self):
        super().build_overview()
        existing = self.body.winfo_children()
        row = tk.Frame(self.body, bg=base.BG)
        if len(existing) > 2:
            row.pack(fill='x', pady=(0, 6), before=existing[2])
        else:
            row.pack(fill='x', pady=(0, 6))
        self.button(row, 'SETUP GUIDE', self.open_guide).pack(side='left', padx=(0, 8))
        self.button(row, 'TERMS OF USE', self.open_beta_terms).pack(side='left')

    def open_beta_terms(self):
        current = getattr(self, '_beta_terms_window', None)
        if current is not None and current.winfo_exists():
            current.lift()
            current.focus_set()
            return current
        self.sound.play('click')
        w = tk.Toplevel(self.root)
        self._beta_terms_window = w
        w.title('Flight Nexus | Public Release Notice')
        w.configure(bg=base.BG)
        w.transient(self.root)
        width = min(700, max(380, self.root.winfo_width() - 24))
        height = min(570, max(350, self.root.winfo_height() - 24))
        w.geometry(f'{width}x{height}')
        w.minsize(360, 320)
        from tkinter import ttk
        from nexus_scroll_theme import apply_scrollbar_theme
        title = tk.Label(w, text='FLIGHT NEXUS | PUBLIC RELEASE NOTICE',
                         bg=base.BG, fg=base.CYAN, font=('Segoe UI', 11, 'bold'),
                         anchor='w', justify='left', wraplength=330)
        title.pack(fill='x', padx=14, pady=(14, 7))
        title.bind('<Configure>', lambda e: title.configure(wraplength=max(200, e.width - 8)))
        controls = tk.Frame(w, bg=base.BG)
        controls.pack(side='bottom', fill='x', padx=14, pady=10)
        self.button(controls, 'CLOSE', w.destroy).pack(side='right')
        viewport = tk.Frame(w, bg=base.PANEL)
        viewport.pack(fill='both', expand=True, padx=14)
        bar = ttk.Scrollbar(viewport, orient='vertical', style='Nexus.Vertical.TScrollbar')
        bar.pack(side='right', fill='y')
        content = tk.Text(viewport, wrap='word', bg=base.PANEL, fg=base.TEXT,
                          font=('Segoe UI', 10), padx=12, pady=10, bd=0,
                          highlightthickness=0, yscrollcommand=bar.set)
        content.pack(side='left', fill='both', expand=True)
        bar.configure(command=content.yview)
        from pathlib import Path
        content.insert('1.0', (Path(__file__).with_name('public-fixture-notice.txt')).read_text(encoding='utf-8'))
        content.configure(state='disabled')
        apply_scrollbar_theme(w, viewport)
        w.bind('<Escape>', lambda _event: w.destroy())
        content.focus_set()
        return w

    def show(self,page,quiet=False):
        center=self._command_center
        if page!='Command Center':
            if center is not None:center.unmount()
            return super().show(page,quiet)
        if self.closing:return
        if self.overview_job:
            self.root.after_cancel(self.overview_job);self.overview_job=None
        old=self.active
        if old and old in self.pages and old!=page:
            self.pages[old].pack_forget()
        self.body=self.pages[page]
        self.body.pack(fill='both',expand=True)
        self.active=page
        for name,btn in self.nav.items():
            btn.configure(bg=base.HOVER if name==page else base.SIDE,
                          fg=base.CYAN if name==page else base.TEXT)
        if not quiet:self.sound.play('click')
        center.mount()
