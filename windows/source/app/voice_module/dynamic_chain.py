"""Offline dynamic chaining: full-coverage alias parser, no game input."""
import re, math
import serenity_core as core

CONNECTORS=(('and','then'),('and','after','that'),('after','that'),('then',),('and',),('next',))
VARIANTS={
 'gear_down':('lower landing gear','lower the landing gear','put down landing gear','put the landing gear down'),
 'gear_up':('raise landing gear','raise the landing gear','put up landing gear','put the landing gear up'),
 'lights_on':('turn on the lights','turn the lights on','switch on lights','switch on the lights'),
 'lights_off':('turn off the lights','turn the lights off','switch off lights','switch off the lights'),
 'deploy_flares':('flares','decoys'), 'deploy_chaff':('chaff','noise'),
 'scm':('switch to combat mode','go into combat mode'), 'nav':('switch to navigation mode',),
}
def norm(s):return core.normalize(s)
def catalogue(cfg):
    """Each phrase retains a canonical router alias and result kind."""
    index={}
    def put(phrase,kind,cid,alias):
        key=tuple(norm(phrase).split())
        if key:index.setdefault(key,set()).add((kind,cid,alias))
    for cid,name,_ in core.all_commands(cfg):
        aliases=core.aliases_for(cfg,cid)
        if not aliases:continue
        custom=core.custom_command(cfg,cid)
        confirmation=cid in core.DANGEROUS or bool(custom and custom.get('requires_confirmation'))
        kind='confirm' if confirmation else 'hold_start' if core.can_hold(cfg,cid) else 'action'
        if cid=='auto_walk' and kind!='hold_start':kind='unsupported'
        for alias in aliases:
            put(alias,kind,cid,alias)
            if ' the ' in alias:put(alias.replace(' the ',' '),kind,cid,alias)
            # Limited, deterministic phrasing variants; never fuzzy-match arbitrary words.
            m=re.fullmatch(r'(open|close|lock|unlock) (.+)',alias)
            if m and not m[2].startswith('the '):put(m[1]+' the '+m[2],kind,cid,alias)
            m=re.fullmatch(r'(.+) (on|off)',alias)
            if m and not m[1].startswith(('turn ','switch ')):
                for v in ('turn','switch'):
                    for article in ('','the '):put(f'{v} {m[2]} {article}{m[1]}',kind,cid,alias)
            m=re.fullmatch(r'(turn|switch) (on|off) (.+)',alias)
            if m:
                put(f'{m[1]} {m[2]} the {m[3]}',kind,cid,alias)
                put(f'{m[1]} the {m[3]} {m[2]}',kind,cid,alias)
        for variant in VARIANTS.get(cid,()):put(variant,kind,cid,aliases[0])
        if core.can_repeat(cfg,cid):
            for mode in ('start','stop'):
                for alias in core.repeat_control_phrases(cfg,cid,mode):
                    for phrase in (alias,):
                        key=tuple(norm(phrase).split())
                        index[key]={x for x in index.get(key,set()) if x[1]!=cid}
                        put(phrase,'repeat_'+mode,cid,alias)
                    m=re.fullmatch(r'(.+) (on|off)',alias)
                    if m:
                        for phrase in (f'turn {m[2]} {m[1]}',f'turn {m[2]} the {m[1]}',f'turn the {m[1]} {m[2]}'):
                            key=tuple(norm(phrase).split())
                            index[key]={x for x in index.get(key,set()) if x[1]!=cid}
                            put(phrase,'repeat_'+mode,cid,alias)
        if core.can_hold(cfg,cid):
            for alias in core.hold_stops(cfg,cid):put(alias,'hold_stop',cid,alias)
    return index

def parse(cfg,body,limit=8):
    if '[unk]' in body.lower():raise ValueError('Unknown speech; repeat the complete request.')
    words=tuple(norm(body).split())
    if not words or len(words)>75:raise ValueError('Empty or overly long request.')
    index=catalogue(cfg)
    if words in index:
        choices={(k,c) for k,c,a in index[words]}
        if len(choices)!=1:raise ValueError('Ambiguous command.')
        # Prefer the exact spoken canonical alias when available.
        return [sorted(index[words],key=lambda x:(x[2]!=norm(body),x[2]))[0]]
    # Enumerate complete segmentations. Distinct action lists must not be ambiguous.
    memo={}
    def walk(i,depth):
        if i==len(words):return [()]
        if depth>=limit:return []
        if (i,depth) in memo:return memo[i,depth]
        out=[]
        for end in range(i+1,len(words)+1):
            matches=index.get(words[i:end])
            if not matches:continue
            # Collapse equivalent aliases without collapsing different command IDs.
            uniq={}
            for k,c,a in sorted(matches):uniq.setdefault((k,c),a)
            starts=[end]
            for sep in CONNECTORS:
                if words[end:end+len(sep)]==sep and end+len(sep)<len(words):starts.append(end+len(sep))
            for nxt in set(starts):
                for tail in walk(nxt,depth+1):
                    for (k,c),a in uniq.items():
                        item=((k,c,a),)+tail
                        sig=tuple(x[:2] for x in item)
                        if not any(tuple(x[:2] for x in old)==sig for old in out):out.append(item)
                        if len(out)>1:memo[i,depth]=out;return out
        memo[i,depth]=out;return out
    paths=walk(0,0)
    if len(paths)!=1:raise ValueError('Ambiguous request.' if paths else 'Could not recognize every command in the request.')
    return list(paths[0])

def wake_body(cfg,phrase):
    shown=core.cortana_transcript(cfg,phrase)
    wake=norm(cfg.get('wake_word','serenity'))
    m=re.match(r'^(?:hey )?'+re.escape(wake)+r'(?: |$)',norm(shown))
    return norm(shown)[m.end():].strip() if m else None

class SpeechBuffer:
    """Accumulate Vosk endpoint fragments until the configurable silence window expires."""
    def __init__(self,pause=2.0,max_seconds=25):
        self.pause=max(.5,min(5,float(pause)));self.max_seconds=max_seconds;self.reset()
    def reset(self):
        self.parts=[];self.words=[];self.started=None;self.last=None
    def activity(self,now):
        if self.started is None:self.started=now
        self.last=now
    def final(self,phrase,words,now):
        if phrase:
            self.parts.append(phrase);self.words.extend(words or [])
            if self.started is None:self.activity(now)
    def ready(self,now):
        return self.started is not None and self.last is not None and now-self.last>=self.pause
    def expired(self,now):
        return self.started is not None and now-self.started>=self.max_seconds
    def flush(self):
        result=(' '.join(self.parts),list(self.words));self.reset();return result
