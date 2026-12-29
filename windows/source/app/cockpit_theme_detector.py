"""Experimental local-only cockpit appearance detector. No OCR, storage or input."""
import ctypes as c
from ctypes import wintypes as W
REGIONS={'left':(.37,.39,.45,.58),'right':(.565,.39,.64,.58),
         'lower':(.24,.70,.77,.98),'overhead':(.27,.18,.74,.36)}
BANDS={'Drake Interplanetary':(30,61),'RSI':(99,148),'Argo Astronautics':(5,27)}
SEARCH_SECONDS=1
LOCKED_SECONDS=10
# Ironclad's orange NAV HUD is not sufficient evidence of Argo.
# Three small secondary regions are examined only for ambiguous orange HUDs.
DRAKE_DETAIL={
    'lamp':((.04,0,.17,.12),55,95,65,70,2.0),
    'arc_left':((.435,.35,.465,.60),28,45,65,80,.30),
    'arc_right':((.535,.35,.565,.60),28,45,65,80,.30),
}
def drake_detail_needed(scores,manufacturer):
    if manufacturer not in (None,'Argo Astronautics'):return False
    return scores['lower']['Argo Astronautics']>=.60 and all(scores[n]['Argo Astronautics']>=.30 for n in ('left','right'))
def detail_score(frame,spec,rgb=False):
    import cv2,numpy as np
    _,lo,hi,smin,vmin,_=spec
    h,s,v=cv2.split(cv2.cvtColor(frame[:,:,:3],cv2.COLOR_RGB2HSV if rgb else cv2.COLOR_BGR2HSV))
    return 100.*np.count_nonzero((h>=lo)&(h<=hi)&(s>=smin)&(v>=vmin))/h.size
def drake_signature(details):
    return all(details.get(n,0)>=spec[-1] for n,spec in DRAKE_DETAIL.items())
# Physical Ironclad dashboard, independent of outside light and HUD hue.
# Two separate, position-consistent matches must pass. No continuous OCR.
IRONCLAD_ROIS={'center':(482,294,796,478),'left':(172,297,438,529)}
_IRONCLAD_TEMPLATES=None
def ironclad_needed(scores,manufacturer):
    if manufacturer == 'Drake Interplanetary':
        return False
    lower = scores['lower']
    if lower['Argo Astronautics'] >= .60:
        return True
    # A blue exterior can dominate the HUD strips. Require two physical
    # dashboard matches before overriding an RSI result in a warm cockpit.
    return manufacturer == 'RSI' and max(lower['Drake Interplanetary'], lower['Argo Astronautics']) >= .40
def ironclad_match(regions,rgb=False,blue_view=False):
    import cv2
    from pathlib import Path
    global _IRONCLAD_TEMPLATES
    if _IRONCLAD_TEMPLATES is None:
        _IRONCLAD_TEMPLATES={}
        for n in IRONCLAD_ROIS:
            t=cv2.imread(str(Path(__file__).resolve().parent/('ironclad-'+n+'.png')),cv2.IMREAD_GRAYSCALE)
            if t is None:return False
            _IRONCLAD_TEMPLATES[n]=[(scale,cv2.resize(t,None,fx=scale,fy=scale,interpolation=cv2.INTER_LINEAR)) for scale in (.85,.92,1.,1.08,1.15)]
    matches=[]
    for name,box in IRONCLAD_ROIS.items():
        x,y,x2,y2=box
        im=cv2.resize(regions[name][:,:,:3],(x2-x,y2-y),interpolation=cv2.INTER_AREA)
        im=cv2.cvtColor(im,cv2.COLOR_RGB2GRAY if rgb else cv2.COLOR_BGR2GRAY)
        best=(-1.,None,None)
        for scale,t in _IRONCLAD_TEMPLATES[name]:
            _,score,_,pt=cv2.minMaxLoc(cv2.matchTemplate(im,t,cv2.TM_CCOEFF_NORMED))
            if score>best[0]:best=(score,pt,scale)
        threshold = ((.76 if name=='center' else .54) if blue_view else (.70 if name=='center' else .74))
        if best[0] < threshold:return False
        matches.append(best)
    a,b=matches
    # Both features should move together rather than matching random scenery.
    return abs(a[1][0]-b[1][0])<=(12 if blue_view else 35) and abs(a[1][1]-b[1][1])<=(12 if blue_view else 25) and abs(a[2]-b[2])<=.16

