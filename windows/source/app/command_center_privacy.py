"""Preview-only local preference, independent of camera tracking or FreeTrack."""
import os,json
from pathlib import Path
def path():
    return Path(os.environ['FLIGHT_NEXUS_DATA_DIR'])/'head-tracker'/'preview_privacy.json'
def hidden():
    try:
        value=json.loads(path().read_text(encoding='utf-8'))
        return value.get('hidden') is True
    except (OSError,ValueError,TypeError,AttributeError):
        return True
def save(value):
    p=path();p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_suffix('.tmp')
    t.write_text(json.dumps({'hidden':bool(value)},indent=2),encoding='utf-8')
    t.replace(p)
