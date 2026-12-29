"""Bounded, portrait-only WebP playback for the Windows preview. No game or audio access."""
from bisect import bisect_right
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path
from PIL import Image
from emma_visual_controller import desktop_lift_seconds

def frame_ends(data):
    if data[:4]!=b'RIFF' or data[8:12]!=b'WEBP':
        raise ValueError('Not WebP')
    t=0
    end=[]
    p=12
    while p+8<=len(data):
        kind=data[p:p+4];size=int.from_bytes(data[p+4:p+8],'little')
        start=p+8
        if start+size>len(data):raise ValueError('Corrupt WebP')
        if kind==b'ANMF' and size>=16:
            t+=max(1,int.from_bytes(data[start+12:start+15],'little'))
            end.append(t)
        p=start+size+(size&1)
    if not end:raise ValueError('No timed frames')
    return end

class PortraitClip:
    def __init__(self,path):
        self.ends=frame_ends(Path(path).read_bytes())
        self.image=Image.open(path)
        if self.image.n_frames!=len(self.ends):raise ValueError('Frame count mismatch')
        self.frames=OrderedDict()
    def sample(self,elapsed,side,loop=False):
        ms=max(0,round(elapsed*1000))
        ms=ms%self.ends[-1] if loop else min(ms,self.ends[-1]-1)
        idx=min(len(self.ends)-1,bisect_right(self.ends,ms))
        side=max(4,min(300,side))
        key=(idx,side)
        if key in self.frames:return idx,self.frames[key]
        self.image.seek(idx)
        out=self.image.convert('RGBA')
        out.thumbnail((side,side),Image.Resampling.LANCZOS)
        self.frames[key]=out
        if len(self.frames)>9:self.frames.popitem(last=False)
        return idx,out

@lru_cache(maxsize=6)
def clip(asset_root,name,style="violet"):
    if name not in ('wake','listen','exit'):raise ValueError('Unknown clip')
    prefix={'violet':'emma','gunblue':'onyx'}[style]
    return PortraitClip(Path(asset_root)/(prefix+'-'+name+'.webp'))

def render_portrait(asset_root,phase,age,side,style="violet"):
    if phase=='wake':
        awake=clip(asset_root,'wake',style)
        clip_seconds=awake.ends[-1]/1000
        lift=desktop_lift_seconds(style)
        if age<lift:
            # Reach the shared take-up pose without a hard jump or moving audio.
            u=max(0.,min(1.,age/lift))
            t=age+(clip_seconds-lift)*(u*u*(3.-2.*u))
            name='wake'
        else:
            name='listen';t=age-lift
    elif phase=='reply':
        name='listen';t=age
    elif phase=='exit':
        name='exit';t=age
    else:return None
    source=clip(asset_root,name,style)
    if name=='exit' and t>=source.ends[-1]/1000:return None
    idx,im=source.sample(t,side,name=='listen')
    return (name,idx,side),im

def compose(base,art):
    out=base.copy()
    x=(out.width-art.width)//2
    y=(out.height-art.height)//2
    out.paste(art,(x,y),art.getchannel('A'))
    return out
