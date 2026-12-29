"""Opt-in read-only Flight Deck Lights projection. No commands or cached guesses."""
import json,time
def read_ship_lights(profile,now=time.time):
    if not (profile/"flightdeck_lights_preview.enabled").is_file():
        return None
    try:
        with (profile/"flightdeck_lights_preview.json").open(encoding="utf-8") as handle:
            raw=handle.read(256)
            if handle.read(1):return "unknown"
        data=json.loads(raw)
        state=data.get("state")
        ts=data.get("t")
        age=int(now()*1000)-ts if type(ts) is int else None
        if data.get("v")==1 and state in ("on","off") and age is not None and 0<=age<=1700:
            return state
    except (OSError,ValueError,TypeError,AttributeError):
        pass
    return "unknown"

