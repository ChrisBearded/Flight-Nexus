"""Serenity Companion modern sci-fi UI skin, preserving v0.1.11 command logic.
No game input, speech engine, storage, or joystick APIs are changed here.
"""
import math
import sys
from pathlib import Path
import random
import time
import tkinter as tk
from tkinter import ttk
from live_palette import paint

BG = '#060f19'
SIDEBAR = '#07141f'
PANEL = '#0b1c29'
PANEL2 = '#123047'
DEEP = '#071621'
CYAN = '#5aeaff'
TEXT = '#e2f3fb'
MUTED = '#97bbd0'
EDGE = '#24627b'
GREEN = '#5aedaa'
GOLD = '#ffcb79'
RED = '#f3a3a6'

def label(parent, caption, size=10, color=TEXT, bold=False, **kwargs):
    return tk.Label(parent, text=caption, bg=parent.cget('bg'), fg=color,
                    font=('Segoe UI', size, 'bold' if bold else 'normal'), **kwargs)

def rounded_chrome(frame, fill=PANEL, radius=12, accent=False):
    """A non-interactive, antialiased plate behind the existing controls."""
    from PIL import Image, ImageDraw, ImageTk, ImageFilter
    plate=tk.Canvas(frame,bg=BG,highlightthickness=0,bd=0,takefocus=False)
    plate._nexus_decor=True
    plate.place(x=0,y=0,relwidth=1,relheight=1,bordermode='outside')
    tk.Misc.lower(plate)
    def render(event=None):
        if not frame.winfo_exists():return
        w,h=frame.winfo_width(),frame.winfo_height()
        if w<18 or h<18:return
        if getattr(plate,'_last_size',None)==(w,h):return
        plate._last_size=(w,h)
        scale=2; W,H=w*scale,h*scale; R=min(radius*scale,(min(W,H)-4)//2)
        im=Image.new('RGB',(W,H),paint(BG))
        d=ImageDraw.Draw(im)
        d.rounded_rectangle((2,2,W-3,H-3),radius=R,fill=paint(fill),outline=paint('#294b62'),width=2)
        if accent:
            glow=Image.new('RGBA',(W,H))
            g=ImageDraw.Draw(glow)
            g.rounded_rectangle((3,3,W-4,H-4),radius=R,outline=paint((48,210,242,155)),width=3)
            glow=glow.filter(ImageFilter.GaussianBlur(5))
            im=Image.alpha_composite(im.convert('RGBA'),glow)
            d=ImageDraw.Draw(im)
            d.line((R+2,3,min(W-R-2,R+230),3),fill=paint('#56d9ef'),width=2)
        plate._paint=ImageTk.PhotoImage(im.resize((w,h),Image.Resampling.LANCZOS))
        plate.delete('all');plate.create_image(0,0,image=plate._paint,anchor='nw')
    def repaint():
        plate._last_size=None
        render()
    plate._theme_render=repaint
    frame.bind('<Configure>',render,add='+')
    frame.after_idle(render)
    return plate

def panel(parent, **kwargs):
    outer = tk.Frame(parent, bg=BG, bd=0, **kwargs)
    inner = tk.Frame(outer, bg=PANEL)
    inner.pack(fill='both', expand=True, padx=8, pady=6)
    rounded_chrome(outer,accent=True)
    return outer, inner

def solid_button(parent, text, callback, accent=False):
    return tk.Button(parent, text=text, command=sound_action(callback, {"START LISTENING":"start","MUTE":"stop"}.get(text,"click")),
                     bg='#14718a' if accent else PANEL2, fg=TEXT,
                     activebackground='#75ffff', activeforeground=BG,
                     relief='flat', bd=0, highlightbackground=EDGE, highlightthickness=1, font=('Segoe UI', 10, 'bold'),
                     cursor='hand2', padx=13, pady=9)

_sound_cache = {}
_sound_failed = False

def play_ui_sound(name='click'):
    global _sound_failed
    if _sound_failed:
        return
    try:
        import pygame
        if not pygame.mixer.get_init():
            pygame.mixer.init()
        if name not in _sound_cache:
            root = Path(getattr(sys, '_MEIPASS', Path(__file__).parent))
            suffix = '.wav'
            _sound_cache[name] = pygame.mixer.Sound(str(root/'assets'/'interface_sfx'/(name+suffix)))
            _sound_cache[name].set_volume(0.35)
        _sound_cache[name].play()
    except Exception:
        _sound_failed = True

def sound_action(callback, name='click'):
    def wrapped():
        play_ui_sound(name)
        return callback()
    return wrapped

def draw_banner(canvas, width, height):
    from module_hero_banner import draw_banner as draw_module_banner
    draw_module_banner(canvas,width,height,'VOICE COMMAND','OFFLINE SPEECH CONTROL / STAR CITIZEN')


class ConceptButton(tk.Canvas):
    def __init__(self,parent,caption,callback,accent=False,width=100):
        super().__init__(parent,width=width,height=34,bg=parent.cget('bg'),highlightthickness=0,takefocus=True,cursor='hand2')
        self.caption=caption; self.callback=callback; self.accent=accent; self.hot=False
        self.bind('<Configure>',self.draw); self.bind('<Enter>',lambda e:self.hover(True)); self.bind('<Leave>',lambda e:self.hover(False))
        self.bind('<FocusIn>',lambda e:self.hover(True)); self.bind('<FocusOut>',lambda e:self.hover(False))
        self.bind('<Button-1>',lambda e:self.activate()); self.bind('<Return>',lambda e:self.activate()); self.bind('<space>',lambda e:self.activate())
    def hover(self,hot):
        self.hot=hot; self.draw()
    def activate(self):
        self.focus_set(); play_ui_sound('click'); self.callback()
    def draw(self,event=None):
        self.delete('all')
        w=self.winfo_width(); h=self.winfo_height()
        if w<4 or h<4:return
        points=(2,10,2,h-10,10,h-2,w-10,h-2,w-2,h-10,w-2,10,w-10,2,10,2)
        fill='#125064' if self.accent else '#102635'
        edge=CYAN if self.accent or self.hot else '#315267'
        from PIL import Image,ImageDraw,ImageTk
        img=Image.new('RGB',(w,h),paint(self.master.cget('bg')))
        m=Image.new('L',(w,h));ImageDraw.Draw(m).rounded_rectangle((1,1,w-2,h-2),radius=7,fill=255)
        grad=Image.new('RGB',(w,h));g=ImageDraw.Draw(grad)
        top=paint((23,119,146) if self.accent else (22,46,63))
        bottom=paint((7,55,76) if self.accent else (8,23,34))
        if getattr(self,'saved_success',False):
            top=(30,143,87);bottom=(10,80,49);edge='#75efab'
        if self.hot:top=tuple(min(255,x+22) for x in top)
        for y in range(h):
            t=y/max(1,h-1)
            g.line((0,y,w,y),fill=tuple(round(a+(b-a)*t) for a,b in zip(top,bottom)))
        img.paste(grad,(0,0),m)
        ImageDraw.Draw(img).rounded_rectangle((1,1,w-2,h-2),radius=7,outline=paint(edge),width=1)
        self._paint=ImageTk.PhotoImage(img)
        self.create_image(0,0,anchor='nw',image=self._paint)
        if self.accent:
            success=getattr(self,'saved_success',False)
            self.create_line(12,4,w-12,4,fill='#b8ffd7' if success else '#b3faff',width=1)
            self.create_line(12,h-4,w-12,h-4,fill='#36b36d' if success else '#258ba5',width=1)
        self.create_text(w/2,h/2,text=self.caption,fill=TEXT,font=('Segoe UI',10,'bold' if self.accent else 'normal'))


def round_native_button(button, accent=False):
    """Sibling overlay: native button repaints cannot cover the rounded face."""
    if hasattr(button,'_rounded_face'):return button._rounded_face
    bg=button.master.cget('bg')
    button.configure(bg=bg,activebackground=bg,relief='flat',bd=0,highlightthickness=0)
    face=ConceptButton(button.master,button.cget('text'),button.invoke,accent,width=100)
    face.configure(takefocus=False)
    face._nexus_decor=True
    original_draw=face.draw
    def draw(e=None):
        if not button.winfo_exists() or not face.winfo_exists():return
        var=button.cget('textvariable')
        face.caption=str(button.getvar(var)) if var else button.cget('text')
        disabled=str(button.cget('state'))=='disabled'
        face.accent=accent and not disabled
        face.saved_success=bool(getattr(button,'_saved_success',False)) and not disabled
        original_draw(e)
        if disabled and face.find_all():
            last=face.find_all()[-1]
            if face.type(last)=='text':face.itemconfigure(last,fill=MUTED)
    face.draw=draw
    def show(e=None):
        if not button.winfo_exists() or not face.winfo_exists() or not button.winfo_ismapped():return
        if not face.winfo_manager():
            face.place(in_=button,x=0,y=0,relwidth=1,relheight=1,bordermode='outside')
        tk.Misc.lift(face)
        face.draw()
    def hide(e=None):
        if face.winfo_exists():face.place_forget()
    def activate():
        if str(button.cget('state'))!='disabled':
            button.focus_set()
            button.invoke()
            button.after_idle(show)
    face.activate=activate
    face.bind('<Configure>',lambda e:face.draw(e))
    for event in ('<Map>','<Configure>','<Expose>'):
        button.bind(event,lambda e:button.after_idle(show),add='+')
    button.bind('<Unmap>',hide,add='+')
    button.bind('<Destroy>',lambda e:face.destroy() if face.winfo_exists() else None,add='+')
    button.bind('<FocusIn>',lambda e:face.hover(True),add='+')
    button.bind('<FocusOut>',lambda e:face.hover(False),add='+')
    face.bind('<Enter>',lambda e:(face.hover(True),tk.Misc.lift(face)))
    button._rounded_face=face
    button.after_idle(show)
    return face



def flash_saved(button, caption, original, milliseconds=1800):
    if not button.winfo_exists():return
    old=getattr(button,'_saved_timer',None)
    if old:
        try:button.after_cancel(old)
        except tk.TclError:pass
    button._saved_success=True
    button.configure(text=caption)
    if hasattr(button,'_rounded_face'):button._rounded_face.draw()
    def reset():
        if button.winfo_exists():
            button._saved_success=False
            button._saved_timer=None
            button.configure(text=original)
            if hasattr(button,'_rounded_face'):button._rounded_face.draw()
    button._saved_timer=button.after(milliseconds,reset)

def bind_save_feedback(button, callback, original, caption):
    def save():
        result=callback()
        if result is True:flash_saved(button,caption,original)
        return result
    button.configure(command=sound_action(save))
    return button

class CommandCards(tk.Canvas):
    # Display layer for the existing Treeview model. Selection uses the same
    # original command IDs and TreeviewSelect event; no new execution path.
    def __init__(self, parent, tree, choose, is_enabled, toggle):
        super().__init__(parent,bg='#081621',highlightthickness=0,takefocus=True,height=355)
        self.tree=tree;self.choose=choose;self.is_enabled=is_enabled
        self.toggle=toggle;self.row_height=38
        self.bind('<Configure>',lambda e:self.redraw())
        self.bind('<Button-1>',self.clicked)
        self.bind('<MouseWheel>',lambda e:(self.yview_scroll(-1 if e.delta>0 else 1,'units'),'break')[-1])
        self.bind('<Up>',lambda e:self.step(-1))
        self.bind('<Down>',lambda e:self.step(1))
        self.bind('<space>',self.toggle_selected)
        self.tree.bind('<<TreeviewSelect>>',lambda e:self.redraw(),add='+')
    def shape(self,x1,y1,x2,y2,fill,outline='',r=7,width=1):
        pts=[x1+r,y1,x2-r,y1,x2,y1,x2,y1+r,x2,y2-r,x2,y2,x2-r,y2,x1+r,y2,x1,y2,x1,y2-r,x1,y1+r,x1,y1]
        return self.create_polygon(pts,smooth=True,splinesteps=12,fill=fill,outline=outline,width=width)
    def clipped(self,value,max_px,font):
        import tkinter.font as tf
        ft=tf.Font(font=font)
        if ft.measure(value)<=max_px:return value
        while value and ft.measure(value+'…')>max_px:value=value[:-1]
        return value+'…'
    def redraw(self):
        if not self.winfo_exists():return
        self.delete('all')
        w=max(150,self.winfo_width())
        rows=self.tree.get_children(); selected=self.tree.selection()
        self.configure(scrollregion=(0,0,w,max(36+len(rows)*self.row_height,self.winfo_height())),yscrollincrement=self.row_height)
        action=int(w*.53);category=int(w*.73);toggle_left=w-80
        self.create_text(34,16,text='Voice phrase',anchor='w',fill='#a5c7da',font=('Segoe UI',10,'bold'))
        self.create_text(action,16,text='Action',anchor='w',fill='#a5c7da',font=('Segoe UI',10,'bold'))
        self.create_text(category,16,text='Category',anchor='w',fill='#a5c7da',font=('Segoe UI',10,'bold'))
        self.create_text(toggle_left+11,16,text='Active',anchor='w',fill='#a5c7da',font=('Segoe UI',10,'bold'))
        self.create_line(8,31,w-8,31,fill='#203d51')
        for n,cid in enumerate(rows):
            name,binding,cat=self.tree.item(cid,'values')
            y=36+n*self.row_height; h=self.row_height-3
            sel=cid in selected
            fill='#103c4d' if sel else ('#0c202e' if n%2==0 else '#091923')
            self.shape(5,y,w-6,y+h,fill,'#53e7ff' if sel else '#173243',r=6)
            if sel:
                self.create_line(11,y+7,11,y+h-7,fill='#8df6ff',width=3)
                self.create_line(16,y+4,min(w-14,action),y+4,fill='#22687a',width=1)
            bound=binding!='Not assigned'
            enabled=self.is_enabled(cid)
            self.create_oval(18,y+12,28,y+22,
                             fill=('#67edc7' if bound else '#526d80') if enabled else '#435361',outline='')
            f=('Segoe UI',10,'bold' if sel else 'normal')
            self.create_text(36,y+h/2,text=self.clipped(name,max(36,action-44),f),anchor='w',
                             fill='#f0faff' if enabled else '#88a0b0',font=f)
            bf=('Segoe UI',9)
            value=self.clipped(binding,max(22,category-action-14),bf)
            if bound:
                self.shape(action-3,y+8,category-8,y+h-8,'#102a3a','#3d6a81',r=5)
            self.create_text(action+2,y+h/2,text=value,anchor='w',fill='#e3f5ff' if bound else '#8aabbd',font=bf)
            self.create_text(category,y+h/2,text=self.clipped(cat,max(20,toggle_left-category-8),bf),anchor='w',
                             fill='#b5d4e4' if enabled else '#7891a1',font=bf)
            # Accessible, clickable ON/OFF switch in every visible command row.
            self.shape(toggle_left,y+6,w-11,y+h-6,
                       '#135b59' if enabled else '#1d2a36',
                       '#5ae2bd' if enabled else '#597082',r=8)
            self.create_text((toggle_left+w-11)/2,y+h/2,text='ON' if enabled else 'OFF',
                             fill='#b2ffe5' if enabled else '#a1b6c3',font=('Segoe UI',9,'bold'))
    def select_id(self,cid):
        self.tree.selection_set(cid); self.tree.focus(cid); self.choose()
        self.redraw()
    def clicked(self,event):
        self.focus_set()
        i=int((self.canvasy(event.y)-36)//self.row_height)
        rows=self.tree.get_children()
        if 0<=i<len(rows):
            cid=rows[i]
            if event.x>=self.winfo_width()-85:
                play_ui_sound('click')
                self.toggle(cid)
                self.redraw()
            else:
                play_ui_sound('click');self.select_id(cid)
    def toggle_selected(self,event=None):
        rows=self.tree.selection()
        if rows:
            play_ui_sound('click');self.toggle(rows[0]);self.redraw()
        return 'break'
    def step(self,offset):
        rows=self.tree.get_children()
        if not rows:return 'break'
        selected=self.tree.selection()
        i=rows.index(selected[0]) if selected and selected[0] in rows else 0
        i=max(0,min(len(rows)-1,i+offset))
        self.select_id(rows[i])
        self.yview_moveto(max(0,(36+i*self.row_height-self.winfo_height()/2)/max(1,36+len(rows)*self.row_height)))
        return 'break'

def animate_concept(self):
    if getattr(self,'_owner_voice_halo',None) is not None:
        from owner_voice_halo import animate
        return animate(self)
    from holographic_mic_owner import animate
    animate(self)


def install_ui(App, module):
    """Patch only Tk widgets and layout; use all original command handlers."""
    original_button = module.button
    module.button = lambda parent, caption, action, color=CYAN: original_button(parent, caption, sound_action(action), color)
    base_build_commands = App._build_commands
    base_build_settings = App._build_settings
    base_refresh_commands = App._refresh_commands

    # Helpers in the original module read these at runtime.
    for key, value in dict(BG=BG,PANEL=PANEL,PANEL2=PANEL2,TEXT=TEXT,
                           MUTED=MUTED,CYAN=CYAN,GOLD=GOLD,RED=RED).items():
        setattr(module,key,value)

    def build_commands(self, parent):
        # Preserve all the original command editors, buttons, and entry bindings.
        base_build_commands(self,parent)
        kids=parent.winfo_children()
        if len(kids)<5:
            return
        intro, treebox, controls, editor, testbar=kids[:5]
        for child in kids[:5]:
            child.pack_forget()
        parent.columnconfigure(0,weight=6,minsize=490)
        parent.columnconfigure(1,weight=4,minsize=450)
        parent.rowconfigure(3,weight=1)
        intro.config(text='Voice Commands',fg='#eef9ff',
                     font=('Segoe UI',16,'bold'))
        intro.grid(row=0,column=0,columnspan=2,sticky='w',padx=12,pady=(5,6))
        searchbar=tk.Frame(parent,bg=PANEL,highlightbackground='#294d64',highlightthickness=1)
        searchbar.grid(row=1,column=0,sticky='ew',padx=(12,7),pady=(0,3))
        self.category_filter_var=tk.StringVar(value='All')
        search_line=tk.Frame(searchbar,bg=PANEL)
        search_line.pack(fill='x',padx=8,pady=(4,2))
        label(search_line,'Search',size=10,color=MUTED).pack(side='left',padx=(0,8))
        self.command_search_var=tk.StringVar()
        tk.Entry(search_line,textvariable=self.command_search_var,bg=DEEP,fg=TEXT,insertbackground=TEXT,
                 relief='flat',font=('Segoe UI',11),highlightbackground=EDGE,highlightthickness=1).pack(side='left',fill='x',expand=True,ipady=5)
        self.command_search_var.trace_add('write',lambda *_:self._refresh_commands())
        label(searchbar,'COMMAND CATEGORY',size=9,color=CYAN,bold=True).pack(anchor='w',padx=9,pady=(3,0))
        filters=tk.Frame(searchbar,bg=PANEL)
        filters.pack(fill='x',padx=6,pady=(2,3))
        self.category_tabs={}
        def select_category(value):
            self.category_filter_var.set(value)
            self._refresh_commands()
        for value,caption in (('All','All'),('Ship','Flight'),('FPS','FPS'),('Universal','Universal')):
            tab=ConceptButton(filters,caption,lambda v=value:select_category(v),value=='All',64)
            tab.pack(side='left',fill='x',expand=True,padx=2)
            self.category_tabs[value]=tab
        def sync_category_tabs(*_):
            for value,tab in self.category_tabs.items():
                tab.accent=self.category_filter_var.get()==value
                tab.draw()
        self.category_filter_var.trace_add('write',sync_category_tabs)
        seqrow=tk.Frame(searchbar,bg=PANEL);seqrow.pack(fill='x',padx=6,pady=(2,4))
        ConceptButton(seqrow,'+ Multi-action',lambda:self._open_sequence_editor(False),True,115).pack(side='left',expand=True,fill='x',padx=2)
        ConceptButton(seqrow,'Edit sequence',lambda:self._open_sequence_editor(True),False,106).pack(side='left',expand=True,fill='x',padx=2)
        ConceptButton(seqrow,'Cancel active',self.sequences.cancel,False,100).pack(side='left',expand=True,fill='x',padx=2)
        treebox.configure(bg=PANEL,highlightbackground='#294d64',highlightthickness=1)
        treebox.grid(row=3,column=0,sticky='nsew',padx=(12,7),pady=(0,8),ipadx=4,ipady=4)
        self.tree.configure(columns=('command','binding','category'))
        self.tree.heading('command',text='Voice phrase')
        self.tree.heading('category',text='Category')
        self.tree.column('category',width=84,minwidth=65,stretch=True)
        self.tree.tag_configure('even',background='#0b202e')
        self.tree.tag_configure('odd',background='#0e2635')
        self.tree.heading('binding',text='Action')
        # The old Treeview remains the authoritative selection/data object.
        for w in treebox.winfo_children():w.pack_forget()
        self.command_cards=CommandCards(
            treebox,self.tree,self._select_command,
            lambda cid:module.command_enabled(self.config_data,cid),
            self._toggle_command_enabled)
        cards_scroll=ttk.Scrollbar(treebox,orient='vertical',command=self.command_cards.yview,style='Nexus.Vertical.TScrollbar')
        self.command_cards.configure(yscrollcommand=cards_scroll.set)
        cards_scroll.pack(side='right',fill='y')
        self.command_cards.pack(side='left',fill='both',expand=True)
        treebox.configure(height=360)
        self.command_cards.bind('<Map>',lambda e:self.command_cards.redraw())
        self.tree.column('command',width=250,minwidth=160,stretch=True)
        self.tree.column('binding',width=110,minwidth=80,stretch=True)
        editor.configure(highlightbackground='#345a73',highlightthickness=1,padx=10,pady=6)
        for child in editor.winfo_children():
            if child.winfo_manager()=='grid':
                child.grid_configure(row=int(child.grid_info()['row'])+1)
        label(editor,'Edit Command',size=16,color=TEXT,bold=True).grid(row=0,column=0,columnspan=3,sticky='w',padx=5,pady=(0,6))
        editor.grid(row=1,column=1,rowspan=3,sticky='nsew',padx=(7,12),pady=(0,8))
        controls.configure(bg=BG)
        controls.grid(row=2,column=0,sticky='ew',padx=(12,7),pady=(0,3))
        parts=controls.winfo_children()
        if len(parts)>3:
            parts[-1].pack_forget()
        for b,caption in zip(parts[:3],('+ Add command','Delete custom','Detect joystick')):
            b.config(text=caption,font=('Segoe UI',9),padx=8,pady=5)
        testbar.grid(row=4,column=0,columnspan=2,sticky='ew',padx=12,pady=(4,12))
        # Compact editor fields for two-column view.
        self.binding_field.config(width=18)
        self.alias_field.config(width=26)
        self.cmd_name.config(width=20,readonlybackground=DEEP,disabledforeground=MUTED,highlightbackground=EDGE,highlightthickness=1)
        for field in (self.binding_field,self.alias_field):
            field.config(highlightbackground=EDGE,highlightthickness=1)
        category_row=tk.Frame(editor,bg=PANEL)
        label(category_row,'COMMAND CATEGORY',size=9,color=CYAN,bold=True).pack(side='left',padx=5)
        ttk.Combobox(category_row,textvariable=self.command_category_var,values=module.CATEGORIES,
            state='readonly',width=12).pack(side='left',padx=5,pady=4)
        last=max(int(w.grid_info().get('row',0)) for w in editor.winfo_children() if w.winfo_manager()=='grid')
        category_row.grid(row=last+1,column=0,columnspan=3,sticky='ew',padx=5,pady=5)
        hold_row=tk.Frame(editor,bg=PANEL)
        tk.Checkbutton(hold_row,text='Hold Until Stopped (one key or modifier)',variable=self.hold_enabled_var,
            bg=PANEL,fg=TEXT,selectcolor=DEEP,activebackground=PANEL,activeforeground=CYAN).pack(anchor='w')
        label(hold_row,'Stop phrase (e.g. stop walking)',size=9,color=CYAN).pack(anchor='w')
        tk.Entry(hold_row,textvariable=self.hold_stop_var,bg=DEEP,fg=TEXT,insertbackground=TEXT,width=22).pack(fill='x',padx=5,pady=3)
        label(hold_row,'5-minute safety limit; releases when game loses focus.',size=9,color=MUTED,wraplength=300,justify='left').pack(anchor='w')
        tk.Label(hold_row,textvariable=self.hold_status_var,bg=PANEL,fg=CYAN).pack(anchor='w')
        module.button(hold_row,'RELEASE HELD KEY',self.holds.stop_all,RED).pack(anchor='w',pady=3)
        hold_row.grid(row=last+2,column=0,columnspan=3,sticky='ew',padx=5,pady=5)
        # Reflow original widgets into a vertical, readable editor. No new command handlers.
        old={w:dict(w.grid_info()) for w in editor.winfo_children() if w.winfo_manager()=='grid'}
        rows={}
        for w,info in old.items(): rows.setdefault(int(info['row']),[]).append(w)
        for w in old:w.grid_forget()
        editor.columnconfigure(0,weight=1,minsize=0)
        editor.columnconfigure(1,weight=0,minsize=0)
        editor.columnconfigure(2,weight=0,minsize=0)
        order=[0,1,2,3,last+1,4,8,5,6,last+2,7,9]
        for row in sorted(rows):
            if row not in order:order.append(row)
        # Group the existing widgets into a purpose-built editing workspace.
        n=0
        advanced=[]
        advanced_rows={5,6,last+2,7,9}
        editor.configure(padx=15,pady=10)
        def section(caption, detail=None):
            nonlocal n
            h=label(editor,caption,size=9,color=CYAN,bold=True)
            h.grid(row=n,column=0,columnspan=3,sticky='ew',padx=5,pady=(9,2))
            h.configure(anchor='w')
            n+=1
            if detail:
                sub=label(editor,detail,size=9,color=MUTED,anchor='w',justify='left',wraplength=350)
                sub.grid(row=n,column=0,columnspan=3,sticky='ew',padx=5,pady=(0,4))
                n+=1
        for oldrow in order:
            if oldrow==1: section('01  /  COMMAND IDENTITY')
            if oldrow==2: section('02  /  INPUT ACTION')
            if oldrow==3: section('03  /  VOICE TRIGGERS')
            if oldrow==last+1: section('04  /  SCOPE & BEHAVIOR')
            if oldrow==8: section('APPLY CHANGES')
            for w in rows.get(oldrow,[]):
                if isinstance(w,tk.Label):
                    w.configure(wraplength=350,justify='left',anchor='w')
                    if oldrow==0:
                        w.configure(text='Edit Command',font=('Segoe UI',19,'bold'))
                    elif oldrow not in advanced_rows:
                        w.configure(fg=MUTED,font=('Segoe UI',10))
                if isinstance(w,tk.Checkbutton):w.configure(wraplength=350,justify='left')
                if isinstance(w,tk.Entry):
                    w.configure(bg='#102b3c',relief='flat',highlightbackground='#30566e',highlightcolor=CYAN,highlightthickness=1)
                    w.grid(row=n,column=0,columnspan=3,sticky='ew',padx=5,pady=(0,4),ipady=5)
                elif isinstance(w,tk.Button):
                    w.configure(bg='#163b50',fg=TEXT,activebackground='#24637c',relief='flat',bd=0,font=('Segoe UI',10,'bold'),pady=6)
                    w.grid(row=n,column=0,columnspan=3,sticky='ew',padx=5,pady=(1,4))
                else:
                    w.grid(row=n,column=0,columnspan=3,sticky='ew' if isinstance(w,tk.Frame) else 'w',padx=5,pady=1)
                if oldrow==8 and isinstance(w,tk.Frame):
                    for action in w.winfo_children():
                        if isinstance(action,tk.Button) and 'SAVE' in action.cget('text'):
                            action.configure(text='Save command',bg='#107a94',fg='#f1fcff',activebackground='#229db8',
                                             activeforeground='#ffffff',font=('Segoe UI',11,'bold'),padx=16,pady=8,relief='flat',bd=0)
                            action.pack_configure(fill='x',expand=True)
                            bind_save_feedback(action,self._save_command,'Save command','Command saved')
                        elif isinstance(action,tk.Button):
                            action.configure(text='Stop repeats',font=('Segoe UI',9),padx=8,pady=7,relief='flat',bd=0)
                if oldrow in advanced_rows:advanced.append(w)
                n+=1
        # Keep the original controls alive and preserve their variables and event bindings.
        toggle=tk.Button(editor,text='Advanced actions  +',bg=PANEL2,fg=CYAN,
                         activebackground='#164357',activeforeground=TEXT,relief='flat',bd=0,
                         font=('Segoe UI',10,'bold'),cursor='hand2',pady=7)
        for w in advanced:
            info=w.grid_info();w.grid_configure(row=int(info['row'])+1)
        first=min(int(w.grid_info()['row']) for w in advanced)
        toggle.grid(row=first-1,column=0,columnspan=3,sticky='ew',padx=5,pady=8)
        self._concept_advanced=advanced
        self._concept_advanced_open=False
        def toggle_advanced():
            self._concept_advanced_open=not self._concept_advanced_open
            toggle.configure(text='Advanced actions  -' if self._concept_advanced_open else 'Advanced actions  +')
            if hasattr(toggle,'_rounded_face'):
                toggle._rounded_face.caption=toggle.cget('text');toggle._rounded_face.draw()
            for w in advanced:
                if self._concept_advanced_open:w.grid()
                else:w.grid_remove()
        toggle.configure(command=sound_action(toggle_advanced))
        self._concept_advanced_toggle=toggle
        def round_editor_controls(parent):
            for child in parent.winfo_children():
                if isinstance(child,tk.Button):
                    round_native_button(child,accent='save' in child.cget('text').lower())
                elif isinstance(child,tk.Frame):
                    round_editor_controls(child)
        round_editor_controls(editor)
        for card,fill in ((searchbar,PANEL),(treebox,PANEL),(editor,PANEL)):
            card.configure(highlightthickness=0)
            rounded_chrome(card,fill=fill,radius=13,accent=card is editor)
        self.command_cards.pack_configure(padx=(7,3),pady=6)
        cards_scroll.pack_configure(padx=(0,7),pady=9)

    def section_card(parent, title, description=None):
        card=tk.Frame(parent,bg=PANEL,padx=14,pady=12)
        rounded_chrome(card,radius=14)
        label(card,title,size=13,color=CYAN,bold=True).pack(fill='x',anchor='w',pady=(0,5))
        if description:
            hint=label(card,description,size=9,color=MUTED,justify='left',anchor='w',wraplength=300)
            hint.pack(fill='x',anchor='w',pady=(0,7))
            card.bind('<Configure>',lambda e:hint.configure(wraplength=max(180,e.width-36)),add='+')
        return card

    def round_input(parent,var=None,value=None):
        shell=tk.Frame(parent,bg=PANEL,height=36)
        shell.pack_propagate(False)
        rounded_chrome(shell,fill=DEEP,radius=10)
        kw={'textvariable':var} if var is not None else {}
        entry=tk.Entry(shell,bg=DEEP,fg=TEXT,insertbackground=TEXT,selectbackground='#19546c',
                       relief='flat',bd=0,font=('Segoe UI',11),**kw)
        if value is not None:entry.insert(0,value)
        entry.pack(fill='both',expand=True,padx=10,pady=7)
        return shell,entry

    def premium_action(parent,caption,fn,accent=False):
        b=solid_button(parent,caption,fn,accent)
        round_native_button(b,accent)
        return b

    def hint(parent,caption,color=MUTED):
        w=label(parent,caption,size=9,color=color,justify='left',anchor='w',wraplength=280)
        w.pack(fill='x',pady=(4,6))
        parent.bind('<Configure>',lambda e:w.configure(wraplength=max(180,e.width-24)),add='+')
        return w

    def toggle_setting(parent,caption,var):
        # Native checkbutton retains keyboard support and its original variable.
        w=tk.Checkbutton(parent,text=caption,variable=var,bg=PANEL,fg=TEXT,
                        activebackground=PANEL,activeforeground=CYAN,selectcolor=DEEP,
                        font=('Segoe UI',10),anchor='w',justify='left',wraplength=250,
                        highlightthickness=0,pady=5)
        w.pack(fill='x',anchor='w')
        parent.bind('<Configure>',lambda e:w.configure(wraplength=max(170,e.width-45)),add='+')
        return w

    def build_settings(self,parent):
        label(parent,'SETTINGS',size=19,color=TEXT,bold=True).pack(anchor='w',padx=12,pady=(8,2))
        label(parent,'Configure recognition, input safety and ship door feedback.',color=MUTED,size=10).pack(anchor='w',padx=12,pady=(0,10))
        grid=tk.Frame(parent,bg=BG);grid.pack(fill='both',expand=True,padx=6)
        mic=section_card(grid,'01  /  MICROPHONE & LOCAL SPEECH','Recognition runs locally after the one-time model download.')
        label(mic,'Wake phrase',color=MUTED).pack(anchor='w',pady=(4,2))
        shell,self.wake_field=round_input(mic,value=self.config_data.get('wake_word','serenity'))
        shell.pack(fill='x')
        hint(mic,'Restart listening after changing the wake phrase. Donny and Donnie match automatically.')
        label(mic,'Alternate wake spellings (optional)',color=MUTED).pack(anchor='w',pady=(4,2))
        shell,self.wake_alias_field=round_input(mic,value=', '.join(x for x in self.config_data.get('wake_aliases',[]) if isinstance(x,str)))
        shell.pack(fill='x')
        hint(mic,'Whisper English only. Add up to five exact alternate spellings, separated by commas.')
        label(mic,'Input device',color=MUTED).pack(anchor='w',pady=(4,2))
        self.mic_var=tk.StringVar()
        self.mic_select=ttk.Combobox(mic,textvariable=self.mic_var,state='readonly')
        self.mic_select.pack(fill='x')
        actions=tk.Frame(mic,bg=PANEL);actions.pack(fill='x',pady=6)
        premium_action(actions,'Refresh devices',self._refresh_mics).pack(side='left',fill='x',expand=True,padx=(0,3))
        premium_action(actions,'Test microphone',self._test_mic).pack(side='left',fill='x',expand=True,padx=(3,0))
        label(mic,'Microphone sensitivity (gain in dB)',color=MUTED).pack(anchor='w',pady=(8,0))
        self.mic_gain_scale=tk.Scale(mic,from_=0,to=12,resolution=1,orient='horizontal',variable=self.mic_gain_var,
                 bg=PANEL,fg=TEXT,highlightthickness=0,troughcolor=PANEL2,activebackground=CYAN,length=180)
        self.mic_gain_scale.pack(fill='x')
        hint(mic,'Gain adjusts live. Save settings to keep it. Only Flight Nexus audio is amplified.')
        from mic_meter_ui import add_meter
        add_meter(self,mic,premium_action)
        hint(mic,'Speak normally; aim for peaks from -12 to -6 dBFS. Mute listening before starting calibration.')
        label(mic,'Speech recognition engine',color=MUTED).pack(anchor='w',pady=(8,2))
        self.engine_select=ttk.Combobox(mic,textvariable=self.engine_var,values=('whisper-en','whisper-es','whisper-auto','sherpa','vosk','hybrid-preview','hybrid-light-trial','hybrid-sequence-trial','hybrid-hold-trial','hybrid'),state='readonly')
        self.engine_select.pack(fill='x')
        hint(mic,'Whisper English: live game commands (game focus required). Spanish/auto and Sherpa: speech preview. Vosk: live commands. Mute before switching.')
        label(mic,'Offline speech model (Vosk)',color=MUTED).pack(anchor='w',pady=(5,2))
        self.model_var=tk.StringVar(value=self.config_data.get('model_path') or str(module.model_folder()))
        shell,_=round_input(mic,self.model_var);shell.pack(fill='x')
        premium_action(mic,'Browse model folder',self._browse_model).pack(fill='x',pady=(6,3))
        premium_action(mic,'Download English model (~40 MB)',self._download_model).pack(fill='x',pady=(3,2))
        safety=section_card(grid,'02  /  INPUT SAFETY','Choose how recognition and Windows key output behave.')
        toggle_setting(safety,'Test mode: recognize and log without sending game keys',self.test_var)
        hint(safety,'To send game commands, turn off Test mode and save settings.',GOLD)
        toggle_setting(safety,'Only send keys while Star Citizen is the foreground window',self.game_var)
        toggle_setting(safety,'Play activation tone when the wake phrase is heard',self.chime_var)
        toggle_setting(safety,'Command execution tone',self.execution_tone_var)
        hint(safety,'Replay the activation sound once when a spoken command successfully sends input. No tone for blocked or test-mode input.')
        label(safety,'Activation sound volume',color=MUTED).pack(anchor='w',pady=(9,0))
        tk.Scale(safety,from_=0,to=100,orient='horizontal',variable=self.activation_volume_var,bg=PANEL,fg=TEXT,highlightthickness=0,troughcolor=PANEL2,activebackground=CYAN,length=180).pack(fill='x')
        ttk.Button(safety,text='Preview activation sound',command=self._play_activation).pack(fill='x',pady=(3,6))
        ttk.Button(safety,text='Preview confirmation accepted',command=self._play_confirmation_accepted).pack(fill='x',pady=(3,6))

        label(safety,'Minimum wake confidence',color=MUTED).pack(anchor='w',pady=(9,0))
        tk.Scale(safety,from_=30,to=95,orient='horizontal',variable=self.confidence_var,bg=PANEL,
                 fg=TEXT,highlightthickness=0,troughcolor=PANEL2,activebackground=CYAN,length=180).pack(fill='x')
        hint(safety,'Lower = more responsive; higher = fewer false wakes.')
        label(safety,'Windows key output',color=MUTED).pack(anchor='w',pady=(5,2))
        ttk.Combobox(safety,textvariable=self.keyboard_method_var,values=('scancode','virtual'),state='readonly').pack(fill='x')
        hint(safety,'Scancode recommended for games; virtual = legacy compatibility.')
        premium_action(safety,'Test Windows key output',self._test_key_output).pack(fill='x',pady=(4,2))
        hint(safety,'Safe app test: sends a harmless G to the Companion itself, not the game. Commands and confirmations appear in Recent Activity.')
        overlay=section_card(grid,'03  /  SHIP DOOR FEEDBACK')
        # The original door-overlay builder and settings variables remain authoritative.
        module.door_overlay.add_settings(self,overlay)
        for w in overlay.winfo_children():
            if isinstance(w,tk.Label) and w.cget('text')=='SHIP DOOR COMMAND OVERLAY':
                w.pack_forget()
            elif isinstance(w,tk.Checkbutton):
                w.configure(wraplength=275,justify='left',anchor='w')
                overlay.bind('<Configure>',lambda e,x=w:x.configure(wraplength=max(180,e.width-40)),add='+')
            elif isinstance(w,tk.Scale):
                w.configure(activebackground=CYAN,troughcolor=PANEL2)
                w.pack_configure(fill='x')
            elif isinstance(w,tk.Frame):
                for b in w.winfo_children():
                    if isinstance(b,tk.Button):
                        round_native_button(b)
                        b.pack_configure(fill='x',expand=True,ipadx=5,ipady=4)
        natural=section_card(self.chain_page.inner,'NATURAL COMMAND CHAINING','Speak once, combine commands naturally, and wait for the silence window.')
        natural.pack(fill='x',padx=10,pady=(6,4))
        toggle_setting(natural,'Enable natural command chaining (experimental)',self.dynamic_chain_var)
        label(natural,'Speech pause tolerance (seconds)',color=MUTED).pack(anchor='w',pady=(6,0))
        tk.Scale(natural,from_=.5,to=5,resolution=.1,orient='horizontal',variable=self.speech_pause_var,
                 bg=PANEL,fg=TEXT,troughcolor=PANEL2,highlightthickness=0,length=240).pack(fill='x')
        hint(natural,'Cortana waits for this much silence before processing the complete request.')
        label(natural,'Delay between actions (seconds)',color=MUTED).pack(anchor='w',pady=(5,0))
        tk.Scale(natural,from_=.1,to=2,resolution=.1,orient='horizontal',variable=self.chain_delay_var,
                 bg=PANEL,fg=TEXT,troughcolor=PANEL2,highlightthickness=0,length=240).pack(fill='x')
        hint(natural,'Up to eight commands per request. Save and restart listening after changing recognition settings.')
        chain_save=section_card(self.chain_page.inner,'APPLY CHANGES','Save the same Voice Command profile, then restart listening if needed.')
        chain_save.pack(fill='x',padx=10,pady=(6,12))
        self._chain_save_settings=premium_action(chain_save,'Save all settings',self._save_options,True)
        bind_save_feedback(self._chain_save_settings,self._save_options,'Save all settings','All settings saved')
        self._chain_save_settings.pack(fill='x',pady=3)
        save=section_card(parent,'APPLY CHANGES','Changes are stored in your existing Voice Command profile.')
        save.pack(fill='x',padx=10,pady=(6,12))
        self._premium_save_settings=premium_action(save,'Save all settings',self._save_options,True)
        bind_save_feedback(self._premium_save_settings,self._save_options,'Save all settings','All settings saved')
        self._premium_save_settings.pack(fill='x',pady=(3,1))
        premium_action(save,'About Voice Command',lambda:self.navigate(self.about_page)).pack(fill='x',pady=(5,1))
        self._premium_settings_cards=(mic,safety,overlay)
        self._premium_chain_card=natural
        def reflow(event=None):
            width=grid.winfo_width()
            if width<50:return
            wide=width>=720
            if getattr(grid,'_wide',None)==wide:return
            grid._wide=wide
            for w in (mic,safety,overlay):w.grid_forget()
            grid.columnconfigure(0,weight=1,uniform='settings')
            grid.columnconfigure(1,weight=1 if wide else 0,uniform='settings' if wide else '')
            mic.grid(row=0,column=0,sticky='nsew',padx=4,pady=4)
            safety.grid(row=0 if wide else 1,column=1 if wide else 0,sticky='nsew',padx=4,pady=4)
            overlay.grid(row=1 if wide else 2,column=0,columnspan=2 if wide else 1,sticky='nsew',padx=4,pady=4)
        grid.bind('<Configure>',reflow);grid.after_idle(reflow)
        # Initial layout provides a requested height before first mapping.
        mic.grid(row=0,column=0,sticky='nsew',padx=4,pady=4)
        safety.grid(row=1,column=0,sticky='nsew',padx=4,pady=4)
        overlay.grid(row=2,column=0,sticky='nsew',padx=4,pady=4)
        grid.columnconfigure(0,weight=1)

    def build_ui(self):
        self.title('Voice Command - Recognition Preview v0.4')
        self.geometry('1580x880')
        self.minsize(1100,680)
        self.configure(bg=BG)
        style=ttk.Style(self)
        style.configure('Hidden.TNotebook',background=BG,borderwidth=0)
        style.layout('Hidden.TNotebook.Tab', [])
        style.configure('Treeview',background=DEEP,foreground=TEXT,fieldbackground=DEEP,
                        rowheight=39,borderwidth=0,font=('Segoe UI',11))
        style.configure('Treeview.Heading',background=PANEL2,foreground=CYAN,
                        font=('Segoe UI',10,'bold'),relief='flat')
        style.map('Treeview',background=[('selected','#12516a')],
                  foreground=[('selected','#ffffff')])
        style.configure('TCombobox',fieldbackground=DEEP,background=PANEL2,foreground=TEXT,arrowcolor=CYAN,bordercolor=EDGE,lightcolor=EDGE,darkcolor=EDGE,padding=5)
        style.map('TCombobox',fieldbackground=[('readonly',DEEP)],foreground=[('readonly',TEXT)],selectbackground=[('readonly',PANEL2)],selectforeground=[('readonly',TEXT)])
        style.configure('Hidden.TNotebook',bordercolor=BG,lightcolor=BG,darkcolor=BG)
        style.configure('Treeview',bordercolor=EDGE,lightcolor=EDGE,darkcolor=EDGE)
        self.option_add('*TCombobox*Listbox.background',DEEP)
        self.option_add('*TCombobox*Listbox.foreground',TEXT)
        self.option_add('*TCombobox*Listbox.selectBackground','#12516a')

        banner=tk.Canvas(self,height=74,bg=BG,highlightthickness=0)
        self._owner_halo_banner=banner
        banner.pack(side='top',fill='x')
        banner.bind('<Configure>',lambda e:draw_banner(banner,e.width,e.height))
        top=self.winfo_toplevel()
        def close_from_banner(event=None):
            callback=top.protocol('WM_DELETE_WINDOW')
            if callback:top.tk.call(callback)
            else:top.destroy()
        top.bind('<<NexusCloseRequested>>',close_from_banner)

        outer=tk.Frame(self,bg=BG)
        outer.pack(side='top',fill='both',expand=True,padx=11,pady=(10,4))
        content=tk.Frame(outer,bg=BG)
        content.pack(side='left',fill='both',expand=True)

        hero_border,hero=panel(content)
        hero_border.pack(fill='x',pady=(0,6))
        self.orb=tk.Canvas(hero,width=78,height=78,bg=PANEL,highlightthickness=0)
        self.orb.pack(side='left',padx=(18,10),pady=10)
        hero_text=tk.Frame(hero,bg=PANEL)
        hero_text.pack(side='left',fill='x',expand=True,pady=2)
        self.wake_label = tk.StringVar(value='LISTENING FOR  '+self.config_data.get('wake_word','serenity').upper())
        wake_heading=tk.Label(hero_text,textvariable=self.wake_label,bg=PANEL,fg=CYAN,font=('Segoe UI',16,'bold'))
        wake_heading.pack(anchor='w')
        self._owner_wake_heading=wake_heading
        hybrid_hint=tk.Label(hero_text,bg=PANEL,fg=MUTED,anchor='w',justify='left',
                             wraplength=405,font=('Segoe UI',9))
        def refresh_hybrid_hint(*_):
            if not hybrid_hint.winfo_exists():return
            engine=self.engine_var.get()
            if engine not in ('hybrid-preview','hybrid-light-trial','hybrid-sequence-trial','hybrid-hold-trial','hybrid'):
                hybrid_hint.pack_forget()
                return
            wake=str(self.config_data.get('wake_word') or 'Serenity').capitalize()
            hybrid_hint.configure(text=f'Single: "{wake}, engines on"\nSequence: "{wake}, sequence engines on then open doors"')
            if engine=='hybrid-light-trial':
                hybrid_hint.configure(text=f'Local trial: "{wake}, lights on" (one L keypress)\nStar Citizen must be focused. Sequences and holds are locked.')
            elif engine=='hybrid-sequence-trial':
                hybrid_hint.configure(text=f'Local trial: "{wake}, sequence engines on then open doors"\nOne run; Star Citizen must stay focused.')
            elif engine=='hybrid-hold-trial':
                hybrid_hint.configure(text=f'Local trial: "{wake}, engage afterburner" / "{wake}, disengage afterburner"\nOne hold, 6-second limit; releasing also works on mute or focus loss.')
            if hybrid_hint.winfo_manager()!='pack':
                hybrid_hint.pack(anchor='w',fill='x',after=wake_heading,pady=(2,4))
        self.refresh_hybrid_hint=refresh_hybrid_hint
        self.engine_var.trace_add('write',refresh_hybrid_hint)
        refresh_hybrid_hint()
        tk.Label(hero_text,textvariable=self.last_heard,bg=PANEL,fg=MUTED,
                 anchor='w',font=('Segoe UI',10),wraplength=650).pack(anchor='w',pady=(0,0))
        tk.Label(hero_text,textvariable=self.key_status_var,bg=PANEL,fg=GOLD,
                 anchor='w',font=('Segoe UI',9,'bold')).pack(anchor='w',pady=(0,0))
        meter=tk.Frame(hero_text,bg=PANEL)
        meter.pack(fill='x',pady=(3,0))
        style.configure('Mic.Horizontal.TProgressbar',troughcolor=DEEP,background=CYAN)
        wave=tk.Canvas(meter,width=240,height=22,bg=PANEL,highlightthickness=0)
        wave.pack(side='left',padx=(0,8))
        def draw_wave(*_):
            if not wave.winfo_exists(): return
            wave.delete('all')
            level=max(0,min(100,self.mic_level.get()))/100
            for i in range(37):
                envelope=0.24+0.76*(1-abs(i-18)/18)
                half=1+11*level*envelope*(0.35+0.65*abs(math.sin(i*1.37)))
                wave.create_line(7+i*6,13-half,7+i*6,13+half,fill=CYAN if level>0.02 else EDGE,width=2,capstyle='round')
        self.mic_level.trace_add('write',draw_wave)
        wave.bind('<Configure>',draw_wave)
        draw_wave()
        tk.Label(meter,textvariable=self.mic_level_text,bg=PANEL,fg=CYAN,
                 font=('Segoe UI',9,'bold')).pack(side='left')
        tk.Label(hero_text,textvariable=self.speech_confidence_text,bg=PANEL,fg=MUTED,
                 font=('Segoe UI',9)).pack(anchor='w')
        tk.Label(hero_text,textvariable=self.chain_state,bg=PANEL,fg=CYAN,font=('Segoe UI',9,'bold')).pack(anchor='w')
        hero_buttons=tk.Frame(hero,bg=PANEL)
        hero_buttons.pack(side='right',padx=(4,19),pady=5)
        tk.Label(hero_buttons,textvariable=self.status,bg=PANEL,fg=GREEN,
                 font=('Segoe UI',11,'bold')).pack(anchor='e',pady=(0,6))
        self.recognition_select=ttk.Combobox(hero_buttons,textvariable=self.recognition_mode,
                values=('Command focus','Expanded commands','Speech test (no keys)'),
                state='readonly',width=23)
        self.recognition_select.pack(anchor='e',pady=(0,6))
        solid_button(hero_buttons,'START LISTENING',self._start,True).pack(
                     side='left',padx=(0,7))
        solid_button(hero_buttons,'MUTE',self._stop).pack(side='left')

        # Pin the existing microphone hero and listening controls above the tabs.
        controls=list(hero_buttons.pack_slaves())
        for w in controls:w.pack_forget()
        hero_buttons.columnconfigure(0,weight=1)
        hero_buttons.columnconfigure(1,weight=1)
        controls[0].grid(row=0,column=0,columnspan=2,sticky='e',pady=(0,4))
        controls[1].grid(row=1,column=0,columnspan=2,sticky='ew',pady=(0,5))
        controls[2].grid(row=2,column=0,sticky='ew',padx=(0,3))
        controls[3].grid(row=2,column=1,sticky='ew',padx=(3,0))
        for w in (self.orb,hero_text,hero_buttons):w.pack_forget()
        hero.columnconfigure(1,weight=1)
        self.orb.grid(row=0,column=0,sticky='n',padx=(10,7),pady=8)
        hero_text.grid(row=0,column=1,sticky='ew',padx=(0,6),pady=5)
        hero_buttons.grid(row=0,column=2,sticky='e',padx=6,pady=5)
        self._compact_hero=hero_border
        self._compact_hero_buttons=hero_buttons
        self._compact_hero_text=hero_text
        from owner_voice_halo import VoiceHalo
        self._owner_voice_halo=VoiceHalo(self,hero)
        self.orb.grid_remove()
        wave.pack_forget()
        # Adapt width without changing microphone variables or callbacks.
        def hero_reflow(event=None):
            width=hero.winfo_width()
            if width<40:return
            compact=width<850
            if getattr(hero,'_compact',None)!=compact:
                hero._compact=compact
                hero_buttons.grid_forget()
                hero.columnconfigure(2,weight=0,minsize=0)
                if compact:
                    hero_buttons.grid(row=1,column=0,columnspan=2,sticky='ew',padx=10,pady=(0,8))
                else:
                    hero_buttons.grid(row=0,column=2,sticky='e',padx=8,pady=5)
            for w in hero_text.winfo_children():
                if isinstance(w,tk.Label):w.configure(wraplength=max(130,hero_text.winfo_width()-4),justify='left')
        hero.bind('<Configure>',hero_reflow,add='+')
        hero_text.bind('<Configure>',hero_reflow,add='+')
        hero.after_idle(hero_reflow)

        nav=tk.Frame(content,bg=BG)
        nav.pack(side='bottom',fill='x',pady=(0,6),before=hero_border)
        self._compact_nav=nav
        self.tabs=ttk.Notebook(content,style='Hidden.TNotebook',takefocus=False)
        self.dashboard_page=module.ScrollablePage(self.tabs)
        self.commands_page=module.ScrollablePage(self.tabs)
        self.settings_page=module.ScrollablePage(self.tabs)
        self.chain_page=module.ScrollablePage(self.tabs)
        self.about_page=tk.Frame(self.tabs,bg=BG)
        for page,name in ((self.dashboard_page,'Dashboard'),
                          (self.commands_page,'Voice Commands'),
                          (self.settings_page,'Settings'),
                          (self.chain_page,'Chaining'),
                          (self.about_page,'About')):
            self.tabs.add(page,text=name)

        # Selected category is optional; clicking it again collapses the notebook.
        sections=[('Commands',self.commands_page),('Chaining',self.chain_page),
                  ('Settings',self.settings_page),('Event log',self.dashboard_page)]
        self.nav_buttons={}
        self._compact_active_page=None
        def navigate(page,toggle=False):
            if page not in (self.commands_page,self.chain_page,self.settings_page,self.dashboard_page,self.about_page):return
            active=self._compact_active_page
            selected=(self.settings_page if page is self.about_page else page)
            active_key=(self.settings_page if active is self.about_page else active)
            if toggle and active_key is selected:
                self.tabs.pack_forget()
                self._compact_active_page=None
                self._owner_voice_halo.frame.grid()
            else:
                self._owner_voice_halo.frame.grid_remove()
                if not self.tabs.winfo_manager():self.tabs.pack(fill='both',expand=True,after=hero_border)
                self.tabs.select(page)
                self._compact_active_page=page
            for candidate,widget in self.nav_buttons.items():
                current=self._compact_active_page
                widget.accent=(candidate is current or candidate is self.settings_page and current is self.about_page)
                widget.draw()
        self.navigate=navigate
        for i,(caption,page) in enumerate(sections):
            nav.columnconfigure(i,weight=1,uniform='voice_nav')
            b=ConceptButton(nav,caption,lambda p=page:navigate(p,toggle=True),False,72)
            b.configure(height=36)
            b.grid(row=0,column=i,sticky='ew',padx=2)
            self.nav_buttons[page]=b

        self._build_dashboard(self.dashboard_page.inner)
        self._build_commands(self.commands_page.inner)
        self._build_settings(self.settings_page.inner)
        self._build_about(self.about_page)
        # Start with only the live listening dashboard visible.

        footer=tk.Frame(self,bg=SIDEBAR,highlightbackground=EDGE,highlightthickness=1)
        footer.pack(side='bottom',fill='x',padx=11,pady=(1,8),ipady=7)
        # Show the saved wake phrase dynamically; a fixed text label went stale
        # after a change from Alexa to Cortana until the app was restarted.
        self.wake_footer_var=tk.StringVar(
            master=self, value='WAKE PHRASE: '+self.config_data.get('wake_word','serenity').upper())
        tk.Label(footer,textvariable=self.wake_footer_var,bg=SIDEBAR,fg=CYAN,
                 font=('Segoe UI',9,'bold')).pack(side='left',padx=(17,24))
        tk.Label(footer,textvariable=self.status,bg=SIDEBAR,fg=GREEN,
                 font=('Segoe UI',9,'bold')).pack(side='left',padx=12)
        label(footer,'●  OFFLINE SPEECH',size=9,color=CYAN).pack(side='right',padx=(10,20))
        footer.configure(highlightthickness=0)
        rounded_chrome(footer,fill=SIDEBAR,radius=12)
        self.after(1250,self._update_dashboard)

    def _stat(self,parent,title,value_var):
        outer,inner=panel(parent)
        label(inner,title,size=10,color=MUTED).pack(anchor='w',padx=18,pady=(13,3))
        tk.Label(inner,textvariable=value_var,bg=PANEL,fg=CYAN,
                 font=('Segoe UI',22,'bold')).pack(anchor='w',padx=18,pady=(0,10))
        return outer

    def build_dashboard(self,parent):
        label(parent,'EVENT LOG',size=19,color=TEXT,bold=True).pack(anchor='w',padx=12,pady=(8,2))
        label(parent,'Voice Command  /  Live activity',size=10,color=MUTED).pack(anchor='w',padx=12,pady=(0,10))
        stats=tk.Frame(parent,bg=BG);stats.pack(fill='x',padx=5)
        self.command_total_var=tk.StringVar(value='0')
        self.command_assigned_var=tk.StringVar(value='0')
        cards=[]
        for caption,var,subtitle in [('TOTAL COMMANDS',self.command_total_var,'Available voice commands'),
                       ('KEYBINDS ASSIGNED',self.command_assigned_var,'Configured actions'),
                       ('LISTENING STATUS',self.status,'Live recognition state')]:
            card=section_card(stats,caption)
            tk.Label(card,textvariable=var,bg=PANEL,fg=CYAN,font=('Segoe UI',23,'bold'),anchor='w').pack(fill='x',pady=(2,4))
            hint(card,subtitle)
            cards.append(card)
        lower=tk.Frame(parent,bg=BG);lower.pack(fill='both',expand=True,padx=5,pady=(4,8))
        live=section_card(lower,'RECENT ACTIVITY','Recognition, commands and system feedback.')
        logframe=tk.Frame(live,bg=DEEP);logframe.pack(fill='both',expand=True,pady=3)
        self.logbox=tk.Text(logframe,height=12,wrap='word',bg=DEEP,fg=TEXT,insertbackground=TEXT,
                            font=('Consolas',10),borderwidth=0,relief='flat',state='disabled',padx=11,pady=9)
        scroll=ttk.Scrollbar(logframe,orient='vertical',command=self.logbox.yview,style='Nexus.Vertical.TScrollbar')
        self.logbox.configure(yscrollcommand=scroll.set);scroll.pack(side='right',fill='y')
        self.logbox.pack(side='left',fill='both',expand=True)
        for tag,color in [('time',MUTED),('heard',CYAN),('ok',GREEN),('warn',GOLD),('error',RED),('normal',TEXT)]:
            self.logbox.tag_configure(tag,foreground=color)
        self._premium_dashboard_cards=tuple(cards)+(live,)
        def reflow(event=None):
            width=stats.winfo_width()
            if width<50:return
            wide=width>=690
            if getattr(stats,'_wide',None)==wide:return
            stats._wide=wide
            for w in cards:w.grid_forget()
            for i in range(3):
                stats.columnconfigure(i,weight=1 if wide or i==0 else 0,uniform='stats' if wide else '')
            for i,w in enumerate(cards):w.grid(row=0 if wide else i,column=i if wide else 0,sticky='nsew',padx=4,pady=4)
        stats.columnconfigure(0,weight=1)
        lower.columnconfigure(0,weight=1)
        lower.rowconfigure(0,weight=1)
        for i,w in enumerate(cards):w.grid(row=i,column=0,sticky='nsew',padx=4,pady=4)
        live.grid(row=0,column=0,sticky='nsew',padx=4,pady=4)
        stats.bind('<Configure>',reflow);stats.after_idle(reflow)

    def build_about(self,parent):
        label(parent,'ABOUT  /  VOICE COMMAND',
              size=16,color=CYAN,bold=True).pack(anchor='w',padx=20,pady=22)
        outer,box=panel(parent)
        outer.pack(fill='x',padx=19)
        for text_ in ('Voice-command-only Star Citizen companion.',
                      'Offline Vosk recognition; keybind injection requires configured keyboard shortcuts.',
                      'Scanner on/off, timed holds, custom spoken phrases, and repeated key commands retained.',
                      'This preview changes the visual interface only. Epic Arrival remains a separate Flight Nexus module.'):
            label(box,text_,color=TEXT,justify='left').pack(anchor='w',padx=20,pady=10)

    def toggle_command_enabled(self,cid):
        # Do not modify bindings, triggers, sequences or other command profiles.
        if cid not in {key for key,_,_ in module.all_commands(self.config_data)}:
            return False
        flags=self.config_data.setdefault('command_disabled',{})
        old=dict(flags)
        enabled=module.command_enabled(self.config_data,cid)
        if enabled: flags[cid]=True
        else: flags.pop(cid,None)
        if not self._persist():
            self.config_data['command_disabled']=old
            return False
        if enabled:
            # Cancel pending and in-flight work before it can submit another key.
            self._stop_all_repeats(silent=True)
            self._clear_chain()
            self.router.reset()
        self.log(f'COMMAND SWITCH: {cid} '+('OFF' if enabled else 'ON')+'.')
        if hasattr(self,'command_cards'):self.command_cards.redraw()
        return True

    def refresh_commands(self):
        query=(self.command_search_var.get().lower().strip()
               if hasattr(self,'command_search_var') else '')
        category=self.category_filter_var.get() if hasattr(self,'category_filter_var') else 'All'
        selected=self.selected_binding_id
        self.tree.delete(*self.tree.get_children())
        rows=[(cid,name) for cid,name,_ in module.all_commands(self.config_data)
              if (category=='All' or module.command_category(self.config_data,cid)==category)
              and (not query or query in name.lower() or query in self.config_data['keybindings'].get(cid,'').lower()
                   or query in self.config_data['aliases'].get(cid,'').lower())]
        for cid,name in rows:
            binding=self.config_data['keybindings'].get(cid,'')
            seq=module.is_sequence(self.config_data,cid)
            prefix='[MULTI] ' if seq else ('[CUSTOM] ' if module.custom_command(self.config_data,cid) else '')
            value=f"{len(self.config_data['sequences'][cid])} actions" if seq else (binding or 'Not assigned')
            self.tree.insert('','end',iid=cid,values=(prefix+name,value,module.command_category(self.config_data,cid)),tags=('even' if len(self.tree.get_children())%2==0 else 'odd',))
        if rows:
            dest=selected if selected in self.tree.get_children() else rows[0][0]
            self.tree.selection_set(dest)
            self.tree.see(dest)
            self._select_command()
        if hasattr(self,'command_cards'):
            self.command_cards.redraw()
        if hasattr(self,'command_total_var'):
            all_cmds=module.all_commands(self.config_data)
            self.command_total_var.set(str(len(all_cmds)))
            self.command_assigned_var.set(str(sum(bool(
                self.config_data['keybindings'].get(cid,'').strip() or module.is_sequence(self.config_data,cid)) for cid,_,_ in all_cmds)))

    def update_dashboard(self):
        try:
            if not self.winfo_exists():
                return
            self.refresh_dashboard_stats()
            self.after(1400,self._update_dashboard)
        except tk.TclError:
            pass

    def refresh_dashboard_stats(self):
        if hasattr(self,'command_total_var'):
            commands=module.all_commands(self.config_data)
            self.command_total_var.set(str(len(commands)))
            self.command_assigned_var.set(str(sum(bool(
                self.config_data['keybindings'].get(cid,'').strip() or module.is_sequence(self.config_data,cid)) for cid,_,_ in commands)))

    def highlighted_log(self, text):
        msg=str(text)
        up=msg.upper()
        tag = ('error' if any(x in up for x in ('ERROR','FAILED','CANNOT START')) else
               'warn' if any(x in up for x in ('BLOCKED','IGNORED','NOT ACTIVE','MUTE')) else
               'heard' if up.startswith('HEARD') else
               'ok' if any(x in up for x in ('PASSED','STARTED','SAVED','SUCCESS','SENT','READY')) else 'normal')
        self.logbox.configure(state='normal')
        self.logbox.insert('end',time.strftime('%H:%M:%S')+'  ','time')
        self.logbox.insert('end',msg+'\n',tag)
        self.logbox.see('end')
        self.logbox.configure(state='disabled')
        if up.startswith(('VOICE ROUTE:', 'KEY SUBMITTED:', 'KEY BLOCKED:', 'KEY OUTPUT ERROR', 'REPEAT STARTED:', 'REPEAT ALREADY RUNNING:', 'REPEAT KEY SUBMITTED:', 'REPEAT STOPPED:', 'REPEAT BLOCKED:', 'REPEAT STOP REQUESTED:', 'REPEAT NOT ACTIVE:', 'CHAIN NOT RUN:', 'CHAIN BLOCKED:', 'VOICE ROUTING ERROR:', 'IGNORED: NO ACTIVE WAKE PHRASE', 'FAST WAKE VERIFIED')):
            try:
                from pathlib import Path
                p=Path(__import__('os').environ['FLIGHT_NEXUS_VOICE_SETTINGS']).parent/'voice-routing.log'
                if p.exists() and p.stat().st_size>512000:
                    p.replace(p.with_suffix('.previous.log'))
                with p.open('a',encoding='utf-8') as stream:
                    stream.write(time.strftime('%Y-%m-%d %H:%M:%S')+' '+msg+'\n')
            except (OSError,KeyError):pass

    App._animate=animate_concept
    App.log=highlighted_log
    App._build_ui=build_ui
    App._build_commands=build_commands
    App._build_settings=build_settings
    App._build_dashboard=build_dashboard
    App._build_about=build_about
    App._stat=_stat
    App._refresh_commands=refresh_commands
    App._toggle_command_enabled=toggle_command_enabled
    App._update_dashboard=update_dashboard
    App.refresh_dashboard_stats=refresh_dashboard_stats
