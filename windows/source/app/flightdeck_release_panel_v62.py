"""Public Flight Deck download link; no invitations, credentials or guessed APK path."""
import tkinter as tk
import webbrowser
PUBLIC_RELEASES = "https://github.com/ChrisBearded/Flight-Nexus/releases/latest"
def mount(parent,root,base,button_factory,provider=None,allowed_kinds=()):
    tk.Label(parent,text="Download the stable Flight Deck installer from the public Releases page. Pair locally afterward.",
             bg=base.PANEL,fg=base.MUTED,wraplength=500,justify="left").pack(anchor="w",fill="x")
    tk.Button(parent,text="Open public Releases",command=lambda:webbrowser.open(PUBLIC_RELEASES),
              bg=base.PANEL,fg=base.TEXT,relief="flat").pack(anchor="w",pady=(6,0))
