"""Edit selected Qt INI values without changing unedited profile entries."""
import configparser,struct,math,shutil
from pathlib import Path
AXES=('x','y','z','yaw','pitch','roll')
SLIDERS={'rotation-sensitivity':(1.5,.05,2.5),'translation-sensitivity':(1.,.05,1.5),'rotation-deadzone':(.03,0,.2),'translation-deadzone':(.1,0,1)}
def decode(v):
    assert v.startswith('@Variant(') and v.endswith(')')
    s=v[9:-1]; out=bytearray(); i=0
    while i<len(s):
        if s[i]!='\\': out.append(ord(s[i])); i+=1; continue
        i+=1; c=s[i]; i+=1
        if c=='x':
            j=i
            while i<len(s) and i-j<2 and s[i] in '0123456789abcdefABCDEF': i+=1
            out.append(int(s[j:i],16))
        elif c=='0': out.append(0)
        elif c in 'abfnrtv': out.append(dict(a=7,b=8,f=12,n=10,r=13,t=9,v=11)[c])
        else: out.append(ord(c))
    return bytes(out)
def encode(v): return '@Variant('+''.join('\\x%02x'%b for b in v)+')'
def header(name): return struct.pack('>II',127,len(name)+1)+name.encode()+b'\0'
def slider(v):
    b=decode(v)
    assert b.startswith(header('::options::slider_value')) and len(b)==len(header('::options::slider_value'))+24
    return struct.unpack('>ddd',b[-24:])
def curve(v):
    b=decode(v); h=header('QList<QPointF>'); assert b.startswith(h)
    n=struct.unpack_from('>I',b,len(h))[0]; assert n<100 and len(b)==len(h)+4+n*16
    return [struct.unpack_from('>dd',b,len(h)+4+i*16) for i in range(n)]
def curve_value(points):
    return encode(header('QList<QPointF>')+struct.pack('>I',len(points))+b''.join(struct.pack('>dd',*p) for p in points))
def read(path):
    c=configparser.ConfigParser(interpolation=None); c.optionxform=str
    c.read(path,encoding='utf-8-sig'); return c
def write(path,changes):
    c=read(path)
    for (section,key),value in changes.items():
        if not c.has_section(section): c.add_section(section)
        c.set(section,key,str(value))
    backup=path.with_suffix('.ini.nexus-backup')
    if not backup.exists(): shutil.copy2(path,backup)
    tmp=path.with_suffix('.tmp')
    with tmp.open('w',encoding='utf-8',newline='') as f: c.write(f,space_around_delimiters=False)
    tmp.replace(path)
def fields(c):
    result=[]
    def item(section,key,label,default,kind='text'):
        result.append((section,key,label,c.get(section,key,fallback=str(default)),kind))
    for k,l,d,t in [('camera-name','Camera device','', 'text'),('force-fps','Frame rate','0','fps'),('force-resolution','Resolution','6','resolution'),('field-of-view','Field of view (degrees)','56','fov'),('num-threads','Inference threads','1','threads'),('use-mjpeg','MJPEG','false','bool'),('show-network-input','Show network input','false','bool')]:
        item('neuralnet-tracker',k,l,d,t)
    for k,d in SLIDERS.items():
        value=c.get('accela-sliders',k,fallback=None); vals=slider(value) if value else d
        result.append(('accela-sliders',k,k.replace('-',' ').title(),str(vals[0]),('slider',vals[1],vals[2])))
    for axis in AXES:
        item('opentrack-ui',axis+'-invert-sign',axis.upper()+' invert','false','bool')
        key='spline-'+axis; value=c.get(key,'points',fallback=None)
        points=curve(value) if value else []
        result.append((key,'points',axis.upper()+' curve points (input:output)', '; '.join(f'{x:g}:{y:g}' for x,y in points),'curve'))
    item('opentrack-ui','center-at-startup','Center at startup','true','bool')
    return result
def validate(v,kind):
    if isinstance(kind,tuple):
        _,lo,hi=kind; x=float(v)
        if not math.isfinite(x) or not lo<=x<=hi: raise ValueError(f'Enter {lo} to {hi}')
        return encode(header('::options::slider_value')+struct.pack('>ddd',x,lo,hi))
    if kind=='curve':
        pts=[tuple(map(float,p.split(':'))) for p in v.split(';') if p.strip()]
        if any(len(p)!=2 or not all(math.isfinite(x) and 0<=x<=600 for x in p) for p in pts) or len(pts)>30 or any(a[0]>=b[0] for a,b in zip(pts,pts[1:])): raise ValueError('Use increasing, nonnegative input:output pairs')
        return curve_value(pts)
    if kind=='bool':
        if v not in ('true','false'): raise ValueError('Select true or false')
    elif kind in ('fov','threads'):
        x=int(v); lo,hi=(20,150) if kind=='fov' else (1,16)
        if not lo<=x<=hi: raise ValueError(f'Enter {lo} to {hi}')
    elif kind in ('fps','resolution'):
        if v not in (list('0123') if kind=='fps' else list('0123456')): raise ValueError('Invalid option')
    elif '\n' in v or '\r' in v: raise ValueError('Single line only')
    return v
