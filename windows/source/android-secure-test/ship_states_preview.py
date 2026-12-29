"""Opt-in ship telemetry snapshot: whitelisted fields, tested age, no game actions."""
import json,time
KEYS=('lights','doors','gear','vtol')
def read_ship_states(profile,now=time.time):
    if not (profile/'flightdeck_ship_states_preview.enabled').is_file():return None
    result=dict.fromkeys(KEYS,'unknown')
    try:
        with (profile/'flightdeck_ship_states_preview.json').open(encoding='utf-8') as source:
            raw=source.read(512)
            if source.read(1):return result
        v=json.loads(raw); tick=v.get('t'); states=v.get('states')
        if v.get('v')!=2 or type(tick) is not int or not isinstance(states,dict) or not 0<=int(now()*1000)-tick<=1800:return result
        for key in KEYS:
            valid=('on','off','deploying','retracting') if key in ('gear','vtol') else ('on','off')
            if states.get(key) in valid:result[key]=states[key]
    except (OSError,ValueError,TypeError,AttributeError):
        pass
    return result

