"""Bounded, screen-only Skyline route QA for the measured 2560x1080 display."""
import os,time,ctypes,re,threading
from pathlib import Path
HERE=Path(__file__).resolve().parent
from navigation_catalog import key,PLACES
class RouteError(RuntimeError):pass
SIZE=(2560,1080)
def includes(text,name):
    return (' '+key(name)+' ') in (' '+key(text)+' ')
def confirm_panel(text,query):
    return includes(text,'quantum travel') and includes(text,query) and includes(text,'current location') and includes(text,'cancel')
def selected_panel(text,query):
    lines=[key(x) for x in text.splitlines()]
    return key(query) in lines
def search_result(text,query,system):
    # Deliberately refuse multiple results, unknown counts and unexpected system.
    lines=[key(x) for x in text.splitlines()]
    return any(re.fullmatch(r'results 1',x) for x in lines) and any(includes(x,system+' system') for x in lines) and any(x==key(query) for x in lines)
def microtech_exact_rows(readings,coords):
    if len(readings)!=3 or len(coords)!=3:
        return None
    planet=[]
    depots=0
    for i,row in enumerate(readings):
        exact=any(v=='microtech' for v in row)
        depot=any(re.fullmatch(r'microtech logistics depot(?: [a-z0-9 ]+)?',v) for v in row)
        if exact and depot:
            # A seemingly exact read could just be a truncated depot label.
            return None
        if exact:
            if any(v.startswith('microtech ') for v in row):
                return None
            planet.append(coords[i])
        elif depot:
            depots+=1
        else:
            return None
    return planet[0] if len(planet)==1 and depots==2 else None
def route_panel_match(lines,query,system):
    """Exact full result label under the intended system, never position alone."""
    target=key(query);wanted=key(system+' system')
    systems={'stanton system','pyro system','nyx system'}
    normalized=[(round(y),key(text)) for y,text in lines if text]
    search_exact=any(text==target for y,text in normalized if 112<=y<=150)
    # The caret can obscure a letter in the search text. Use the exact row
    # and system as the authority when the visible list is fully accounted for.
    totals=[int(m.group(1)) for y,text in normalized if 150<y<190
            if (m:=re.fullmatch(r'results ([1-9]\d*)',text))]
    if len(totals)!=1:return None,search_exact
    current=None;matches=[]; headers=[]
    for y,text in sorted(normalized):
        if y<185:continue
        header=re.fullmatch(r'(stanton|pyro|nyx) system(?: [vV]+)?',text)
        if header:
            current=header.group(1)+' system';headers.append(y)
        elif ' system' in text:
            current=None
        elif text==target and 218<=y<=686:
            matches.append((current,y))
    if not headers or not matches:return None,search_exact
    if len(matches)>totals[0]:return None,search_exact
    if not search_exact and len(matches)!=totals[0]:return None,False
    if any(group is None for group,_ in matches):return None,search_exact
    exact=[y for group,y in matches if group==wanted]
    return (exact[0] if len(exact)==1 else None),search_exact or bool(exact)

def positioned_text(data,origin_y=0,scale=2):
    """Merge words on the same visual baseline, including split OCR blocks."""
    words=[]
    required=('text','left','top','height','conf')
    for text,x,y,h,confidence in zip(*(data.get(k,[]) for k in required)):
        try:
            if not str(text).strip() or float(confidence)<25:continue
            words.append((float(y)+float(h)/2,float(x),str(text)))
        except (TypeError,ValueError):continue
    rows=[]
    for y,x,text in sorted(words):
        if not rows or abs(rows[-1][0]-y)>scale*6:rows.append((y,[]))
        rows[-1][1].append((x,text))
    return [(origin_y+y/scale,' '.join(text for _,text in sorted(parts))) for y,parts in rows]

