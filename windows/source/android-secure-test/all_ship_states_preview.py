"""Fresh, opt-in, allowlisted ship state projection."""
import json,time
KEYS=('lights','doors','gear','vtol','mode','power','engines','weapons','shields','decoupled','cruise')
WARNINGS=('power','engines','weapons','shields')
def read_all_ship_states(profile,now=time.time):
    if not (profile/'flightdeck_all_states_preview.enabled').is_file():return None
    result=dict.fromkeys((*KEYS,'stagger','gimbal'),'unknown')
    try:
        with (profile/'flightdeck_all_states_preview.json').open(encoding='utf-8') as source:
            raw=source.read(4096)
            if source.read(1):return result
        v=json.loads(raw);stamp=v.get('t');states=v.get('states')
        if v.get('v')!=3 or type(stamp) is not int or not 0<=int(now()*1000)-stamp<=1800 or not isinstance(states,dict):return result
        for k in KEYS:
            allowed=('nav','scm','stealth') if k=='mode' else ('on','off','deploying','retracting') if k in ('gear','vtol') else ('on','off')
            if states.get(k) in allowed:result[k]=states[k]
        warnings=v.get('warnings')
        if isinstance(warnings,dict) and v.get('actor')!='on_foot':
            for k in WARNINGS:
                if warnings.get(k) in ('minor','major'):result[k+'_warning']=warnings[k]
        if v.get('actor')=='on_foot':return dict.fromkeys((*KEYS,'stagger','gimbal'),'unknown')
        if v.get('actor')=='seated':
            counts=v.get('countermeasures')
            if isinstance(counts,dict):
                for key in ('decoy_count','noise_count'):
                    value=counts.get(key)
                    if type(value) is int and 0<=value<=4294967295:result[key]=value
            cooler=v.get('cooler')
            if isinstance(cooler,dict):
                if cooler.get('coolers') in ('on','off'):result['coolers']=cooler['coolers']
                if cooler.get('coolers_warning') in ('minor','major'):result['coolers_warning']=cooler['coolers_warning']
            for k in ('stagger','gimbal'):
                if v.get(k) in ('on','off'):result[k]=v[k]
    except (OSError,ValueError,TypeError,AttributeError):pass
    return result

