"""Exact wake prefix validation; optional explicit spelling aliases, never fuzzy commands."""
import re
from serenity_core import normalize

def wake_names(cfg):
    wake=normalize(str(cfg.get('wake_word','serenity')))
    if not wake:return []
    names=[wake]
    if wake in ('donny','donnie'):names+=['donny','donnie']
    aliases=cfg.get('wake_aliases',[])
    if isinstance(aliases,list):
        names += [normalize(a) for a in aliases[:5] if isinstance(a,str) and re.fullmatch(r'[A-Za-z ]{1,30}',a)]
    return list(dict.fromkeys(n for n in names if n))

def validate_wake_aliases(cfg,primary,raw):
    if not raw.strip():return []
    parts=[p.strip().lower() for p in raw.split(',')]
    if len(parts)>5 or any(not re.fullmatch(r'[a-z ]{1,30}',p) for p in parts):
        raise ValueError('Use up to five alternate spellings, letters and spaces only, separated by commas.')
    parts=[normalize(p) for p in parts]
    from serenity_core import all_commands,aliases_for
    reserved={'confirm','cancel','abort','yes confirm','never mind','hey','stop'}
    for cid,_,_ in all_commands(cfg):reserved.update(aliases_for(cfg,cid))
    if any(a in reserved for a in parts):raise ValueError('Wake aliases must not be existing commands or confirmation words.')
    return list(dict.fromkeys(a for a in parts if a!=normalize(primary)))

def verified_phrase(cfg,phrase,fast_match=False):
    if not isinstance(phrase,str) or not phrase.strip() or '[unk]' in phrase.lower():return None
    if any(c in phrase for c in '[]{}'):return None
    text=normalize(phrase)
    names=wake_names(cfg)
    if not text or not names:return None
    wake=names[0]
    # Only the observed Alexa transcription error, corroborated by the
    # independent keyword spotter for the same audio segment.
    if wake=='alexa' and fast_match:
        text=re.sub(r'^(hey )?i like so(?= |$)',lambda m:(m.group(1) or '')+wake,text,count=1)
    if wake=='cortana' and re.search(r'\b(?:cortona|ocortona)\b',text):return None
    pattern=r'(?<!\w)(?:'+ '|'.join(re.escape(n) for n in sorted(names,key=len,reverse=True))+r')(?!\w)'
    hits=list(re.finditer(pattern,text))
    if not hits:return text
    if len(hits)!=1:return None
    hit=hits[0]
    prefix=4 if text.startswith('hey ') else 0
    if hit.start()!=prefix:return None
    return text[:prefix]+wake+text[hit.end():]
