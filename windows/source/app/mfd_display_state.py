"""Preview-only export of display state. No commands or input hooks."""
from pathlib import Path
import json, os
from theme_engine import PALETTES, DEFAULT, color

MFD_THEMES={'Flight Nexus (Default)': 'default', 'Drake Interplanetary': 'drake', 'RSI': 'rsi', 'Aegis Dynamics': 'aegis', 'Anvil Aerospace': 'anvil', 'Origin Jumpworks': 'origin', 'Argo Astronautics': 'argo', 'Crusader Industries': 'crusader', 'Gatac Manufacture': 'gatac', 'Banu': 'banu', 'MISC': 'misc', 'Kruger Intergalactic': 'kruger', "Grey's Market": 'grey', 'Greys Market': 'grey'}

def publish(theme):
    if theme not in PALETTES:
        theme=DEFAULT
    bg,panel,accent,border=PALETTES[theme]
    light=theme=='Origin Jumpworks'
    palette=dict(name=theme,background=bg,panel=panel,accent=accent,border=border,
                 surface='#edf2f5' if light else bg,
                 ink=color('#e2f3fb',theme),muted=color('#97bbd0',theme),light=light)
    try:
        path=Path(os.environ["FLIGHT_NEXUS_DATA_DIR"])/"mfd_display_state.json"
        temp=path.with_suffix(".tmp")
        temp.write_text(json.dumps({"theme":MFD_THEMES.get(theme,"default"),"source_theme":theme,"palette":palette}),encoding="utf-8")
        temp.replace(path)
    except (KeyError,OSError):
        return False
    return True
