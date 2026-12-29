import json,math,re,time
from pathlib import Path
def read_ship_status(profile,now=time.time):
    try:
        if not (Path(profile)/"flightdeck_all_states_preview.enabled").is_file():return {}
        with (Path(profile)/'flightdeck_all_states_preview.json').open(encoding='utf-8') as source:
            raw=source.read(2049)
        if len(raw)>2048:return {}
        d=json.loads(raw); t=d.get('t'); i=d.get('identity')
        if d.get('v')!=3 or type(t) is not int or not 0<=int(now()*1000)-t<=1800 or d.get('actor') in ('on_foot','eva','other') or not isinstance(i,dict):return {}
        m=i.get('model')
        if not isinstance(m,str) or len(m)>100 or not re.fullmatch(r'[A-Za-z0-9]+_[A-Za-z0-9_]+',m):return {}
        out={'model':m}
        if m.casefold() not in {'drak_ironclad_assault','rsi_meteor'}:return out
        raw=d.get('diagnostics')
        if not isinstance(raw,dict):return out
        def valid(v):return type(v) in (int,float) and math.isfinite(v) and abs(v)<=1e8
        for k in ('hull','shields'):
            v=raw.get(k)
            if valid(v):out[k]=v
        faces=raw.get('faces')
        if isinstance(faces,list) and 0<len(faces)<=8:out['faces']=[x if valid(x) else None for x in faces]
        return out
    except (OSError,ValueError,TypeError,AttributeError,OverflowError):return {}

def read_ship_art(key):
    import base64
    if key not in ("iron","meteor"):return None
    try:
        p=Path(__file__).with_name("ship-status-art")/(key+".webp")
        with p.open("rb") as f:raw=f.read(48001)
        if not 12<=len(raw)<=48000 or raw[:4]!=b"RIFF" or raw[8:12]!=b"WEBP":return None
        return base64.b64encode(raw).decode("ascii")
    except OSError:return None
