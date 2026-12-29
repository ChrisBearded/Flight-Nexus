"""Owner-local cyan scrollbar styling for Flight Nexus Head Tracker and Voice Command.

Presentation only: does not touch module engines, settings or data.
"""
from tkinter import ttk

CYAN = "#76dceb"  # Epic Arrival cyan accent
HOVER = "#a6eff7"
TROUGH = "#0b2232"
INK = "#06111e"

def apply_scrollbar_theme(root, subtree):
    style = ttk.Style(root)
    # Clam permits real scrollbar coloring on Windows; Epic Arrival already uses it.
    if style.theme_use() != "clam":
        style.theme_use("clam")
    for orientation in ("Vertical", "Horizontal"):
        name = f"Nexus.{orientation}.TScrollbar"
        style.configure(name, background=CYAN, troughcolor=TROUGH,
                        bordercolor=TROUGH, lightcolor=CYAN,
                        darkcolor=CYAN, arrowcolor=INK, relief="flat",
                        borderwidth=0, width=15)
        style.map(name, background=[("active", HOVER), ("pressed", HOVER)],
                  arrowcolor=[("active", INK)])
        generic=f"{orientation}.TScrollbar"
        style.configure(generic, background=CYAN, troughcolor=TROUGH,
                        bordercolor=TROUGH, lightcolor=CYAN, darkcolor=CYAN,
                        arrowcolor=INK, relief="flat", borderwidth=0, width=15)
        style.map(generic, background=[("active", HOVER), ("pressed", HOVER)])
    count = 0
    def walk(widget):
        nonlocal count
        if isinstance(widget, ttk.Scrollbar):
            orientation = str(widget.cget("orient")).lower()
            widget.configure(style=("Nexus.Horizontal.TScrollbar"
                                   if orientation.startswith("h")
                                   else "Nexus.Vertical.TScrollbar"))
            count += 1
        for child in widget.winfo_children():
            walk(child)
    walk(subtree)
    return count
