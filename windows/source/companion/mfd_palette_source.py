"""V47 appearance-only adapter. Reads one explicitly selected Flight Nexus profile."""
from pathlib import Path
import json,os
CATALOG=json.loads(Path(__file__).with_name('mfd_palette_catalog.json').read_text(encoding='utf8'))
def read_owner_palette(theme_state):
    if theme_state is None:return None
    config=theme_state.with_name('mfd_palette_source.json')
    try:
        entry=json.loads(config.read_text(encoding='utf8'))
        if entry.get('source')!='managed-local-beta31':return None
        source=Path(os.environ['LOCALAPPDATA'])/'FlightNexusInstallerV28QA'/'data'/'nexus_appearance.json'
        name=json.loads(source.read_text(encoding='utf8')).get('theme')
        row=CATALOG.get(name)
        if row:return row['theme'],dict(row['palette'])
    except (OSError,ValueError,AttributeError,TypeError,KeyError):pass
    return None
