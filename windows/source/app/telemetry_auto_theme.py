"""Optional telemetry-driven manufacturer selection for the existing palette controller."""
import json,re,time
from pathlib import Path
PREFIX={'DRAK':'Drake Interplanetary','RSI':'RSI','AEGS':'Aegis Dynamics','ANVL':'Anvil Aerospace','ORIG':'Origin Jumpworks','ARGO':'Argo Astronautics','CRUS':'Crusader Industries','GATAC':'Gatac Manufacture','GATC':'Gatac Manufacture','BANU':'Banu','MISC':'MISC','KRIG':'Kruger Intergalactic'}
ALIASES={k.casefold():v for k,v in PREFIX.items()}|{v.casefold():v for v in PREFIX.values()}
ALIASES.update({'roberts space industries':'RSI',"grey's market":"Grey's Market"})
def classify(model, manufacturer=None):
    if isinstance(manufacturer,str) and manufacturer.strip().casefold() in ALIASES:
        return ALIASES[manufacturer.strip().casefold()]
    if not isinstance(model,str):return None
    match=re.fullmatch(r'([A-Za-z0-9]+)_[A-Za-z0-9_]+',model)
    return PREFIX.get(match[1].upper()) if match else None
def read_sample(profile,now=time.time,return_on_foot=False):
    try:
        with (Path(profile)/'flightdeck_all_states_preview.json').open(encoding='utf-8') as f:
            raw=f.read(1600)
            if f.read(1):return None
        d=json.loads(raw);t=d.get('t');i=d.get('identity')
        if d.get('v')!=3 or type(t) is not int or not 0<=int(now()*1000)-t<=1800:return None
        if d.get('actor')=='on_foot':
            return (t,'On foot') if return_on_foot else None
        if not isinstance(i,dict):return None
        name=classify(i.get('model'),i.get('manufacturer'))
        return (t,name) if name else None
    except (OSError,ValueError,TypeError,AttributeError):return None
class Lock:
    def __init__(self): self.held=None;self.pending=None;self.tick=None;self.n=0
    def feed(self,sample):
        if sample is None:self.pending=None;self.tick=None;self.n=0;return
        tick,palette=sample
        if tick==self.tick:return
        self.tick=tick
        if self.pending!=palette:self.pending=palette;self.n=1;return
        self.n+=1
        if self.n>=2 and self.held!=palette:self.held=palette;return palette

