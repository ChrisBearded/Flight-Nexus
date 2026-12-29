"""Offline, version-pinned quantum-drive catalog for Flight Nexus.

The local user catalog is authoritative on collisions and is never overwritten.
The snapshot is attributed and must be reviewed before public distribution.
"""
import json, math
from pathlib import Path
from drive_catalog import validate_catalog

BUILTIN_FILE=Path(__file__).with_name('quantum_drives_builtin.json')
CORE=('name','size','v','a1','a2')
META=('manufacturer','grade','class','engage_speed','spool_up_time',
      'cooldown_time','calibration_delay','fuel_consumption','uuid')

def load_built_in(path=BUILTIN_FILE):
    """Return a validated, source-labelled catalog. Never fetch at runtime."""
    data=json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if not isinstance(data,dict) or not isinstance(data.get('drives'),list):
        raise ValueError('Invalid built-in drive snapshot')
    if data.get('records')!=len(data['drives']) or not data.get('game_version'):
        raise ValueError('Built-in drive snapshot count/version mismatch')
    # Reuse the application's existing numeric and duplicate validations.
    validated=validate_catalog({'drives':[
        {key:d.get(key) for key in CORE} for d in data['drives']
    ]})
    known={(d['size'],d['name'].casefold()):d for d in data['drives']}
    output=[]
    for row in validated['drives']:
        metadata=known[(row['size'],row['name'].casefold())]
        entry={**row,'origin':'game snapshot'}
        for field in META:
            value=metadata.get(field)
            if field in ('engage_speed','spool_up_time','cooldown_time',
                         'calibration_delay','fuel_consumption'):
                if value is not None:
                    if type(value) not in (float,int) or not math.isfinite(value) or value<0:
                        raise ValueError('Invalid game-data '+field+' for '+row['name'])
            elif value is not None and not isinstance(value,str):
                raise ValueError('Invalid metadata '+field+' for '+row['name'])
            entry[field]=value
        output.append(entry)
    return {'game_version':data['game_version'],'snapshot_date':data.get('snapshot_date',''),
            'source':data.get('source',''),
            'source_url':data.get('source_url',''),
            'attribution':data.get('attribution',''),
            'drives':output}

def merged_drives(builtin, local):
    """Merge without modifying either source; user's custom values win."""
    result={f"S{d['size']} - {d['name']}":dict(d) for d in builtin['drives']}
    for d in local['drives']:
        key=f"S{d['size']} - {d['name']}"
        # Keep reference metadata for the user's custom version, if applicable,
        # but label the numeric values explicitly as user-defined.
        result[key]={**result.get(key,{}),**d,'origin':'custom override'}
    return dict(sorted(result.items(),key=lambda kv:(int(kv[0].split(' ',1)[0][1:]),kv[0].casefold())))