# Alternate Ironclad console view: two physical panel details, not HUD color.
# Reuse the existing captured ROIs; never broaden the hue fallback.
_IRONCLAD_CONSOLE=None
def ironclad_console_match(regions,rgb=False):
    import cv2
    from pathlib import Path
    global _IRONCLAD_CONSOLE
    origins={'center':(584,374),'left':(281,364)}
    if _IRONCLAD_CONSOLE is None:
        templates={}
        for name in origins:
            path=Path(__file__).with_name('ironclad-console-'+name+'.png')
            if not path.is_file():return False
            t=cv2.imread(str(path),cv2.IMREAD_GRAYSCALE)
            if t is None:return False
            templates[name]=[(s,cv2.resize(t,None,fx=s,fy=s)) for s in (.9,1.,1.1)]
        _IRONCLAD_CONSOLE=templates
    matches=[]
    for name,(x,y) in origins.items():
        a,b,c,d=IRONCLAD_ROIS[name]
        im=cv2.resize(regions[name][:,:,:3],(c-a,d-b),interpolation=cv2.INTER_AREA)
        im=cv2.cvtColor(im,cv2.COLOR_RGB2GRAY if rgb else cv2.COLOR_BGR2GRAY)
        best=(-1.,None,None)
        for scale,template in _IRONCLAD_CONSOLE[name]:
            _,score,_,loc=cv2.minMaxLoc(cv2.matchTemplate(im,template,cv2.TM_CCOEFF_NORMED))
            if score>best[0]:best=(score,(a+loc[0]-x,b+loc[1]-y),scale)
        if best[0]<.82:return False
        matches.append(best)
    u,v=matches
    return abs(u[1][0]-v[1][0])<=23 and abs(u[1][1]-v[1][1])<=18 and abs(u[2]-v[2])<=.11

# Shiv recognition uses two physical green backlit button strips, never the HUD.
SHIV_THEME="Grey's Market"
SHIV_PANELS={'left':((348,345),(135,246,645,499)), 'right':((841,338),(618,233,1112,507))}
_SHIV_TEMPLATES=None

def shiv_lime(lower,rgb=False):
    import cv2,numpy as np
    # Sample one quarter of pixels in the already-captured lower region.
    pix=lower[::2,::2,:3]
    hsv=cv2.cvtColor(pix,cv2.COLOR_RGB2HSV if rgb else cv2.COLOR_BGR2HSV)
    h,s,v=cv2.split(hsv)
    return np.count_nonzero((h>=32)&(h<=49)&(s>=110)&(v>=125))>=.008*h.size

