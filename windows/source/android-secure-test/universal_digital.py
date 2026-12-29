"""One manual keyboard or mouse tap; called only inside approved bridge."""
import ctypes as c,time
from ctypes import wintypes as w
from shield_trial import BODY,INPUT,KEY,MOUSE,game_focused
from universal_bindings import KEYS,MODIFIERS,MOUSE as BUTTONS
VK={'SPACE':32,'TAB':9,'ENTER':13,'BACKSPACE':8,'-':0xbd,'=':0xbb,',':0xbc,'.':0xbe,'/':0xbf,';':0xba,'[':0xdb,']':0xdd}
VK.update({x:ord(x) for x in KEYS if len(x)==1 and x.isalnum()})
VK.update({'F'+str(i):111+i for i in range(1,13)})
VK.update({'NUMPAD'+str(i):0x60+i for i in range(10)})
MOD={'Left Alt':0xa4,'Right Alt':0xa5,'Left Ctrl':0xa2,'Right Ctrl':0xa3,'Left Shift':0xa0,'Right Shift':0xa1}
M={'Left':(1,2,4,0),'Right':(2,8,16,0),'Middle':(4,32,64,0),'X1':(5,128,256,1),'X2':(6,128,256,2)}
def send(binding,hold):
    if hold not in (.08,.55):return False
    return _send(binding,hold)

def send_camera_slot(slot,save):
    if type(slot) is not int or not 1<=slot<=9 or type(save) is not bool:return False
    return _send(['Keyboard','NUMPAD'+str(slot),'None'],1.25 if save else .08,advanced=True)

def _send(binding,hold,advanced=False):
    if not game_focused():return False
    u=c.WinDLL('user32',use_last_error=True)
    u.GetAsyncKeyState.argtypes=(c.c_int,);u.GetAsyncKeyState.restype=c.c_short
    u.MapVirtualKeyW.argtypes=(w.UINT,w.UINT);u.MapVirtualKeyW.restype=w.UINT
    u.SendInput.argtypes=(w.UINT,c.POINTER(INPUT),c.c_int);u.SendInput.restype=w.UINT
    def held(v):return bool(u.GetAsyncKeyState(v)&0x8000)
    if any(held(v) for v in (1,2,4,5,6,0x10,0x11,0x12,0x5b,0x5c)):return False
    def key(v,up):
        sc=u.MapVirtualKeyW(v,4)
        if not sc:raise OSError('Unmapped key')
        return INPUT(1,BODY(key=KEY(0,sc&255,8|(2 if up else 0)|(1 if sc>>8 else 0),0,0)))
    if binding[0]=='Keyboard' and len(binding)==3 and binding[1] in KEYS and binding[2] in MODIFIERS:
        v=VK[binding[1]]
        if held(v):return False
        if advanced and held(VK['F4']):return False
        ids=([VK['F4']] if advanced else ([MOD[binding[2]]] if binding[2]!='None' else []))+[v]
        events=[(key(v,False),key(v,True)) for v in ids]
    elif binding[0]=='Mouse' and len(binding) in (2,3) and binding[1] in BUTTONS and (len(binding)==2 or binding[2] in MOD):
        v,down,up,data=M[binding[1]]
        events=[(key(MOD[binding[2]],False),key(MOD[binding[2]],True))] if len(binding)==3 else []
        events.append((INPUT(0,BODY(mouse=MOUSE(0,0,data,down,0,0))),INPUT(0,BODY(mouse=MOUSE(0,0,data,up,0,0)))))
    else:return False
    def emit(e):return u.SendInput(1,c.byref(e),c.sizeof(INPUT))==1
    modified_mouse=binding[0]=='Mouse' and len(binding)==3
    pending=[];ok=False
    try:
        if not game_focused():return False
        for index,(down,up) in enumerate(events):
            if advanced and index==1:
                time.sleep(.56)
                if not held(VK['F4']) or held(v):break
            if modified_mouse and index==1:
                time.sleep(.060)
                # Never send an unmodified fire click when the requested chord is not held.
                if not held(MOD[binding[2]]) or held(M[binding[1]][0]):break
            if not game_focused() or not emit(down):break
            pending.append(up)
        else:
            time.sleep(hold);ok=game_focused()
    finally:
        for index,up in enumerate(reversed(pending)):
            if not emit(up):ok=False
            if advanced and len(pending)==2 and index==0:time.sleep(.04)
            # Give the game time to observe the mouse release before lifting the modifier.
            if modified_mouse and len(pending)==2 and index==0:time.sleep(.040)
    return ok
