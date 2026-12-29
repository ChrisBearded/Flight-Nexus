"""Local snapshot of UEX live locations; exact aliases only."""
from pathlib import Path
import json,re,unicodedata
HERE=Path(__file__).resolve().parent
SYSTEMS={'Stanton','Pyro','Nyx'}
def key(text):
    text=unicodedata.normalize('NFKD',str(text)).encode('ascii','ignore').decode().lower()
    return ' '.join(re.findall(r'[a-z0-9]+',text.replace('&',' and ').replace("'","")))
def aliases(text):
    k=key(text);s=re.sub(r'([a-z])([0-9])',r'\1 \2',k)
    s=re.sub(r'([0-9])([a-z])',r'\1 \2',s)
    variants={k,s,k.replace(' ','')}
    words={'0':'zero','1':'one','2':'two','3':'three','4':'four','5':'five','6':'six','7':'seven','8':'eight','9':'nine'}
    variants.add(' '.join(words.get(x,x) for x in s.split()))
    if k.endswith(' station'):variants.add(k[:-8])
    return {v for v in variants if v}
def create():
    records={}
    for kind in ('planets','moons','cities','space_stations','outposts','poi'):
        data=json.loads((HERE/(kind+'.json')).read_text(encoding='utf-8-sig'))['data']
        for r in data:
            system=r.get('star_system_name')
            if system not in SYSTEMS or not r.get('is_available_live') or not r.get('is_visible') or r.get('is_decommissioned'):continue
            name=r['name'];nick=r.get('nickname') or name
            parent=r.get('moon_name') or r.get('planet_name') or ''
            query=name.split(' (')[0] if r.get('is_jump_point') else name
            if nick=='Grim HEX':query='Grim HEX';name='Grim HEX'
            ak=aliases(name)|aliases(nick)|aliases(query)
            if re.match(r'^[A-Z]{3}-L[1-5] ',name):ak|=aliases(name.split(' ',1)[1])
            if name=='Area 18':ak|={'area eighteen','area18'}
            if name=='New Babbage':ak|={'new badge','new babage'}
            if name=='MicroTech':ak|={'micro tech','micro tek'}
            if name.startswith('Pyro ') and name.split()[-1] in ('I','IV','V'):ak.add('pyro '+{'I':'one','IV':'four','V':'five'}[name.split()[-1]])
            if name.startswith("People's Service Station"):
                tail=name.split()[-1];ak|=aliases('P S S '+tail)|aliases('station '+tail)
            rec={'name':name,'query':query,'system':system,'parent':parent,'kind':kind,'marker':bool(r.get('has_quantum_marker',kind in ('planets','moons'))),'aliases':ak}
            ident=(key(query),system,key(parent))
            if ident in records:
                prev=records[ident];prev['aliases']|=ak;prev['marker']|=rec['marker']
            else:records[ident]=rec
    # Independently observed in the current live map; not the UEX trade catalog.
    for name in ('Transit Point Glaciem Alpha','Transit Point Glaciem Bravo','Transit Point Glaciem Charlie'):
        # Alpha and Charlie require confirmation of the exact map name before adding.
        if name!='Transit Point Glaciem Bravo':continue
        records[(key(name),'Nyx','')]={'name':name,'query':name,'system':'Nyx','parent':'','kind':'observed map marker','marker':True,'aliases':aliases(name)}
    for r in records.values():
        a=set(r['aliases'])
        for x in list(a):
            a|={key(x+' in '+r['system']),key(x+' '+r['system']),key(r['system']+' '+x)}
            if r['parent']:a|={key(x+' on '+r['parent']),key(x+' '+r['parent'])}
        r['aliases']=frozenset(a)
    return tuple(sorted(records.values(),key=lambda r:(r['system'],r['name'],r['parent'])))
PLACES=create()
# Accept these exact speech spellings only after checking real names and aliases.
_SPEECH_ALIASES = {
    'everus harbor': ('everest harbor', 'everus harbored', 'everest harbored',
                      'everus harbour', 'everest harbour', 'everus harbor d', 'everest harbor d',
                      'everest harbor hurston', 'everus harbored hurston', 'everest harbored hurston'),
    'lorville': ('loreville', 'lore ville', 'lordville', 'lord ville', 'lowerville', 'lower ville', 'lauraville', 'louisville', 'lor vill', 'lawrville', 'laurville', 'lawville', 'lauraville', 'lore bill'),
    'hurston': ('herston', 'hursten', 'hurst on', 'hurst town', 'hurstown', 'hearston', 'hirston'),
    'orison': ('orizon', 'orrison', 'orisson', 'horizon', 'ori son', 'or i son', 'orris on'),
}
def _speech_lookup(k):
    for qualifier in (' in stanton',' stanton'):
        if k.endswith(qualifier):k=k[:-len(qualifier)]
    if k.startswith('stanton '):k=k[len('stanton '):]
    intended=next((name for name, spellings in _SPEECH_ALIASES.items() if k in spellings),None)
    if intended is None:return []
    return [r for r in PLACES if r['system']=='Stanton' and key(r['name'])==intended]
def lookup(q):
    k=key(q)
    # Treat the system qualifier as a constraint, not part of a namesake's title.
    # Keep exact names; never guess from the current system or use fuzzy matching.
    k=re.sub(r'\bnix\b','nyx',k)
    k=re.sub(r'\b(in|within|inside|on) (?:the )?(stanton|pyro|nyx)(?: star)? system$',r'in \2',k)
    k=re.sub(r'\b(?:within|inside) (?:the )?(stanton|pyro|nyx)$',r'in \1',k)
    k=re.sub(r'^(?:in )?(?:the )?(stanton|pyro|nyx)(?: star)? system (.+)$',r'\1 \2',k)
    k=re.sub(r'\b(in|and) the (stanton|pyro|nyx)$',r'\1 \2',k)
    k=re.sub(r'\bgateway and (stanton|pyro|nyx)$',r'gateway in \1',k)
    # Preserve exact real names first; fix only observed speech aliases.
    exact=[r for r in PLACES if k in r['aliases']]
    if exact:return exact
    # Whisper's exact observed transcription. Preserve the requested system
    # and leave an unqualified gateway ambiguous instead of guessing.
    heard_nyx=re.fullmatch(r'nick(?: s|s) gateway( in (?:stanton|pyro|nyx))?',k)
    if heard_nyx:
        return lookup('nyx gateway'+(heard_nyx.group(1) or ''))
    if k in {'left ski','leftski','left ski in nyx','left ski nyx','nyx left ski','left ski in nix'}:
        return [r for r in PLACES if r['name']=='Levski' and r['system']=='Nyx' and r['marker']]
    return [r for r in PLACES if k in r['aliases']] or _speech_lookup(k)
def label(r):
    return r['name']+' / '+r['system']+(' / '+r['parent'] if r['parent'] else '')
if __name__=='__main__':
    from collections import Counter
    print('Destinations',len(PLACES),'quantum candidates',sum(r['marker'] for r in PLACES),Counter(r['system'] for r in PLACES))
    for q in ['new badge','new babbage','levski','nyx gateway','nyx gateway in pyro','terminus','area eighteen','arc l one']:
        print(q,[label(r) for r in lookup(q)])