def shiv_match(regions,rgb=False):
    import cv2
    from pathlib import Path
    global _SHIV_TEMPLATES
    if _SHIV_TEMPLATES is None:
        templates={}
        for name in SHIV_PANELS:
            t=cv2.imread(str(Path(__file__).resolve().parent/('shiv-'+name+'.png')),cv2.IMREAD_GRAYSCALE)
            if t is None:return False
            templates[name]=[(scale,cv2.resize(t,None,fx=.5*scale,fy=.5*scale)) for scale in (.83,.91,1,1.09,1.19)]
        _SHIV_TEMPLATES=templates
    matches=[]
    for name,(origin,box) in SHIV_PANELS.items():
        x,y,x2,y2=box
        panel=cv2.resize(regions[name][:,:,:3],((x2-x)//2,(y2-y)//2),interpolation=cv2.INTER_AREA)
        gray=cv2.cvtColor(panel,cv2.COLOR_RGB2GRAY if rgb else cv2.COLOR_BGR2GRAY)
        best=(-1.,None,None)
        for scale,t in _SHIV_TEMPLATES[name]:
            _,score,_,loc=cv2.minMaxLoc(cv2.matchTemplate(gray,t,cv2.TM_CCOEFF_NORMED))
            if score>best[0]:best=(score,(x+2*loc[0]-origin[0],y+2*loc[1]-origin[1]),scale)
        if best[0]<.76:return False
        matches.append(best)
    a,b=matches
    return abs(a[1][0]-b[1][0])<=38 and abs(a[1][1]-b[1][1])<=28 and abs(a[2]-b[2])<=.11

def classify_image(frame,rgb=False):
    h,w=frame.shape[:2]
    x1,y1,x2,y2=REGIONS['lower']
    if shiv_lime(frame[int(h*y1):int(h*y2),int(w*x1):int(w*x2)],rgb):
        regions={n:frame[round(y*h/540):round(y2*h/540),round(x*w/1280):round(x2*w/1280)]
                 for n,(_, (x,y,x2,y2)) in SHIV_PANELS.items()}
        if shiv_match(regions,rgb):return SHIV_THEME
    scores=image_scores(frame,rgb)
    manufacturer=classify(scores)
    if ironclad_needed(scores,manufacturer):
        h,w=frame.shape[:2]
        regions={n:frame[round(y*h/540):round(y2*h/540),round(x*w/1280):round(x2*w/1280)] for n,(x,y,x2,y2) in IRONCLAD_ROIS.items()}
        if ironclad_match(regions,rgb,blue_view=manufacturer=='RSI') or ironclad_console_match(regions,rgb):return 'Drake Interplanetary'
    if drake_detail_needed(scores,manufacturer):
        h,w=frame.shape[:2]
        detail={n:detail_score(frame[int(h*y1):int(h*y2),int(w*x1):int(w*x2)],spec,rgb)
                for n,spec in DRAKE_DETAIL.items() for x1,y1,x2,y2 in (spec[0],)}
        if drake_signature(detail):return 'Drake Interplanetary'
    return manufacturer


def region_scores(frame,rgb=False):
    import cv2,numpy as np
    h,s,v=cv2.split(cv2.cvtColor(frame[:,:,:3],cv2.COLOR_RGB2HSV if rgb else cv2.COLOR_BGR2HSV))
    m=(s>=55)&(v>=155)
    return {name:100.*np.count_nonzero(m&(h>=lo)&(h<=hi))/h.size for name,(lo,hi) in BANDS.items()}

def image_scores(frame,rgb=False):
    h,w=frame.shape[:2]
    return {n:region_scores(frame[int(h*y1):int(h*y2),int(w*x1):int(w*x2)],rgb)
            for n,(x1,y1,x2,y2) in REGIONS.items()}

def classify(scores):
    candidates=[]
    for name in BANDS:
        left,right=(scores[k][name] for k in ('left','right'))
        panel=max(scores[k][name] for k in ('lower','overhead'))
        if min(left,right)<.40 or panel<.40:continue
        # Require the same hue family to dominate both HUD strips and at least
        # one instrument region. Unknown or ambiguous views never switch.
        def dominates(k):
            v=scores[k];return v[name]>=1.4*max([.12]+[x for n,x in v.items() if n!=name])
        if not dominates('left') or not dominates('right'):continue
        if not any(scores[k][name]>=.40 and dominates(k) for k in ('lower','overhead')):continue
        candidates.append(name)
    return candidates[0] if len(candidates)==1 else None

class Lock:
    def __init__(self):self.locked=None;self.pending=None;self.count=0
    def feed(self,name):
        if not name or name==self.locked:
            self.pending=None;self.count=0;return None
        if name==self.pending:self.count+=1
        else:self.pending=name;self.count=1
        if self.count<3:return None
        self.locked=name;self.pending=None;self.count=0;return name
    @property
    def interval(self):return SEARCH_SECONDS if self.pending or not self.locked else LOCKED_SECONDS

def game_client():
    # Read only the exact game window, never other foreground programs.
    u=c.windll.user32
    h=u.GetForegroundWindow()
    if not h or u.IsIconic(h):return None
    name=c.create_unicode_buffer(256);u.GetWindowTextW(h,name,256)
    if name.value.strip()!='Star Citizen':return None
    pid=W.DWORD();u.GetWindowThreadProcessId(h,c.byref(pid))
    k=c.windll.kernel32
    k.OpenProcess.restype=W.HANDLE
    k.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD]
    handle=k.OpenProcess(0x1000,False,pid.value)
    if not handle:return None
    try:
        path=c.create_unicode_buffer(1024);size=W.DWORD(len(path))
        if not k.QueryFullProcessImageNameW(handle,0,path,c.byref(size)):return None
        if path.value.rsplit('\\',1)[-1].lower()!='starcitizen.exe':return None
    finally:k.CloseHandle(handle)
    rect=W.RECT();pt=W.POINT()
    if not u.GetClientRect(h,c.byref(rect)) or not u.ClientToScreen(h,c.byref(pt)):return None
    if rect.right<800 or rect.bottom<450:return None
    return h,pt.x,pt.y,rect.right,rect.bottom

def scan(cap,client,allow_fps=False):
    import numpy as np
    h,x,y,w,height=client
    scores={}
    lower_lime=False
    for n,(x1,y1,x2,y2) in REGIONS.items():
        if c.windll.user32.GetForegroundWindow()!=h:return None
        box={'left':x+int(w*x1),'top':y+int(height*y1),
             'width':int(w*(x2-x1)),'height':int(height*(y2-y1))}
        pixels=np.asarray(cap.grab(box))
        scores[n]=region_scores(pixels)
        if n=='lower':lower_lime=shiv_lime(pixels)
    if c.windll.user32.GetForegroundWindow()!=h:return None
    if lower_lime:
        regions={}
        for n,(_, (x1,y1,x2,y2)) in SHIV_PANELS.items():
            if c.windll.user32.GetForegroundWindow()!=h:return None
            left=round(x1*w/1280);top=round(y1*height/540)
            box={'left':x+left,'top':y+top,'width':round(x2*w/1280)-left,'height':round(y2*height/540)-top}
            regions[n]=np.asarray(cap.grab(box))
        if c.windll.user32.GetForegroundWindow()!=h:return None
        if shiv_match(regions):return SHIV_THEME
    manufacturer=classify(scores)
    if ironclad_needed(scores,manufacturer):
        regions={}
        for n,(x1,y1,x2,y2) in IRONCLAD_ROIS.items():
            if c.windll.user32.GetForegroundWindow()!=h:return None
            left=round(x1*w/1280);top=round(y1*height/540)
            box={'left':x+left,'top':y+top,'width':round(x2*w/1280)-left,'height':round(y2*height/540)-top}
            regions[n]=np.asarray(cap.grab(box))
        if c.windll.user32.GetForegroundWindow()!=h:return None
        if ironclad_match(regions,blue_view=manufacturer=='RSI') or ironclad_console_match(regions):return 'Drake Interplanetary'
    if drake_detail_needed(scores,manufacturer):
        detail={}
        for n,spec in DRAKE_DETAIL.items():
            x1,y1,x2,y2=spec[0]
            if c.windll.user32.GetForegroundWindow()!=h:return None
            box={'left':x+int(w*x1),'top':y+int(height*y1),'width':int(w*x2)-int(w*x1),'height':int(height*y2)-int(height*y1)}
            detail[n]=detail_score(np.asarray(cap.grab(box)),spec)
            # Early exit: avoid further captures when a required marker is absent.
            if detail[n]<spec[-1]:break
        if c.windll.user32.GetForegroundWindow()!=h:return None
        if drake_signature(detail):manufacturer='Drake Interplanetary'
    if manufacturer or not allow_fps:return manufacturer
    from fps_compass import compass_visible,FPS
    box={'left':x+int(w*.40),'top':y,'width':int(w*.20),'height':int(height*.075)}
    detected=compass_visible(np.asarray(cap.grab(box)))
    return FPS if detected and c.windll.user32.GetForegroundWindow()==h else None
