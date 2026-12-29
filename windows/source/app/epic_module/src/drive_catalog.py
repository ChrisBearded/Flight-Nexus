"""User-supplied quantum specifications; no network or third-party data."""
import json, math, os, tempfile
from pathlib import Path
MAX_BYTES=1024*1024

def validate_catalog(data):
    if not isinstance(data,dict) or not isinstance(data.get('drives'),list) or len(data['drives'])>1000:
        raise ValueError('Catalog must contain a drives list of at most 1000 entries.')
    rows=[];seen=set()
    for d in data['drives']:
        if not isinstance(d,dict):raise ValueError('Invalid drive entry')
        name=d.get('name');size=d.get('size')
        if not isinstance(name,str) or not name.strip() or len(name)>100 or any(ord(c)<32 for c in name):raise ValueError('Invalid drive name')
        name=name.strip()
        if type(size) is not int or not 1<=size<=4:raise ValueError('Drive size must be 1-4')
        key=(size,name.casefold())
        if key in seen:raise ValueError('Duplicate drive: '+name)
        seen.add(key)
        row={'name':name,'size':size}
        for k in ('v','a1','a2'):
            value=d.get(k)
            if type(value) not in (float,int) or not 0.001<=value<=1e12 or not math.isfinite(value):raise ValueError('Invalid positive SI value: '+k)
            row[k]=value
        rows.append(row)
    return {**data,'drives':rows}

def read_catalog(path):
    path=Path(path)
    if path.is_symlink() or path.stat().st_size>MAX_BYTES:raise ValueError('Catalog must be a regular JSON file under 1 MB')
    return validate_catalog(json.loads(path.read_text(encoding='utf-8-sig')))

def load_catalog(path):
    if not path.exists():return {'source':'User-provided drive specifications','drives':[]}
    return read_catalog(path)

def save_catalog(path,data):
    path=Path(path)
    if path.is_symlink():raise ValueError('Refusing symlinked catalog')
    data=validate_catalog(data)
    raw=json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False).encode('utf-8')
    if len(raw)>MAX_BYTES:raise ValueError('Catalog exceeds 1 MB')
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.drive-')
    try:
        with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:Path(tmp).unlink(missing_ok=True)
