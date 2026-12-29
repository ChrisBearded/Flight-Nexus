"""Portrait/small-window reflow for v28 Voice Commands editing page.

UI-only: existing commands, entry fields, save handlers, shortcuts, safety and
audio engine objects are retained. Original two-column layout restored on wide windows.
"""
import tkinter as tk


def adapt(frame):
    if getattr(frame, "_v28_voice_portrait_ready", False):
        return
    frame._v28_voice_portrait_ready = True
    content = frame.commands_page.inner
    canvas = frame.commands_page.canvas
    kids = content.winfo_children()
    if len(kids) < 6:
        raise RuntimeError("Voice Commands layout changed; no portrait adaptation applied")
    # Modern UI constructs intro, command tree, action row, editor, testbar
    # and a search row appended at the end.
    intro, treebox, actions, editor, testbar = kids[:5]
    searchbar = next((w for w in kids[5:] if isinstance(w,tk.Frame)),None)
    if searchbar is None:
        raise RuntimeError("Voice Commands search row missing")
    rows = (intro, searchbar, treebox, actions, editor, testbar)
    original_rows = {w:{k:v for k,v in w.grid_info().items() if k != "in"} for w in rows}
    fields=[w for w in editor.winfo_children() if not getattr(w,"_nexus_decor",False)]
    original_fields={w:{k:v for k,v in w.grid_info().items() if k != "in"} for w in fields}
    original_actions={w:{k:v for k,v in w.pack_info().items() if k != "in"}
                      for w in actions.winfo_children() if w.winfo_manager()=="pack"}
    orig_tree_height=frame.tree.cget("height")
    orig_entry_widths={
        w:w.cget("width") for w in (frame.cmd_name,frame.binding_field,frame.alias_field)}
    frame._v28_voice_portrait=False

    def restore():
        for w in rows:w.grid_forget()
        for w in fields:w.grid_forget()
        for w in actions.winfo_children():
            w.grid_forget()
            w.pack_forget()
        for i in (0,1):
            content.grid_columnconfigure(i,weight=(6 if i==0 else 4),
                                         minsize=(490 if i==0 else 450))
        for w,info in original_rows.items():w.grid(**info)
        editor.grid_columnconfigure(0,weight=1)
        editor.grid_columnconfigure(1,weight=0)
        editor.grid_columnconfigure(2,weight=0)
        for w,info in original_fields.items():
            if info:w.grid(**info)
        for w,info in original_actions.items():w.pack(**info)
        frame.tree.config(height=orig_tree_height)
        for w,width in orig_entry_widths.items():w.configure(width=width)
        intro.configure(wraplength=0)

    def compact(width):
        for w in rows:w.grid_forget()
        for w in fields:w.grid_forget()
        for w in actions.winfo_children():
            w.pack_forget()
            w.grid_forget()
        content.grid_columnconfigure(0,weight=1,minsize=0)
        content.grid_columnconfigure(1,weight=0,minsize=0)
        intro.configure(wraplength=max(190,width-38))
        for row,w in enumerate(rows):
            w.grid(row=row,column=0,sticky="ew" if w is not treebox else "nsew",
                   padx=7,pady=(5,8) if w is editor else (3,4))
        # Controls stack so long action labels don't run outside the portrait view.
        buttons=[w for w in actions.winfo_children() if isinstance(w,tk.Button)]
        for w in buttons:
            w.configure(font=("Segoe UI",9,"bold"),padx=6,pady=5)
            w.pack(side="top",fill="x",padx=4,pady=2)
        # Reflow selected-command fields from 3 columns to a single,
        # full-width vertical form in the existing editing frame.
        for i in range(3):
            editor.grid_columnconfigure(i,weight=1 if i==0 else 0,minsize=0)
        for row,w in enumerate(sorted(fields,key=lambda w:int(original_fields[w].get("row",0)))):
            sticky = "ew" if isinstance(w,(tk.Entry,tk.Frame,tk.Checkbutton)) else "w"
            if isinstance(w,tk.Label):
                w.configure(wraplength=max(175,width-55),justify="left")
            w.grid(row=row,column=0,sticky=sticky,padx=7,pady=3)
        for w in (frame.cmd_name,frame.binding_field,frame.alias_field):
            w.configure(width=14)
        frame.tree.configure(height=7)
        frame.tree.column("command",width=max(105,int(width*.48)),minwidth=95,
                          stretch=True)
        frame.tree.column("binding",width=max(70,int(width*.23)),minwidth=60,
                          stretch=True)

        if "category" in frame.tree["columns"]:
            frame.tree.column("category",width=max(65,int(width*.19)),minwidth=60,stretch=True)

    def sync_advanced():
        for w in getattr(frame,'_concept_advanced',[]):
            if getattr(frame,'_concept_advanced_open',False):w.grid()
            else:w.grid_remove()

    def reflow(event=None):
        if not canvas.winfo_exists():return
        width=canvas.winfo_width()
        if event is not None and event.widget is canvas:
            width=event.width
        if width <= 40:return
        is_portrait = width < 1110
        if frame._v28_voice_portrait==is_portrait:
            sync_advanced()
            return
        frame._v28_voice_portrait=is_portrait
        if is_portrait: compact(width)
        else: restore()
        sync_advanced()

    frame._v28_voice_portrait_reflow = reflow
    canvas.bind("<Configure>",reflow,add="+")
    frame.after_idle(reflow)
    frame.after_idle(sync_advanced)
