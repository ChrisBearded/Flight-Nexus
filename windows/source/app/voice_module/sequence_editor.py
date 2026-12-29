"""Staged multi-action editor. Uses the existing sequence validator and save API."""
import copy, math, tkinter as tk
from tkinter import messagebox, ttk
from PIL import Image, ImageDraw, ImageTk
from serenity_core import save_sequence, custom_command, is_sequence, CATEGORIES, command_category, validate_sequence
from windows_keys import parse_action_binding
from serenity_modern_ui import ConceptButton, rounded_chrome
from live_palette import paint as theme_color

BG='#060f19'; PANEL='#0b1c29'; DEEP='#071621'; FG='#e2f3fb'; CYAN='#5aeaff'; MUTED='#97bbd0'
def text(parent,caption,size=10,color=FG,bold=False):
    return tk.Label(parent,text=caption,bg=parent.cget('bg'),fg=color,font=('Segoe UI',size,'bold' if bold else 'normal'),anchor='w')

def rounded_entry(parent,var,width=12):
    shell=tk.Frame(parent,bg=PANEL,height=30)
    shell.pack_propagate(False)
    canvas=tk.Canvas(shell,bg=PANEL,highlightthickness=0)
    canvas.place(relwidth=1,relheight=1)
    ent=tk.Entry(shell,textvariable=var,bg=DEEP,fg=FG,insertbackground=FG,selectbackground='#19546c',
                 relief='flat',bd=0,font=('Segoe UI',11),width=width)
    ent.place(x=11,y=4,relwidth=1,width=-22,height=22)
    def paint(e=None):
        w,h=canvas.winfo_width(),canvas.winfo_height()
        if w<24 or h<12:return
        im=Image.new('RGB',(w*2,h*2),theme_color(PANEL));d=ImageDraw.Draw(im)
        d.rounded_rectangle((1,1,w*2-2,h*2-2),radius=16,fill=theme_color(DEEP),
                            outline=theme_color(CYAN if ent.focus_get()==ent else '#416e86'),width=2)
        canvas._photo=ImageTk.PhotoImage(im.resize((w,h),Image.Resampling.LANCZOS))
        canvas.delete('all');canvas.create_image(0,0,image=canvas._photo,anchor='nw')
    canvas._theme_render=paint
    canvas.bind('<Configure>',paint);ent.bind('<FocusIn>',paint);ent.bind('<FocusOut>',paint)
    canvas.bind('<Button-1>',lambda e:ent.focus_set())
    return shell,ent

