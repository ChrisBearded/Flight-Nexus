"""Beta43 sidebar integration candidate (inject callbacks; no default provider)."""
import tkinter as tk
from public_update_notice import UpdateController

def attach_update_notice(app, palette, *, current, check, consent, stage):
    # Root-level integration is intentionally explicit, after SetupNexus construction.
    # Existing nav_items are kept unchanged; insert the card only for each reflow.
    root = app.root
    parent = app.nav_side
    panel = tk.Frame(parent, bg=palette.PANEL, highlightbackground=palette.EDGE,
                     highlightthickness=1)
    title = tk.Label(panel, bg=palette.PANEL, fg=palette.CYAN, font=("Segoe UI", 10, "bold"),
                     anchor="w", text="Update available")
    title.pack(fill="x", padx=6, pady=(4, 0))
    detail = tk.Label(panel, bg=palette.PANEL, fg=palette.TEXT, font=("Segoe UI", 9),
                      anchor="w", justify="left", wraplength=172)
    detail.pack(fill="x", padx=6)
    row = tk.Frame(panel, bg=palette.PANEL)
    row.pack(fill="x", padx=3, pady=(2, 4))
    now = tk.Button(row, text="Update now", relief="flat", bd=0, font=("Segoe UI", 9, "bold"),
                    bg=palette.HOVER, fg=palette.TEXT, padx=4, pady=3)
    later = tk.Button(row, text="Later", relief="flat", bd=0, font=("Segoe UI", 9),
                      bg=palette.PANEL, fg=palette.TEXT, padx=4, pady=3)
    now.pack(side="left", expand=True, fill="x", padx=(0, 2))
    later.pack(side="left", expand=True, fill="x")

    original_apply = app.apply_nav
    visible = False
    shown_release = None
    shown_state = "hidden"
    def apply_nav(compact):
        panel.pack_forget()
        items = app.nav_items
        if visible:
            # Beta43 already uses a shorter footer under 700px. Match it.
            if getattr(app, "_footer_short", False):
                caption = {"staging":"Preparing update", "staged":"Update prepared",
                           "error":"Update failed — retry"}.get(shown_state, "Update available")
                title.configure(text=caption + " · " + shown_release.tag.lstrip("v"))
                detail.pack_forget()
            else:
                title.configure(text="Update available")
                if not detail.winfo_manager():
                    detail.pack(fill="x", padx=6, before=row)
            # Existing bottom footer items are packed first; reserve this card
            # right above them, ahead of top items, and do not mutate original.
            i = next((i for i, (_, opts) in enumerate(items) if opts.get("side") != "bottom"), len(items))
            app.nav_items = items[:i] + [(panel, dict(side="bottom", fill="x", padx=(10,26), pady=(3,4)))] + items[i:]
        try:
            original_apply(compact)
        finally:
            app.nav_items = items
        if visible and compact:
            app.nav_toggle.configure(text=">•")
    app.apply_nav = apply_nav

    def render(release, state, message):
        nonlocal visible, shown_release, shown_state
        shown_release, shown_state = release, state
        visible = release is not None
        if not visible:
            apply_nav(app.nav_compact)
            return
        title.configure(text="Update available")
        detail.configure(text=release.tag + (("\n" + message) if message else ""))
        ready = state in ("available", "deferred", "error")
        now.configure(state="normal" if ready else "disabled")
        later.configure(state="normal" if ready else "disabled")
        apply_nav(app.nav_compact)
    controller = UpdateController(root, current, check, consent, stage, render)
    now.configure(command=controller.update_now)
    later.configure(command=controller.later)
    root.bind("<Destroy>", lambda e: controller.stop() if e.widget is root else None, add="+")
    controller.start()
    return controller
