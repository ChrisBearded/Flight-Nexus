"""Live palette adapter, isolated to Flight Nexus Theme Lab's Tk process."""
import re, weakref, functools
import tkinter as tk
from tkinter import ttk
import theme_engine as engine

hex_re=re.compile(r'#[0-9a-fA-F]{6}\Z')
keys={'background','foreground','activebackground','activeforeground','disabledforeground','disabledbackground','highlightbackground','highlightcolor','selectbackground','selectforeground','insertbackground','troughcolor','readonlybackground','buttonbackground','buttoncolor','fieldbackground','bordercolor','lightcolor','darkcolor','arrowcolor','insertcolor','fill','outline','activefill','activeoutline','disabledfill','disabledoutline','selectcolor','selectbordercolor'}
aliases={'bg':'background','fg':'foreground'}
widgets=weakref.WeakKeyDictionary()
items=weakref.WeakKeyDictionary()
tags=weakref.WeakKeyDictionary()
photos=weakref.WeakKeyDictionary()
styles={}
stylemaps={}
installed=False
busy=False
active=engine.DEFAULT

@functools.lru_cache(maxsize=4096)
def cached(v,name):return engine.color(v,name)
def paint(v):
    if isinstance(v,str) and hex_re.fullmatch(v):return cached(v,active)
    if isinstance(v,tuple) and len(v) in (3,4) and all(isinstance(x,int) and 0<=x<=255 for x in v):
        return (*engine.rgb(cached(engine.hexrgb(v[:3]),active)),*v[3:])
    return v
def split(opts):
    return {aliases.get(k,k):v for k,v in opts.items() if isinstance(k,str) and aliases.get(k,k) in keys and v is not None}
def mapped(opts):
    return {k:paint(v) if isinstance(k,str) and aliases.get(k,k) in keys else v for k,v in opts.items()}
def remember(store,w,opts):
    colors=split(opts)
    if colors:store.setdefault(w,{}).update(colors)
def raw(widget,key):
    return widget.tk.call(widget._w,'cget','-'+key)
def alive(w):
    try:return bool(w.winfo_exists())
    except tk.TclError:return False
def walk(w):
    yield w
    for c in w.winfo_children():yield from walk(c)

# Form control presentation only. Preserve widget choices, state and callbacks.
_form_classes={'Entry','Spinbox','Menubutton','Listbox','TEntry','TCombobox','TSpinbox','TMenubutton'}
def _form_colors():
    bg,panel,accent,edge=engine.PALETTES[active]
    light=active=='Origin Jumpworks'
    return panel,edge,accent,('#23394b' if light else '#e2f3fb'),('#556d7f' if light else '#97bbd0'),('#e3edf3' if light else paint('#153449'))
def _form_control(w):
    if not alive(w):return
    cls=w.winfo_class()
    if cls not in _form_classes and cls not in ('Checkbutton','Radiobutton','Text','Menu'):return
    panel,edge,accent,ink,muted,hover=_form_colors()
    if cls in ('TEntry','TCombobox','TSpinbox','TMenubutton'):
        st=ttk.Style(w)
        name=str(w.cget('style')) or cls
        old_style(st,name,fieldbackground=panel,background=hover,foreground=ink,
                  arrowcolor=accent,bordercolor=edge,lightcolor=edge,darkcolor=edge,
                  insertcolor=accent,selectbackground=hover,selectforeground=ink)
        old_map(st,name,fieldbackground=[('disabled',panel),('readonly',panel),('!disabled',panel)],
                foreground=[('disabled',muted),('!disabled',ink)],
                background=[('pressed',edge),('active',hover),('!disabled',hover)],
                arrowcolor=[('disabled',muted),('!disabled',accent)],
                selectbackground=[('!disabled',hover)],selectforeground=[('!disabled',ink)])
        if cls=='TCombobox':
            try:
                pop=w.tk.call('ttk::combobox::PopdownWindow',w._w)
                w.tk.call(pop+'.f.l','configure','-background',panel,'-foreground',ink,
                          '-selectbackground',hover,'-selectforeground',ink,
                          '-highlightbackground',edge,'-highlightcolor',accent)
            except tk.TclError:pass
        return
    opts={'background':panel,'foreground':ink,'activebackground':hover,'activeforeground':ink,
          'disabledforeground':muted,'disabledbackground':panel,'readonlybackground':panel,
          'insertbackground':accent,'selectbackground':hover,'selectforeground':ink,
          'highlightbackground':edge,'highlightcolor':accent,'buttonbackground':hover}
    if cls in ('Checkbutton','Radiobutton'):
        opts={'selectcolor':panel}
    elif cls=='Text':
        original=widgets.get(w,{}).get('background')
        if original and str(original).lower() not in ('white','#ffffff','#fff'):return
    elif cls=='Menu':
        if not isinstance(getattr(w,'master',None),tk.Menubutton):return
    elif cls=='Menubutton':
        opts['relief']='flat'
    valid=set(w.keys())
    old_config(w,('configure',),{k:v for k,v in opts.items() if k in valid},{})
def _form_walk(root):
    for w in list(walk(root)):_form_control(w)
def _form_on_map(event):
    w=event.widget
    if isinstance(w,tk.Misc):
        _form_control(w)
        if w.winfo_class()=='Menubutton':
            for child in w.winfo_children():_form_control(child)

