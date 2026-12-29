"""Passive owner-candidate event adapter. Does not recognize speech, send inputs or change pairing."""
import json
import math
import os
from pathlib import Path
import tempfile
import time
import uuid

FILE = 'mfd-ai-animation.json'
SCHEMA = 1
LIMITS = {'wake': 6.5, 'listening': 7.0, 'reply': 1.25, 'exit': 1.25}

def new_turn():
    return uuid.uuid4().hex

def publish_phase(profile, turn, phase, clock=time.time, *, style="violet"):
    if not isinstance(turn, str) or len(turn) != 32 or any(c not in '0123456789abcdef' for c in turn):
        raise ValueError('Invalid turn id')
    if phase not in LIMITS or style not in ('violet','gunblue'):
        raise ValueError('Unknown phase')
    path = Path(profile) / FILE
    tmp = None
    try:
        with tempfile.NamedTemporaryFile('w', encoding='ascii', dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            json.dump({'v': SCHEMA, 'turn': turn, 'profile': style, 'phase': phase, 'updated': clock()}, f, separators=(',', ':'))
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)

def read_phase(profile, clock=time.time):
    try:
        with (Path(profile) / FILE).open('rb') as f:
            raw = f.read(257)
        if len(raw) > 256:
            return None
        d = json.loads(raw)
        state, turn, style = d['phase'], d['turn'], d['profile']
        if d['v'] != SCHEMA or style not in ('violet','gunblue') or state not in LIMITS:
            return None
        if not isinstance(turn, str) or len(turn) != 32 or any(c not in '0123456789abcdef' for c in turn):
            return None
        age = clock()-d['updated']
        if not math.isfinite(age) or not 0 <= age < LIMITS[state]:
            return None
        return {'v': SCHEMA, 'turn': turn, 'profile': style, 'phase': state, 'lease_ms': max(1, int((LIMITS[state]-age)*1000))}
    except (OSError, AttributeError, TypeError, ValueError, KeyError):
        return None

def add_phase(existing_reply, profile, clock=time.time):
    """Add opt-in visual data without changing the legacy reply shape."""
    reply = dict(existing_reply)
    phase = read_phase(profile, clock)
    if phase is not None and (not reply.get('playing') or reply.get('profile')==phase['profile']):
        reply['emma_motion' if phase['profile']=='violet' else 'onyx_motion'] = phase
    return reply