class GameUI:
    def __init__(self,allowed,report):
        from windows_keys import is_star_citizen_focused,focused_process_name,press_hotkey
        from PIL import ImageGrab,ImageOps
        import pytesseract
        self.focus=is_star_citizen_focused;self.process=focused_process_name;self.press=press_hotkey
        self.ImageGrab=ImageGrab;self.ImageOps=ImageOps;self.ocr=pytesseract
        self.hide_ocr_console(self.ocr.pytesseract)
        self.ocr.pytesseract.tesseract_cmd=os.environ['FLIGHT_NEXUS_TESSERACT']
        self.allowed=allowed;self.report=report
        self.user=ctypes.windll.user32
        self.deadline=time.monotonic()+45
        self.close_status='Map not closed.'
    @staticmethod
    def hide_ocr_console(module):
        import subprocess
        original=module.subprocess_args
        if getattr(original,'__flight_nexus_hidden__',False):return
        def hidden(*args,**kwargs):
            options=original(*args,**kwargs)
            if hasattr(subprocess,'CREATE_NO_WINDOW'):
                options['creationflags']=options.get('creationflags',0)|subprocess.CREATE_NO_WINDOW
            return options
        hidden.__flight_nexus_hidden__=True
        module.subprocess_args=hidden
    def check(self):
        if time.monotonic()>self.deadline:raise RouteError('Navigation timed out.')
        if not self.allowed() or not self.focus() or self.process().lower()!='starcitizen.exe':raise RouteError('Cancelled or Star Citizen lost focus.')
        # Primary monitor layout verified during this QA; refuse other configurations.
        if self.user.GetSystemMetrics(0)!=SIZE[0] or self.user.GetSystemMetrics(1)!=SIZE[1]:raise RouteError('Map calibration requires 2560x1080 primary display.')
    def pause(self,seconds):
        until=time.monotonic()+seconds
        while time.monotonic()<until:self.check();time.sleep(min(.10,max(0,until-time.monotonic())))
    def shot(self):
        self.check()
        return self.ImageGrab.grab(bbox=(0,0,*SIZE),all_screens=True)
    def read(self,im,box,psm=6):
        self.check()
        c=self.ImageOps.autocontrast(self.ImageOps.grayscale(im.crop(box)))
        c=c.resize((c.width*2,c.height*2))
        try:text=self.ocr.image_to_string(c,config=f'--psm {psm}',timeout=2.5)
        except RuntimeError as e:raise RouteError('Map OCR unavailable: '+str(e))
        self.check()
        return text
    def glare_read(self,im,box):
        self.check()
        import cv2,numpy as np
        g=cv2.cvtColor(np.array(im.crop(box)),cv2.COLOR_RGB2GRAY)
        g=cv2.morphologyEx(g,cv2.MORPH_TOPHAT,cv2.getStructuringElement(cv2.MORPH_RECT,(13,13)))
        _,g=cv2.threshold(g,0,255,cv2.THRESH_BINARY+cv2.THRESH_OTSU)
        g=cv2.copyMakeBorder(255-g,8,8,8,8,cv2.BORDER_CONSTANT,value=255)
        g=cv2.resize(g,None,fx=3,fy=3,interpolation=cv2.INTER_CUBIC)
        try:text=self.ocr.image_to_string(g,config='--psm 7',timeout=2.5)
        except RuntimeError as e:raise RouteError('Map OCR unavailable: '+str(e))
        self.check();return text
    def gateway_row(self,im,query,system):
        # Two visible, independently verified system groups, each with one exact gateway.
        # Do not guess a row based on system order or highlighted selection.
        count=key(self.glare_read(im,(508,151,616,177)))
        if count!='results 2':return None
        groups=[]
        for header,name,y in [((508,185,710,215),(552,231,733,251),243),((508,289,712,318),(549,342,735,368),353)]:
            h=key(self.glare_read(im,header))
            if h not in ('nyx system','pyro system','stanton system'):
                h=key(self.read(im,header,7))
            wider=name
            reads={key(self.glare_read(im,wider)),key(self.read(im,wider,7))}
            reads.discard('')
            n=key(query) if reads=={key(query)} else ''
            if h not in ('nyx system','pyro system','stanton system') or n!=key(query):return None
            groups.append((h,n,y))
        self.report('Gateway search groups: '+str(groups))
        if len({g[0] for g in groups})!=2:return None
        found=[y for h,n,y in groups if h==key(system+' system')]
        return found[0] if len(found)==1 else None
    def template(self,im,name,box):
        import cv2,numpy as np
        c=cv2.cvtColor(np.array(im.crop(box)),cv2.COLOR_RGB2GRAY)
        t=cv2.imread(str(HERE/(name+'.png')),0)
        if t is None:raise RouteError('Missing map calibration template.')
        return float(cv2.minMaxLoc(cv2.matchTemplate(c,t,cv2.TM_CCOEFF_NORMED))[1])
    def map_state(self,im):
        # Both independently observed map icons must be present.
        a,b=self.map_scores(im)
        return a>=.78 and b>=.82
    def map_scores(self,im):
        return self.template(im,'map-search-icon',(440,95,530,170)),self.template(im,'map-nav-icon',(1300,930,1420,1025))
    def open_map(self):
        im=self.shot();a,b=self.map_scores(im)
        if a>=.78 and b>=.82:return
        if a>=.78 or b>=.82:raise RouteError('Map state ambiguous; open Skyline manually.')
        self.report('Opening Skyline (F2)')
        self.keypress('F2',.09)
        for _ in range(4):
            self.pause(.9)
            if self.map_state(self.shot()):return
        raise RouteError('Skyline did not open or could not be verified; no route clicks sent.')
    def close_map(self):
        # A verified route is not invalidated by a failed or cancelled close.
        try:
            if not self.map_state(self.shot()):
                self.close_status='Route verified; map state uncertain. Check MobiGlass.';return
            self.report('Route verified; closing Skyline (F2)')
            self.keypress('F2',.09)
            for _ in range(3):
                self.pause(.7);a,b=self.map_scores(self.shot())
                if a<.65 and b<.65:
                    self.pause(.4);a,b=self.map_scores(self.shot())
                    if a<.65 and b<.65:
                        self.close_status='Route verified; Skyline closed.';return
            self.close_status='Route verified; map closure could not be confirmed. Close manually.'
        except RouteError as e:self.close_status='Route verified; automatic close stopped: '+str(e)
    def keypress(self,k,hold=.065):
        self.check();self.press(k,hold=hold,method='scancode');self.check()
    def click(self,x,y):
        self.check();self.user.SetCursorPos(x,y);self.pause(.35);self.keypress('Mouse Left',.16);self.pause(.40)
    def type_text(self,text,hold=.065,gap=.065):
        keys={' ':'SPACE','-':'-','.':'.',"'":"'",'&':'SHIFT+7'}
        for c in text.lower():
            if c.isascii() and c.isalnum():k=c
            elif c in keys:k=keys[c]
            else:raise RouteError('Unsupported character in map search; select manually.')
            self.keypress(k,hold);self.pause(gap)
    def exact_three_rows(self,im,query):
        # One verified system header and three fully visible search rows.
        # Read whole labels, not the autocomplete text or highlighted row.
        target=key(query)
        matches=[]
        for box,y in (((573,236,858,256),252),((573,288,858,308),303),((573,340,858,360),355)):
            ordinary=key(self.read(im,box,7))
            glare=key(self.glare_read(im,box))
            if ordinary==target and glare==target:
                matches.append(y)
            elif not all(v.startswith(target+' ') for v in (ordinary,glare)):
                return None
        return matches[0] if len(matches)==1 else None
    def microtech_planet_row(self,im,query,system,count,group):
        # Second reading of the observed three-result Stanton list.
        # Never infer a match from position, autocomplete, or highlight.
        if key(query)!='microtech' or key(system)!='stanton' or key(count)!='results 3':
            return None
        if not re.fullmatch(r'stanton system(?: [v]{1,3})?',key(group)):
            return None
        readings=[]
        coords=(252,303,355)
        for box in ((573,236,858,256),(573,288,858,308),(573,340,858,360)):
            a=key(self.read(im,box,7))
            b=key(self.glare_read(im,box))
            readings.append((a,b))
        self.report('MicroTech row labels: '+repr(readings))
        return microtech_exact_rows(readings,coords)
    def pane_search(self,im,query,system):
        self.check()
        from PIL import Image
        y=107; scale=3
        c=self.ImageOps.grayscale(im.crop((497,y,877,684)))
        # The live panel is translucent; isolate the bright labels first.
        # Cropping left of x=515 includes the start of each system heading.
        c=c.point(lambda value: 0 if value>=158 else 255)
        c=c.resize((c.width*scale,c.height*scale),Image.Resampling.BICUBIC)
        try:
            raw=self.ocr.image_to_data(c,config='--psm 11',output_type=self.ocr.Output.DICT,timeout=1.8)
        except RuntimeError:
            return None,False
        self.check()
        return route_panel_match(positioned_text(raw,y,scale),query,system)

    def find_search_row(self,query,system,quick=False):
        im=self.shot()
        if not self.map_state(im):raise RouteError('Map state not verified.')
        row,field_ok=self.pane_search(im,query,system)
        if row is not None:
            self.report('Verified exact result '+query+' in '+system+'; selecting row.')
            return row,True
        if quick:return None,field_ok
        if key(query).endswith(' gateway'):
            row=self.gateway_row(im,query,system)
            if row is not None:
                self.report('Verified the gateway under '+system+'.')
                return row,True

        # Verified against the owner 2560x1080 Skyline capture. The older boxes
        # cut off the first letters in this Nyx panel. Do not relax route checks.
        if key(query)=='levski' and key(system)=='nyx':
            typed=self.read(im,(501,119,564,147),7)
            counter=self.read(im,(512,154,633,177),7)
            heading=self.read(im,(515,188,705,216),7)
            result=self.read(im,(557,233,810,253),7)
            if key(typed)==key(query) and search_result('\n'.join((counter,heading,result)),query,system):
                self.report('Levski search verified: one exact Nyx result.')
                return 250,True
        # Try the proven tight crops first. Keep the general pass as fallback.
        row=None
        count=self.glare_read(im,(528,157,630,179))
        if key(count) in ('results 1','results 3'):
            group=self.glare_read(im,(531,191,700,219))
            if key(count)=='results 3' and key(group)==key(system+' system'):
                row=self.exact_three_rows(im,query)
            elif key(count)=='results 1':
                name=self.glare_read(im,(575,236,855,255))
                if search_result('\n'.join((count,group,name)),query,system):row=250
        if row is not None:return row,True
        im=self.shot()
        if not self.map_state(im):raise RouteError('Map state not verified.')
        search=self.read(im,(495,110,840,147),7)
        count=self.read(im,(520,158,880,184),7)
        group=self.read(im,(528,184,855,230),7)
        name=self.read(im,(574,231,862,257),7)
        results='\n'.join((count,group,name))
        self.report('Map search: '+key(search)+' | '+key(results))
        row=250 if search_result(results,query,system) else None
        if row is None and key(query)=='microtech' and key(search)=='microtech':
            row=self.microtech_planet_row(im,query,system,count,group)
        namesake_systems={r['system'] for r in PLACES if key(r['query'])==key(query)}
        if row is None and (key(query).endswith(' gateway') or len(namesake_systems)>1):
            for _ in range(2):
                im=self.shot()
                if not self.map_state(im):raise RouteError('Map state not verified.')
                row=self.gateway_row(im,query,system)
                if row is not None:break
                self.pause(.5)
        if row is not None:return row,True
        # Do not interpret a blinking caret or one bad OCR pass as a confirmed typo.
        # An exact reading from either fresh capture is enough to stop retyping.
        readings=[key(search)]
        for _ in range(2):
            im=self.shot()
            if not self.map_state(im):raise RouteError('Map state not verified.')
            readings.append(key(self.glare_read(im,(495,110,840,147))))
            if key(query) in readings:break
            self.pause(.25)
        self.report('Search text verification: '+repr(readings))
        return None,field_ok or key(query) in readings
    def search_for(self,query,system):
        # One edit per request. Read late results without clicking/typing again.
        if not self.map_state(self.shot()):raise RouteError('Map state not verified.')
        self.report('Searching '+query+' in '+system)
        # In the live 2560x1080 view (including HUD drift), the left text
        # area accepted focus while the lower/right part only hovered.
        self.click(536,126)
        focus=None
        for _ in range(2):
            im=self.shot()
            if not self.map_state(im):raise RouteError('Map state not verified.')
            head=key(self.read(im,(498,149,676,218),6))
            if 'recent' in head and 'all results' in head:
                focus='empty';break
            if re.search(r'\bresults \d+\b',head):
                focus='existing';break
            self.pause(.25)
        if focus is None:
            raise RouteError('Skyline search did not open its input panel; no keys or route were sent.')
        self.report('Skyline search input panel opened ('+focus+').')
        if focus=='existing':
            self.keypress('CTRL+A')
        self.type_text(query,.065,.085)
        self.pause(.42)
        row,typed=self.find_search_row(query,system)
        if row is not None:return row
        for _ in range(2):
            self.report('Waiting for exact '+query+' result in '+system+'.')
            self.pause(.36)
            row,confirmed=self.find_search_row(query,system,quick=True)
            typed=typed or confirmed
            if row is not None:return row
        if typed:
            raise RouteError('Search text entered, but no exact result in '+system+' was verified. No route was sent; Skyline remains open.')
        raise RouteError('Search field could not be verified. Nothing was retyped and no route was sent; Skyline remains open.')
    def fast_route_button(self,im,query):
        # Read the single caption line before expensive whole-panel OCR.
        from PIL import Image,ImageOps
        x,y,scale=595,607,3
        crop=ImageOps.autocontrast(ImageOps.grayscale(im.crop((x,y,894,655))))
        crop=crop.resize((crop.width*scale,crop.height*scale),Image.Resampling.BICUBIC)
        try:
            d=self.ocr.image_to_data(crop,config='--psm 7',output_type=self.ocr.Output.DICT,timeout=.9)
        except RuntimeError:
            return None
        self.check()
        words=[i for i,t in enumerate(d['text']) if str(t).strip() and float(d['conf'][i])>=25]
        # Skyline puts fuel cost and capacity on this same button.
        tokens=[key(d['text'][i]) for i in words]
        hits=[i for i in words if key(d['text'][i])=='route' and float(d['conf'][i])>=50]
        if len(hits)!=1 or any(t in ('invalid','cancel','remove','clear','no','unavailable') for t in tokens):
            return None
        i=hits[0]
        # Ignore only the route/fuel icons and the numeric readout. Never
        # interpret a different action containing the word Route as Plot.
        if any(t.isalpha() and len(t)>2 and t not in ('route','scu') for t in tokens):
            return None
        xx=x+(d['left'][i]+d['width'][i]/2)/scale
        yy=y+(d['top'][i]+d['height'][i]/2)/scale
        if not (609<=xx<=890 and 615<=yy<=650):return None
        verified=selected_panel(self.read(im,(550,175,900,235),6),query)
        if not verified:
            verified=key(self.glare_read(im,(575,184,889,216)))==key(query)
        if not verified:
            self.report('Route label visible; selected destination did not verify.')
            return None
        self.report('Verified destination and Route on the fast caption read.')
        return round(xx),round(yy)

    def route_button_point(self,im,query):
        if not self.map_state(im):return None
        fast=self.fast_route_button(im,query)
        if fast is not None:return fast
        from PIL import Image,ImageOps
        # Search actual visible text, not a memorized click point. Include the
        # left side of the detail title and the whole bottom button band.
        for threshold in (158,None):
            x,y=550,172;scale=3
            section=ImageOps.grayscale(im.crop((x,y,897,661)))
            section=(section.point(lambda n:0 if n>=threshold else 255)
                     if threshold is not None else ImageOps.autocontrast(section))
            section=section.resize((section.width*scale,section.height*scale),Image.Resampling.BICUBIC)
            try:
                result=self.ocr.image_to_data(section,config='--psm 11',output_type=self.ocr.Output.DICT,timeout=1.8)
            except RuntimeError:continue
            self.check()
            lines=positioned_text(result,y,scale)
            title=any(text==key(query) for yy,text in ((yy,key(t)) for yy,t in lines) if 175<=yy<=228)
            band=[key(t) for yy,t in lines if 608<=yy<=658]
            if any(includes(t,'invalid') or includes(t,'cancel route') for t in band):return None
            if not title:continue
            candidates=[]
            for token,left,top,w,h,conf in zip(*(result.get(k,[]) for k in ('text','left','top','width','height','conf'))):
                try:
                    xx=x+(float(left)+float(w)/2)/scale
                    yy=y+(float(top)+float(h)/2)/scale
                    if key(token)=='route' and float(conf)>=50 and 609<=xx<=889 and 609<=yy<=654:
                        candidates.append((round(xx),round(yy)))
                except (TypeError,ValueError):continue
            if len(candidates)==1:
                self.report('Verified exact destination and visible Route button.')
                return candidates[0]
            if len(candidates)>1:return None
        return None
    def plot(self,r,already_open=False):
        query=r['query'];system=r['system']
        if not r['marker']:raise RouteError('Destination has no verified quantum marker.')
        # Only F2 and verified map UI interactions; no quantum or flight controls.
        self.open_map()
        row=self.search_for(query,system)
        self.click(665,row);self.pause(.32)
        for _ in range(3):
            button=self.route_button_point(self.shot(),query)
            if button is not None:break
            self.pause(.20)
        else:raise RouteError('Selected destination or Route button not verified.')
        self.click(*button);self.pause(.8)
        for _ in range(2):
            panel=self.read(self.shot(),(1600,220,2015,700),6)
            self.report('Route panel: '+key(panel))
            if confirm_panel(panel,query):
                self.close_map();return True
            self.pause(.5)
        raise RouteError('Game did not confirm the requested route. Map left open for review.')