def open_editor(app,cid=None):
    config=app.config_data
    if cid is not None and not is_sequence(config,cid):
        messagebox.showinfo('Multi-action','Select a multi-action command first.',parent=app);return
    app._stop_all_repeats(silent=True)
    popup=tk.Toplevel(app);popup.title('Flight Nexus | Multi-action command')
    popup.configure(bg=BG)
    popup.geometry(f'{min(860,popup.winfo_screenwidth()-60)}x{min(900,popup.winfo_screenheight()-90)}')
    popup.minsize(390,530);popup.transient(app.winfo_toplevel());popup.grab_set()
    custom=custom_command(config,cid) if cid else None
    name=tk.StringVar(value=custom['name'] if custom else '')
    aliases=tk.StringVar(value=config['aliases'].get(cid,'') if cid else '')
    selected=app.category_filter_var.get()
    category=tk.StringVar(value=command_category(config,cid) if cid else selected if selected in CATEGORIES else 'Universal')
    confirm=tk.BooleanVar(value=bool(custom and custom.get('requires_confirmation')))
    original=copy.deepcopy(config['sequences'][cid]) if cid else []
    if not isinstance(original,list) or any(not isinstance(x,dict) for x in original):original=[]
    def new_vars(x=None):
        x=x or {}
        return {k:tk.StringVar(value=str(x.get(k,d))) for k,d in [('name',''),('binding',''),('hold',.09),('delay',.5)]}
    rows=[new_vars(x) for x in original] or [new_vars(),new_vars({'delay':0})]
    header=tk.Frame(popup,bg=BG);header.pack(fill='x',padx=18,pady=(8,4))
    text(header,'FLIGHT NEXUS  /  VOICE COMMAND',9,MUTED,True).pack(anchor='w')
    text(header,'MULTI-ACTION COMMAND',22,CYAN,True).pack(anchor='w')
    text(header,'Create one spoken command that runs multiple actions in order.',10,MUTED).pack(anchor='w')
    footer=tk.Frame(popup,bg=BG);footer.pack(side='bottom',fill='x',padx=15,pady=10)
    status=tk.StringVar(value='Assign every key yourself. Add 2–12 actions.')
    tk.Label(footer,textvariable=status,bg=BG,fg=MUTED,anchor='w',wraplength=380,justify='left').pack(fill='x',pady=(0,5))
    buttons=tk.Frame(footer,bg=BG);buttons.pack(fill='x')
    body=tk.Frame(popup,bg=BG);body.pack(fill='both',expand=True,padx=12)
    canvas=tk.Canvas(body,bg=BG,highlightthickness=0)
    bar=ttk.Scrollbar(body,orient='vertical',command=canvas.yview,style='Nexus.Vertical.TScrollbar')
    bar.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True)
    canvas.configure(yscrollcommand=bar.set)
    content=tk.Frame(canvas,bg=BG)
    win=canvas.create_window(0,0,window=content,anchor='nw')
    content.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')))
    canvas.bind('<Configure>',lambda e:canvas.itemconfigure(win,width=e.width))
    # Wheel scrolling stays inside this modal; native inputs retain normal keyboard editing.
    popup.bind('<MouseWheel>',lambda e:canvas.yview_scroll(-1 if e.delta>0 else 1,'units'))
    meta=tk.Frame(content,bg=PANEL,padx=12,pady=6);meta.pack(fill='x',padx=3,pady=(2,8))
    rounded_chrome(meta,radius=13)
    for caption,var in [('Command name',name),('Spoken phrases (comma separated)',aliases)]:
        text(meta,caption,10,MUTED).pack(fill='x',pady=(1,2))
        shell,_=rounded_entry(meta,var);shell.pack(fill='x',pady=(0,3))
    text(meta,'Category',10,MUTED).pack(anchor='w')
    cats=tk.Frame(meta,bg=PANEL);cats.pack(fill='x',pady=(3,0))
    catbuttons={}
    for val in CATEGORIES:
        b=ConceptButton(cats,'Flight' if val=='Ship' else val,lambda v=val:category.set(v),category.get()==val,90)
        b.pack(side='left',fill='x',expand=True,padx=3);catbuttons[val]=b
    def cat_sync(*_):
        for v,b in catbuttons.items():b.accent=category.get()==v;b.draw()
    category.trace_add('write',cat_sync)
    title=tk.Frame(content,bg=BG);title.pack(fill='x',padx=7,pady=(1,3))
    text(title,'ACTION SEQUENCE',13,CYAN,True).pack(side='left')
    total=tk.StringVar()
    tk.Label(title,textvariable=total,bg=BG,fg=CYAN,font=('Segoe UI',10,'bold')).pack(side='right')
    cards=tk.Frame(content,bg=BG);cards.pack(fill='x',padx=3)
    def duration(*_):
        try:
            hold=[float(x['hold'].get()) for x in rows];delay=[float(x['delay'].get()) for x in rows]
            if not all(math.isfinite(x) and x>=0 for x in hold+delay):raise ValueError()
            total.set(f'{sum(hold)+sum(delay[:-1]):.2f} seconds')
        except (ValueError,TypeError):total.set('Check timings')
    def watch(row):
        for k in ('hold','delay'):row[k].trace_add('write',duration)
    for row in rows:watch(row)
    def move(i,delta):
        j=i+delta
        if 0<=j<len(rows):rows[i],rows[j]=rows[j],rows[i];render()
    def remove(i):
        rows.pop(i);render()
    def add():
        if len(rows)>=12:status.set('Maximum 12 actions.');return
        row=new_vars({'delay':0});rows.append(row);watch(row);render()
        popup.after_idle(lambda:canvas.yview_moveto(1))
    def render():
        for widget in cards.winfo_children():widget.destroy()
        for i,row in enumerate(rows):
            card=tk.Frame(cards,bg=PANEL,padx=12,pady=5);card.pack(fill='x',pady=3)
            rounded_chrome(card,radius=12,accent=True)
            top=tk.Frame(card,bg=PANEL);top.pack(fill='x')
            text(top,f'ACTION  {i+1:02d}',11,CYAN,True).pack(side='left')
            for caption,fn,allowed in [('Remove',lambda n=i:remove(n),True),('Down',lambda n=i:move(n,1),i<len(rows)-1),('Up',lambda n=i:move(n,-1),i>0)]:
                if allowed:
                    b=ConceptButton(top,caption,fn,False,62);b.configure(height=24);b.pack(side='right',padx=2)
                else:text(top,caption,9,'#526b7d').pack(side='right',padx=9)
            text(card,'Action description',9,MUTED).pack(anchor='w')
            field,_=rounded_entry(card,row['name']);field.pack(fill='x',pady=(1,2))
            timing=tk.Frame(card,bg=PANEL);timing.pack(fill='x')
            for col,(key,caption) in enumerate((('binding','Keybind / mouse'),('hold','Hold (sec)'),('delay','Delay after (sec)'))):
                f=tk.Frame(timing,bg=PANEL);f.grid(row=0,column=col,sticky='ew',padx=(0,5))
                timing.columnconfigure(col,weight=1,uniform='step')
                text(f,caption,9,MUTED).pack(anchor='w')
                field,_=rounded_entry(f,row[key]);field.pack(fill='x',pady=(2,0))
        duration()
    ConceptButton(content,'+ Add another action',add,False,180).pack(fill='x',padx=6,pady=4)
    tk.Checkbutton(footer,text='Require spoken confirmation',variable=confirm,bg=BG,fg=FG,selectcolor=DEEP,
                   activebackground=BG,activeforeground=CYAN,font=('Segoe UI',11)).pack(anchor='w',padx=8,pady=(0,3),before=buttons)
    text(content,'Delay is between actions; final delay is ignored.',9,MUTED).pack(anchor='w',padx=9,pady=(0,8))
    def data():return [{k:v.get() for k,v in row.items()} for row in rows]
    def test():
        try:
            validate_sequence(data(),parse_action_binding)
            status.set('Sequence validated. No game keys were sent.')
        except ValueError as exc:status.set(str(exc))
    def save():
        try:saved=save_sequence(config,cid,name.get(),aliases.get(),category.get(),confirm.get(),data(),parse_action_binding)
        except ValueError as exc:messagebox.showerror('Multi-action command',str(exc),parent=popup);return
        app.selected_binding_id=saved
        app._persist();app.command_search_var.set('');app.category_filter_var.set(category.get())
        app._refresh_commands();app._refresh_key_status();app._restart_command_vocabulary()
        app.log('SAVED MULTI-ACTION COMMAND: '+name.get())
        popup.destroy()
    ConceptButton(buttons,'Cancel',popup.destroy,False,90).pack(side='left',fill='x',expand=True,padx=3)
    ConceptButton(buttons,'Validate sequence',test,False,140).pack(side='left',fill='x',expand=True,padx=3)
    ConceptButton(buttons,'Save command',save,True,130).pack(side='left',fill='x',expand=True,padx=3)
    popup._sequence_preview=dict(rows=rows,name=name,aliases=aliases,category=category,confirm=confirm,
                                render=render,add=add,remove=remove,move=move,test=test,save=save,data=data,
                                duration=total,status=status,watch=watch,new_vars=new_vars)
    render()
    return popup


