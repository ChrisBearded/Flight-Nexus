from pathlib import Path
import json,time

ACTIONS=frozenset('On Foot '+k for k in ('MEDGUN','MULTITOOL','FLASHLIGHT','HELMET','INVENTORY','LASER','ATTACHMENT','PLACEMENT','CAMERA','VISOR','KNIFE','FIREMODE','INTERACT','WAVE','SALUTE','THUMBSUP','MEDPEN','GRENADE'))

def context(profile, now=time.time):
    d=Path(profile)
    if not (d/'flightdeck_all_states_preview.enabled').is_file():return {}
    try:
        with (d/'flightdeck_all_states_preview.json').open(encoding='utf-8') as f: raw=f.read(8193)
        if len(raw)>8192:return {}
        p=json.loads(raw); t=p.get('t')
        if p.get('v')!=3 or type(t) is not int or not 0<=int(now()*1000)-t<=1800:return {}
        if p.get('actor')=='on_foot':return {'context':'on-foot','tick':t}
        if p.get('actor')=='seated' and isinstance(p.get('identity'),dict) and p['identity'].get('model'):return {'context':'ship','tick':t}
        if p.get('actor')=='seated':
            frame=p.get('telemetry_frame_at')
            if type(frame) is int and 0<=int(now()*1000)-frame<=1800:return {'context':'vehicle','tick':frame}
    except (OSError,TypeError,ValueError,AttributeError):pass
    return {}

def bindings(profile, valid):
    try:
        with (Path(profile)/'flightdeck_on_foot.json').open(encoding='utf-8') as f:raw=f.read(4097)
        if len(raw)>4096:return {}
        p=json.loads(raw)
        if not isinstance(p,dict) or any(k not in ACTIONS for k in p):return {}
        good={k:b for k,b in p.items() if valid(b)}
        return {k:b for k,b in good.items() if list(good.values()).count(b)==1}
    except (OSError,TypeError,ValueError):return {}

def read_crime_stat(profile, now=time.time):
    try:
        path=Path(profile)
        if not (path/'flightdeck_all_states_preview.enabled').is_file(): return None
        with (path/'flightdeck_all_states_preview.json').open(encoding='utf-8') as source: raw=source.read(8193)
        if len(raw)>8192: return None
        obj=json.loads(raw); stamp=obj.get('t'); value=obj.get('crime_stat')
        if obj.get('v')==3 and type(stamp) is int and 0<=int(now()*1000)-stamp<=1800 and obj.get('actor') in ('on_foot','seated','eva') and type(value) is int and 0<=value<=9: return value
    except (OSError,TypeError,ValueError,AttributeError): pass
    return None

def read_fps_vitals(profile, now=time.time):
    try:
        path=Path(profile)
        if not (path/'flightdeck_all_states_preview.enabled').is_file():return None
        with (path/'flightdeck_all_states_preview.json').open(encoding='utf-8') as f:raw=f.read(8193)
        if len(raw)>8192:return None
        sample=json.loads(raw)
        if not isinstance(sample,dict) or sample.get('v')!=3 or sample.get('actor')!='on_foot':return None
        vals=sample.get('fps_vitals')
        if not isinstance(vals,dict):return None
        clock=int(now()*1000)
        for stamp in (sample.get('t'),vals.get('t')):
            if type(stamp) is not int or not 0<=clock-stamp<=1800:return None
        return {'t':vals['t'], **{k:vals[k] for k in ('health','oxygen','hunger','thirst')
                if type(vals.get(k)) is int and 0<=vals[k]<=100}}
    except (OSError,ValueError,TypeError,AttributeError):return None

def state(profile, valid, ready):
    out=dict(context(profile),ready=bool(ready),binding=sorted(k.removeprefix('On Foot ') for k in bindings(profile,valid)))
    stat=read_crime_stat(profile)
    if stat is not None: out['crime_stat']=stat
    vitals=read_fps_vitals(profile)
    if vitals is not None:out['vitals']=vitals
    return out

def send(profile, action, valid, focused, digital):
    if action not in ACTIONS or not focused() or context(profile).get('context') in ('ship','vehicle'):return False
    b=bindings(profile,valid).get(action)
    return bool(b is not None and focused() and digital(b,0.08))