def install():
    global installed,active
    if installed:return
    installed=True;active=engine.selected();engine._active=active
    global old_init,old_config,old_create,old_delete,old_get,old_put,old_style,old_map,old_tree
    old_init=tk.BaseWidget.__init__;old_config=tk.Misc._configure;old_create=tk.Canvas._create;old_delete=tk.Canvas.delete;old_get=tk.Misc.cget;old_put=tk.PhotoImage.put
    old_style=ttk.Style.configure;old_map=ttk.Style.map;old_tree=ttk.Treeview.tag_configure
    def init(w,master,widgetName,cnf={},kw={},extra=()):
        opts=tk._cnfmerge((cnf,kw))
        result=old_init(w,master,widgetName,mapped(opts),{},extra)
        remember(widgets,w,opts)
        root=w._root()
        if not getattr(root,'_nexus_form_map_bound',False):
            root.bind_all('<Map>',_form_on_map,add='+')
            root._nexus_form_map_bound=True
        _form_control(w)
        return result
    def config(w,cmd,cnf,kw):
        if not kw and (cnf is None or isinstance(cnf,str)):return old_config(w,cmd,cnf,kw)
        opts=tk._cnfmerge((cnf or {},kw))
        if not isinstance(opts,dict):return old_config(w,cmd,cnf,kw)
        result=old_config(w,cmd,mapped(opts),{})
        if cmd==('configure',) or cmd=='configure':remember(widgets,w,opts)
        elif cmd[0]=='itemconfigure':
            colors=split(opts)
            if colors:
                for i in w.find_withtag(cmd[1]):items.setdefault(w,{}).setdefault(i,{}).update(colors)
        elif cmd[:2]==('tag','configure'):
            colors=split(opts)
            if colors:tags.setdefault(w,{}).setdefault(cmd[2],{}).update(colors)
        return result
    def get(w,k):
        # Preserve source-level palette comparisons and inherited bg values.
        key=aliases.get(k,k)
        if key in widgets.get(w,{}):return widgets[w][key]
        return old_get(w,k)
    def create(w,itemType,args,kw):
        args=tk._flatten(args); opts={}
        if args and isinstance(args[-1],(dict,tuple)):
            opts=tk._cnfmerge((args[-1],kw));args=args[:-1]
        else:opts=dict(kw)
        i=old_create(w,itemType,args,mapped(opts))
        colors=split(opts)
        if colors:items.setdefault(w,{})[i]=colors
        return i
    def delete(w,*args):
        if w in items:
            if 'all' in args:items[w].clear()
            else:
                for tag in args:
                    for i in w.find_withtag(tag):items[w].pop(i,None)
        return old_delete(w,*args)
    def put(im,data,to=None):
        result=old_put(im,paint(data),to)
        if isinstance(data,str) and hex_re.fullmatch(data):photos[im]=(data,to)
        return result
    def style(st,name,query_opt=None,**kw):
        result=old_style(st,name,query_opt,**mapped(kw))
        if kw:
            c=split(kw)
            if c:styles.setdefault((st.theme_use(),name),{}).update(c)
        return result
    def map_values(kw):
        return {k:[tuple(x[:-1])+(paint(x[-1]),) for x in v] if k in keys and isinstance(v,(list,tuple)) else v for k,v in kw.items()}
    def stylemap(st,name,query_opt=None,**kw):
        result=old_map(st,name,query_opt,**map_values(kw))
        if kw:
            c=split(kw)
            if c:stylemaps.setdefault((st.theme_use(),name),{}).update(c)
        return result
    def tree(w,name,option=None,**kw):
        result=old_tree(w,name,option,**mapped(kw))
        c=split(kw)
        if c:tags.setdefault(w,{}).setdefault(name,{}).update(c)
        return result
    tk.BaseWidget.__init__=init;tk.Misc._configure=config
    tk.Misc.cget=get;tk.Misc.__getitem__=get
    tk.Canvas._create=create;tk.Canvas.delete=delete
    tk.PhotoImage.put=put;ttk.Style.configure=style;ttk.Style.map=stylemap
    ttk.Treeview.tag_configure=tree
    globals()['_map_values']=map_values

def repaint(root):
    # The only mutations are colors and explicit presentation redraws.
    for w,opts in list(widgets.items()):
        if alive(w):old_config(w,('configure',),mapped(opts),{})
    for w,records in list(items.items()):
        if alive(w):
            for i,opts in list(records.items()):
                if w.type(i):old_config(w,('itemconfigure',i),mapped(opts),{})
    for w,records in list(tags.items()):
        if alive(w):
            for tag,opts in list(records.items()):
                if isinstance(w,ttk.Treeview):old_tree(w,tag,**mapped(opts))
                elif isinstance(w,tk.Text) and tag in w.tag_names():old_config(w,('tag','configure',tag),mapped(opts),{})
    for im,(data,to) in list(photos.items()):old_put(im,paint(data),to)
    st=ttk.Style(root);theme=st.theme_use()
    for (t,name),opts in list(styles.items()):
        if t==theme:old_style(st,name,**mapped(opts))
    for (t,name),opts in list(stylemaps.items()):
        if t==theme:old_map(st,name,**_map_values(opts))
    # Existing custom images, not camera/video frames.
    for w in list(walk(root)):
        render=getattr(w,'_theme_render',None)
        if render and alive(w):render()
        elif w.__class__.__name__=='ConceptButton' and alive(w):w.draw()
    _form_walk(root)
    root.update_idletasks()
def switch(root,name):
    global active,busy
    if name not in engine.PALETTES:raise ValueError('Unknown theme')
    if busy or name==active:return False
    before=active;busy=True
    try:
        active=name;engine._active=name
        repaint(root)
        engine.save(name)
        from mfd_display_state import publish
        publish(name)
        return True
    except Exception:
        active=before;engine._active=before
        repaint(root)
        raise
    finally:busy=False
def swatch(parent,value):
    # Preview must show the candidate palette without active-theme translation.
    w=tk.Frame(parent,height=15,width=34,highlightthickness=1)
    old_config(w,('configure',),{'background':value,'highlightbackground':'#67717c'}, {})
    return w

