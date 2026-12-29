import json,math,os,re,tempfile,time
from pathlib import Path
NAME='mfd-ai-reply.json'
TTL=.62
def publish(profile,style):
    path=Path(profile)/NAME
    try:
        if style not in ('violet','gunblue'):
            path.unlink(missing_ok=True)
            return
        with tempfile.NamedTemporaryFile(mode='w',encoding='ascii',dir=path.parent,prefix='fd-ai-',delete=False) as f:
            tmp=Path(f.name)
            json.dump({'profile':style,'updated':time.time()},f,separators=(',',':'))
        try: os.replace(tmp,path)
        finally: tmp.unlink(missing_ok=True)
    except OSError: pass

def read_reply(profile):
    try:
        with (Path(profile)/NAME).open('rb') as f: raw=f.read(257)
        if len(raw)>256: return {'playing':False}
        d=json.loads(raw)
        age=time.time()-d['updated']
        style=d['profile']
        if style in ('violet','gunblue') and math.isfinite(age) and 0<=age<TTL:
            return {'playing':True,'profile':style,'lease_ms':max(1,int((TTL-age)*1000))}
    except (OSError,TypeError,ValueError,KeyError):pass
    return {'playing':False}

