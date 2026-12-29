"""Read-only Star Citizen XML export review. Never writes game profiles."""
import re, xml.etree.ElementTree as ET
from pathlib import Path
from collections import defaultdict

# Only exact, verified action IDs are suggested; everything else remains visible.
KNOWN={
 ('seat_general','v_set_mining_mode'):'Mining Mode',
 ('seat_general','v_set_salvage_mode'):'Salvage Mode',
 ('spaceship_mining','v_mining_use_consumable1'):'Mining Module 1',
 ('spaceship_mining','v_mining_use_consumable2'):'Mining Module 2',
 ('spaceship_mining','v_mining_use_consumable3'):'Mining Module 3',
 ('spaceship_mining','v_toggle_mining_laser_type'):'Mining Laser Switch',
 ('spaceship_defensive', 'v_shield_raise_level_forward'):'Shield Raise Front',
 ('spaceship_defensive', 'v_shield_raise_level_back'):'Shield Raise Rear',
 ('spaceship_defensive', 'v_shield_raise_level_left'):'Shield Raise Left',
 ('spaceship_defensive', 'v_shield_raise_level_right'):'Shield Raise Right',
 ('spaceship_defensive', 'v_shield_raise_level_up'):'Shield Raise Top',
 ('spaceship_defensive', 'v_shield_raise_level_down'):'Shield Raise Bottom',
 ('spaceship_defensive','v_shield_reset_level'):'Shield Balance',
 ('spaceship_movement','v_toggle_landing_system'):'Landing Gear',
 ('spaceship_movement','v_atc_request'):'Call ATC',
 ('spaceship_movement','v_master_mode_cycle_long'):'SCM / NAV',
 ('lights_controller','v_lights'):'Lights',
 ('spaceship_general','v_flightready'):'Flight Ready',
 ('spaceship_general','v_toggle_all_doors'):'Doors',
 ('spaceship_movement','v_vtol_toggle'):'VTOL',
 ('spaceship_hud','mobiglas'):'Navigation',
 ('seat_general','v_toggle_scan_mode'):'Scanner',
}
def classify(value):
    if re.fullmatch(r'js[1-9][0-9]*_button[1-9][0-9]*',value):return 'Joystick button'
    if re.fullmatch(r'js[1-9][0-9]*_.+',value):return 'Joystick other'
    if re.fullmatch(r'mouse[1-9][0-9]*_.+',value):return 'Mouse'
    if re.fullmatch(r'kb[1-9][0-9]*_.+',value):return 'Keyboard'
    return 'Other'
def review(path):
    with Path(path).open('rb') as f: raw=f.read(4*1024*1024+1)
    if len(raw)>4*1024*1024:raise ValueError('XML exceeds 4 MiB limit')
    # Restrict encoding to UTF-8 (no UTF-16/32 bypass), reject DTD/entity declarations.
    xml=raw.decode('utf-8-sig')
    if '\x00' in xml or re.search(r'<!\s*(DOCTYPE|ENTITY)',xml,re.I):raise ValueError('Unsupported XML declarations')
    root=ET.fromstring(xml)
    if root.tag.lower()!='actionmaps':raise ValueError('Not a Star Citizen ActionMaps export')
    rows=[]; seen=set()
    for amap in root.iter('actionmap'):
        context=amap.get('name','')
        for a in amap.findall('action'):
            name=a.get('name','')
            for b in a.findall('rebind'):
                value=b.get('input','').strip().lower()
                if not value or value.endswith('_'):continue
                extra=tuple(sorted((k,v) for k,v in b.attrib.items() if k!='input'))
                row=(context,name,value,extra)
                if row in seen:continue
                seen.add(row)
                rows.append(dict(context=context,action=name,input=value,kind=classify(value),
                                 suggested=KNOWN.get((context,name),''),
                                 modifiers=extra))
                if len(rows)>20000:raise ValueError('Too many bindings')
    groups=defaultdict(set)
    for r in rows:groups[r['input']].add((r['context'],r['action']))
    for r in rows:r['shared']=len(groups[r['input']])>1
    return rows
