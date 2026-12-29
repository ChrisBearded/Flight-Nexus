"""Original Flight Nexus abstract artwork. No logos, names or game imagery."""
from pathlib import Path
import tkinter as tk

_SLUGS = {'Flight Nexus (Default)': 'nexus', 'Drake Interplanetary': 'drake', 'RSI': 'rsi', 'Aegis Dynamics': 'aegis', 'Anvil Aerospace': 'anvil', 'Origin Jumpworks': 'origin', 'Argo Astronautics': 'argo', 'Crusader Industries': 'crusader', 'Gatac Manufacture': 'gatac', 'Banu': 'banu', 'MISC': 'misc', 'Kruger Intergalactic': 'kruger', "Grey's Market": 'greys_market'}
_MODS={'EPIC ARRIVAL':'epic_arrival',
       'HEAD TRACKER':'head_tracker',
       'VOICE COMMANDS':'voice_commands',
       'VOICE COMMAND':'voice_commands'}
def draw_banner(canvas,width,height,title,subtitle):
    from PIL import Image,ImageTk,ImageOps
    from theme_engine import selected,DEFAULT,PALETTES
    name=selected()
    slug=_SLUGS.get(name,_SLUGS[DEFAULT])
    module=_MODS.get(title.strip().upper(),'epic_arrival')
    path=Path(__file__).parent/'assets'/'original_abstract_banners'/(slug+'_'+module+'.webp')
    canvas._theme_render=lambda:draw_banner(
         canvas,canvas.winfo_width(),canvas.winfo_height(),title,subtitle)
    if width<2 or height<2:return
    if getattr(canvas,'_abstract_source_path',None)!=str(path):
        with Image.open(path) as f:
            canvas._abstract_source=f.convert('RGB')
        canvas._abstract_source_path=str(path)
    image=ImageOps.fit(canvas._abstract_source,(width,height),
                       method=Image.Resampling.LANCZOS,centering=(.5,.5))
    canvas.delete('all')
    canvas._concept_img=ImageTk.PhotoImage(image,master=canvas)
    canvas.create_image(0,0,image=canvas._concept_img,anchor='nw')
def install_banner(header,title,subtitle):
    banner=tk.Canvas(header,height=100,width=1,bg='#06111b',
                     highlightthickness=0,borderwidth=0)
    siblings=header.pack_slaves()
    if siblings:
        banner.pack(side='top',fill='x',before=siblings[0])
    else:
        banner.pack(side='top',fill='x')
    banner.bind('<Configure>',lambda e:draw_banner(
        banner,e.width,e.height,title,subtitle))
    header._module_banner=banner
    return banner
