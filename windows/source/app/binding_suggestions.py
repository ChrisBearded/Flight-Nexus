"""Translate only supported, unambiguous digital inputs; no game writes."""
from collections import defaultdict
from universal_bindings import KEYS,MODIFIERS,conflicts,validate,ACTIONS
KEY_ALIAS={'minus':'-','equals':'=','comma':',','period':'.','slash':'/','semicolon':';','lbracket':'[','rbracket':']','return':'ENTER','backspace':'BACKSPACE'}
KEY_ALIAS.update({'np_'+str(i):'NUMPAD'+str(i) for i in range(10)})
MOD_ALIAS={'lalt':'Left Alt','ralt':'Right Alt','lctrl':'Left Ctrl','rctrl':'Right Ctrl','lshift':'Left Shift','rshift':'Right Shift'}
MOUSE_ALIAS={'button1':'Left','button2':'Right','button3':'Middle','button4':'X1','button5':'X2'}
def translate(r):
    if r['modifiers'] or r['shared']:return None
    s=r['input']
    if s.startswith('kb1_'):
        parts=s[4:].split('+')
        if len(parts)==1:m='None'
        elif len(parts)==2 and parts[0] in MOD_ALIAS:m=MOD_ALIAS[parts.pop(0)]
        else:return None
        k=KEY_ALIAS.get(parts[0],parts[0].upper())
        if k in KEYS:return ['Keyboard',k,m]
    if s.startswith('mouse1_') and s[7:] in MOUSE_ALIAS:return ['Mouse',MOUSE_ALIAS[s[7:]]]
    return None
def suggest(rows,current):
    by=defaultdict(list); skipped={}
    for r in rows:
        a=r['suggested']
        if a not in ACTIONS:continue
        b=translate(r)
        if b is not None and b not in by[a]:by[a].append(b)
        else:skipped.setdefault(a,[]).append(r['input'])
    candidates={a:b[0] for a,b in by.items() if len(b)==1}
    for a,b in by.items():
        if len(b)>1:skipped.setdefault(a,[]).append('Multiple compatible inputs')
    # Remove conflicting suggestions, recompute against retained defaults/draft.
    while True:
        v={'joystick_enabled':current['joystick_enabled'],'bindings':dict(current['bindings'],**candidates)}
        pairs=conflicts(v)
        bad={a for pair in pairs for a in pair if a in candidates}
        if not bad:break
        for a in bad:
            candidates.pop(a);skipped.setdefault(a,[]).append('Conflicts with another Flight Deck action')
    return candidates,skipped
def free_virtual(current,action,device,preferred):
    if not 1<=device<=16:raise ValueError('Invalid virtual device')
    used={b[2] for a,b in current['bindings'].items() if a!=action and b[0]=='Joystick' and b[1]==device}
    if 1<=preferred<=128 and preferred not in used:return preferred
    for b in range(1,129):
        if b not in used:return b
    raise ValueError('No unused virtual buttons')
