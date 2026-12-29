import tkinter as tk

from tkinter import ttk

from pathlib import Path

import dashboard as ui

from live_palette import paint

from epic_premium_ui import plate, button as face

from PIL import Image,ImageTk

def text(parent,value,n=10,color=None,bold=False,**kw):
    return tk.Label(parent,text=value,bg=parent.cget('bg'),fg=color or ui.TEXT,
                    font=('Segoe UI',n,'bold' if bold else 'normal'),anchor='w',**kw)

def button(app,parent,title,fn,accent=False):
    if title in ('Open update controls',):
        original=fn
        def fn():
            app.sound.play('click')
            return original()
    b=app.button(parent,title,fn)
    b.configure(font=('Segoe UI',9,'bold'),padx=11,pady=6)
    face(b,accent=accent)
    return b

def card(parent):
    from PIL import ImageDraw
    f=tk.Frame(parent,bg=ui.PANEL,padx=14,pady=12,bd=0,highlightthickness=0)
    field=tk.Canvas(f,bg=parent.cget('bg'),bd=0,highlightthickness=0,takefocus=False)
    field._nexus_decor=True
    field.place(x=0,y=0,relwidth=1,relheight=1,bordermode='outside')
    tk.Misc.lower(field)
    tile=field.create_image(0,0,anchor='nw')
    def draw(e=None):
        if not field.winfo_exists():return
        w,h=f.winfo_width(),f.winfo_height()
        if w<24 or h<24:return
        bg,fill,edge=tuple(paint(x) for x in (parent.cget('bg'),ui.PANEL,ui.EDGE))
        key=(w,h,bg,fill,edge)
        if getattr(field,'_signature',None)==key:return
        field._signature=key
        scale=2
        image=Image.new('RGB',(w*scale,h*scale),bg)
        ImageDraw.Draw(image).rounded_rectangle((1,1,w*scale-2,h*scale-2),radius=12*scale,fill=fill,outline=edge,width=scale)
        photo=ImageTk.PhotoImage(image.resize((w,h),Image.Resampling.LANCZOS),master=field)
        field.itemconfigure(tile,image=photo)
        field._photo=photo
        tk.Misc.lower(field)
    field._theme_render=draw
    f.bind('<Configure>',draw,add='+')
    f.bind('<Map>',draw,add='+')
    f.after_idle(draw)
    return f

def fit_columns(host, items, threshold=720):
    def fit(event):
        compact=event.width<threshold
        if compact==getattr(host,'_sg_two_cols_compact',None):return
        host._sg_two_cols_compact=compact
        for i,w in enumerate(items):
            w.grid(row=i if compact else 0,column=0 if compact else i,
                   sticky='new',padx=(0,0 if compact or i else 7),pady=(0,9))
        for i in range(len(items)):host.columnconfigure(i,weight=1 if not compact or i==0 else 0,
                                                        uniform='' if compact else 'glass')
    host.bind('<Configure>',fit,add='+')
    for i,w in enumerate(items):w.grid(row=i,column=0,sticky='new',pady=(0,9))
    host.columnconfigure(0,weight=1)

def section_title(f,label):
    text(f,label,16,bold=True).pack(fill='x',pady=(0,6))
