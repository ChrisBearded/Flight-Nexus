"""Reads the game-owned local 5.0 telemetry credential without saving or displaying it."""
import os,re,shutil,xml.etree.ElementTree as ET
from pathlib import Path

def valid(value):
    if isinstance(value,str):
        value=value.strip()
        if 1<=len(value)<=128 and all(32<=ord(c)<=126 for c in value):return value
    return None

def credential(root=None):
    root=Path(root) if root is not None else Path(os.environ.get('ProgramFiles',r'C:\Program Files'))/'Roberts Space Industries'/'StarCitizen'/'LIVE'
    try:
        cfg=root/'user.cfg'
        if cfg.is_file() and cfg.stat().st_size<1024*1024:
            rows=re.findall(r'(?im)^\s*server\.game\.telemetry\.passphrase\s*=\s*([^\r\n]+)',cfg.read_text(encoding='utf-8-sig'))
            if rows:
                override=valid(rows[-1].strip().strip('"'))
                if override:return override
    except (OSError,UnicodeError):pass
    try:
        profiles=sorted((root/'USER'/'Client').glob('*/Profiles/default/attributes.xml'),key=lambda p:p.stat().st_mtime_ns,reverse=True)
    except OSError:return None
    for p in profiles:
        try:
            if p.stat().st_size>1024*1024:continue
            for row in ET.parse(p).getroot().iter('Attr'):
                if row.get('name')=='GameTelemetryPassphrase':
                    phrase=valid(row.get('value'))
                    if phrase:return phrase
        except (OSError,ET.ParseError,UnicodeError):continue
    return None

