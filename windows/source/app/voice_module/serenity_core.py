"""Offline Serenity Companion command catalogue and conservative parser.
No Star Citizen input or microphone access happens in this module.
"""
from __future__ import annotations
import copy
import json
import os
import re
import time
import uuid
from pathlib import Path

VERSION = "0.1.11"
COMMANDS = [
    ("scm", "Combat / SCM mode", "combat mode, scm mode, switch to combat, engage combat mode"),
    ("nav", "Navigation / NAV mode", "navigation mode, nav mode, switch to nav, travel mode"),
    ("quantum_prepare", "Prepare quantum", "prepare quantum, spool quantum, quantum drive on"),
    ("quantum_engage", "Engage quantum", "engage quantum, start quantum jump, jump now"),
    ("gear_down", "Landing gear down", "landing gear down, gear down, deploy landing gear"),
    ("gear_up", "Landing gear up", "landing gear up, gear up, retract landing gear"),
    ("lights_on", "Lights on", "lights on, ship lights on, turn on lights"),
    ("lights_off", "Lights off", "lights off, ship lights off, turn off lights"),
    ("engines_on", "Engines on", "engines on, start engines, power engines"),
    ("engines_off", "Engines off (confirm)", "engines off, shut down engines, stop engines"),
    ("power_on", "Power on", "power on, start ship power, ship power on"),
    ("power_off", "Power off (confirm)", "power off, shut down power, ship power off"),
    ("shields", "Shields", "shields up, activate shields, shields on"),
    ("medpen", "MedPen / self heal", "heal, heal myself, heal me, medpen, use medpen, healing"),
    ("medgun", "MedGun / medical tool", "medgun, equip medgun, equip medical gun, medical tool, equip medical tool"),
    ("grenade_equip", "Equip grenade", "grenade, grenades, equip grenade, equip grenades, select grenade, switch to grenades, ready grenade"),
    ("missile_mode", "Missile mode", "missiles, missile mode, engage missiles, turn on missiles, switch missiles, switch to missiles, activate missiles, arm missiles, select missiles"),
    ("missile_launch", "Launch missiles", "launch missiles, launch missile, fire missiles, fire missile, attack missile, attack missiles, missile attack, shoot missiles"),
    ("deploy_flares", "Deploy flares / decoys", "deploy flares, release flares, launch flares, deploy decoys, launch decoys, release decoys, drop flares"),
    ("deploy_chaff", "Deploy chaff / noise", "deploy chaff, release chaff, launch chaff, deploy noise, release noise, drop chaff"),
    ("auto_walk", "Auto walk", "auto walk, start walking"),
]
# Categories do not change any binding.
DANGEROUS = {"engines_off", "power_off"}
NON_KEY_ACTIONS = set()
CATEGORIES = ('Ship', 'FPS', 'Universal')
MODES = ('All', 'Ship', 'FPS')
FPS_IDS = {'medpen', 'medgun', 'grenade_equip', 'auto_walk'}
MODE_PHRASES = {'ship mode':'Ship', 'infantry mode':'FPS', 'all commands':'All'}
def active_mode(config):
    # Categories organize commands only; never restrict by a saved mode.
    return 'All'
def command_category(config,cid):
    stored=config.get('command_categories',{}).get(cid)
    if stored in CATEGORIES:return stored
    if cid in FPS_IDS:return 'FPS'
    if any(c==cid for c,_,_ in COMMANDS):return 'Ship'
    custom=custom_command(config,cid)
    if custom and normalize(custom['name']) in ('scanner','open all doors','ship doors','warhorn','call hanger','call hangar','salvage mode'):
        return 'Ship'
    return 'Universal'
def command_enabled(config,cid):
    # Every existing command remains enabled until its switch is explicitly OFF.
    # This single check also protects tap, repeat, hold, sequence and chain paths.
    if config.get('command_disabled',{}).get(cid) is True:
        return False
    return active_mode(config)=='All' or command_category(config,cid) in ('Universal',active_mode(config))
HOLD_STOP_ALL = ('stop movement','release all held keys')
def hold_stops(config,cid):
    raw=config.get('hold_stop_aliases',{}).get(cid,'stop walking' if cid=='auto_walk' else '')
    return [normalize(x) for x in raw.split(',') if normalize(x)] if isinstance(raw,str) else []
def can_hold(config,cid):
    custom=custom_command(config,cid)
    return bool(not is_sequence(config,cid) and config.get('hold_enabled',{}).get(cid,False) and cid not in DANGEROUS
                and not (custom and custom.get('requires_confirmation')) and hold_stops(config,cid))
def validate_hold(config,cid,bind,aliases,stop,confirmed=False,repeat=False):
    if confirmed or repeat or cid in DANGEROUS:
        raise ValueError('Continuous hold cannot be combined with repeat or confirmation.')
    from windows_keys import parse_hold_binding
    parse_hold_binding(bind)
    starts,stops=validate_repeat_control_aliases(config,cid,aliases,stop)
    if set(stops)&set(starts):raise ValueError('Start and stop phrases must be different.')
    return stops
def available_hold_stop_all(config):
    occupied={p for cid,_,_ in all_commands(config) for p in aliases_for(config,cid)}
    for cid,_,_ in all_commands(config):
        if can_repeat(config,cid):
            for mode in ('start','stop'):occupied.update(repeat_control_phrases(config,cid,mode))
    return [p for p in HOLD_STOP_ALL if p not in occupied]
SEQUENCE_CANCEL = ('cancel sequence','stop sequence')
def is_sequence(config,cid):
    return cid in config.get('sequences',{})
def available_sequence_cancel(config):
    occupied={p for cid,_,_ in all_commands(config) for p in aliases_for(config,cid)}
    for cid,_,_ in all_commands(config):
        if can_hold(config,cid):occupied.update(hold_stops(config,cid))
        if can_repeat(config,cid):
            for mode in ('start','stop'):occupied.update(repeat_control_phrases(config,cid,mode))
    return [p for p in SEQUENCE_CANCEL if p not in occupied]
def validate_sequence(steps,parse_binding):
    if not isinstance(steps,list) or not 2<=len(steps)<=12:
        raise ValueError('A sequence must contain 2 to 12 actions.')
    clean=[]
    for i,step in enumerate(steps,1):
        try:
            if not isinstance(step,dict):raise ValueError('Invalid action.')
            name=step.get('name','').strip()
            bind=step.get('binding','').strip()
            if not bind or len(bind)>80:raise ValueError('Assign a keyboard or mouse binding.')
            if len(name)>70:raise ValueError('Action name must be at most 70 characters.')
            parse_binding(bind)
            hold=validate_press_duration(step.get('hold',.09))
            delay=float(step.get('delay',.5))
            if not 0<=delay<=15:raise ValueError('Delay must be 0 to 15 seconds.')
            clean.append(dict(name=name or f'Action {i}',binding=bind,hold=hold,delay=round(delay,2)))
        except (ValueError,TypeError,AttributeError) as exc:raise ValueError(f'Action {i}: {exc}') from exc
    if sum(x['hold']+x['delay'] for x in clean)>120:raise ValueError('Sequence must finish within 120 seconds.')
    return clean
def save_sequence(config,cid,name,aliases,category,confirmed,steps,parse_binding):
    clean=validate_sequence(steps,parse_binding)
    if category not in CATEGORIES:raise ValueError('Choose a category.')
    name=name.strip()
    if not name or len(name)>70:raise ValueError('Enter a name up to 70 characters.')
    if cid is None:
        cid=add_custom_command(config,name,aliases,'',confirmed)
    else:
        custom=custom_command(config,cid)
        if not custom or not is_sequence(config,cid):raise ValueError('Select an existing multi-action command.')
        validate_aliases(config,cid,aliases)
        custom.update(name=name,requires_confirmation=bool(confirmed))
        config['aliases'][cid]=aliases.strip()
    config.setdefault('sequences',{})[cid]=clean
    config['keybindings'][cid]=''
    config.setdefault('command_categories',{})[cid]=category
    config.setdefault('hold_enabled',{}).pop(cid,None)
    config.setdefault('repeat_enabled',{}).pop(cid,None)
    return cid
def available_mode_phrases(config):
    # Retired mode-switch phrases cannot silently restrict commands.
    return {}

DEFAULT_CONFIG = {
    "schema": 1,
    "command_mode": "All",
    "dynamic_chaining": True,
    "speech_pause_tolerance": 2.0,
    "mic_gain_db": 0.0,
    "speech_engine": "sherpa",
    "chain_action_delay": 0.3,
    "command_categories": {},
    "command_disabled": {},  # persistent per-ID opt-out; absence means ON
    "sequences": {},
    "hold_enabled": {},
    "hold_stop_aliases": {},
    "wake_word": "serenity",
    "wake_aliases": [],
    "wake_window_seconds": 7,
    "wake_confidence": 65,
    "wake_chime": False,
    "command_execution_tone": False,
    "door_overlay": {"enabled": True, "position": "Top right", "size": 100, "opacity": 94, "seconds": 3},
    "test_mode": True,  # Safe by default; must explicitly enable live key output
    "keyboard_method": "scancode",
    "game_only": True,
    "mic_device_name": "",
    "model_path": "",
    "custom_commands": [],  # [{id, name, requires_confirmation}]
    "press_durations": {},  # seconds per command; defaults to a tap
    "repeat_enabled": {},   # per-command opt-in, never on by default
    "repeat_intervals": {}, # seconds after each completed press; defaults to 3.0
    "repeat_start_aliases": {}, # optional custom voice phrases for starting repeat
    "repeat_stop_aliases": {},  # optional custom voice phrases for stopping repeat
    "keybindings": {cmd_id: "" for cmd_id, _, _ in COMMANDS},
    "aliases": {cmd_id: phrases for cmd_id, _, phrases in COMMANDS},
}


def validate_press_duration(value) -> float:
    """Limit voice-triggered holds: a timed hold always releases automatically."""
    seconds = float(value)
    if not (0.04 <= seconds <= 5.0) or seconds != seconds:
        raise ValueError('Hold duration must be between 0.04 and 5.0 seconds.')
    return round(seconds, 2)


def duration_for(config: dict, cmd_id: str) -> float:
    try:
        return validate_press_duration(config.get('press_durations', {}).get(cmd_id, 0.09))
    except (ValueError, TypeError):
        return 0.09


def validate_repeat_interval(value) -> float:
    seconds = float(value)
    if not (0.5 <= seconds <= 120.0) or seconds != seconds:
        raise ValueError('Repeat interval must be between 0.5 and 120 seconds.')
    return round(seconds, 2)


def repeat_interval_for(config: dict, cmd_id: str) -> float:
    try:
        return validate_repeat_interval(config.get('repeat_intervals', {}).get(cmd_id, 3.0))
    except (ValueError, TypeError):
        return 3.0


def can_repeat(config: dict, cmd_id: str) -> bool:
    custom = custom_command(config, cmd_id)
    return (not is_sequence(config,cmd_id) and cmd_id not in DANGEROUS and
            not (custom and custom.get('requires_confirmation')) and
            bool(config.get('repeat_enabled', {}).get(cmd_id, False)))


def config_path() -> Path:
    override = os.environ.get("FLIGHT_NEXUS_VOICE_SETTINGS")
    if override: return Path(override)
    root = os.environ.get("APPDATA") or str(Path.home())
    return Path(root) / "Voice Command Recognition Preview" / "settings.json"


def model_folder() -> Path:
    return Path(__file__).resolve().parents[2] / "models" / "vosk-model-small-en-us-0.15"


def load_config(path: Path | None = None) -> dict:
    path = path or config_path()
    config = copy.deepcopy(DEFAULT_CONFIG)
    if path.exists():
        try:
            saved = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(saved, dict):
                for k, v in saved.items():
                    if k in config and k not in ("keybindings", "aliases", "custom_commands", "press_durations", "repeat_enabled", "repeat_intervals", "repeat_start_aliases", "repeat_stop_aliases", "command_disabled"):
                        config[k] = v
                # Only allow safe, unique custom IDs. Never overwrite built-in actions.
                known = {cid for cid, _, _ in COMMANDS}
                seen = set()
                if isinstance(saved.get("custom_commands"), list):
                    for cmd in saved["custom_commands"][:200]:
                        if not isinstance(cmd, dict):
                            continue
                        cid = cmd.get("id")
                        name = cmd.get("name")
                        if (not isinstance(cid, str) or
                            not re.fullmatch(r"custom_[a-z0-9_]{1,48}", cid) or
                            cid in known or cid in seen or
                            not isinstance(name, str) or not name.strip()):
                            continue
                        seen.add(cid)
                        config["custom_commands"].append({
                            "id": cid,
                            "name": name.strip()[:70],
                            "requires_confirmation": bool(cmd.get("requires_confirmation", False)),
                        })
                allowed = known | seen
                # Ignore malformed flags and stale IDs; do not trust arbitrary JSON
                # to disable unrelated commands or special safety controls.
                flags = saved.get('command_disabled',{})
                config['command_disabled'] = {
                    cid: True for cid,disabled in flags.items()
                    if cid in allowed and disabled is True
                } if isinstance(flags,dict) else {}
                for nested in ("keybindings", "aliases"):
                    if isinstance(saved.get(nested), dict):
                        for key, value in saved[nested].items():
                            if key in allowed and isinstance(value, str):
                                config[nested][key] = value
                # Newly introduced, unassigned commands must not steal existing
                # user-defined aliases. Do not change any saved alias or key binding.
                saved_aliases = saved.get("aliases", {})
                if not isinstance(saved_aliases, dict):
                    saved_aliases = {}
                for medical in ("medpen", "medgun", "grenade_equip", "missile_mode", "missile_launch", "deploy_flares", "deploy_chaff", "auto_walk"):
                    if medical not in saved_aliases:
                        occupied = {normalize(x) for cid, value in config["aliases"].items()
                                    if cid != medical for x in value.split(",")}
                        for field in ("repeat_start_aliases", "repeat_stop_aliases"):
                            prior = saved.get(field, {})
                            if isinstance(prior, dict):
                                occupied.update(normalize(x) for value in prior.values()
                                                if isinstance(value, str) for x in value.split(","))
                        config["aliases"][medical] = ", ".join(
                            x.strip() for x in config["aliases"][medical].split(",")
                            if normalize(x) not in occupied)
                # Loading old saved settings is backward compatible. Never trust
                # external JSON to configure an unlimited/stuck press.
                if isinstance(saved.get("press_durations"), dict):
                    for key, value in saved["press_durations"].items():
                        if key in allowed and key not in NON_KEY_ACTIONS:
                            try:
                                config["press_durations"][key] = validate_press_duration(value)
                            except (ValueError, TypeError):
                                pass
                # A custom command needs an alias; skip incomplete imported entries.
                config["custom_commands"] = [
                    cmd for cmd in config["custom_commands"]
                    if config["aliases"].get(cmd["id"], "").strip()
                ]
                allowed = known | {c['id'] for c in config['custom_commands']}
                if isinstance(saved.get('repeat_intervals'), dict):
                    for key, value in saved['repeat_intervals'].items():
                        if key in allowed:
                            try:
                                config['repeat_intervals'][key] = validate_repeat_interval(value)
                            except (ValueError, TypeError):
                                pass
                if isinstance(saved.get('repeat_enabled'), dict):
                    for key, value in saved['repeat_enabled'].items():
                        if key in allowed and type(value) is bool and value:
                            config['repeat_enabled'][key] = True
                for field in ('repeat_start_aliases', 'repeat_stop_aliases'):
                    if isinstance(saved.get(field), dict):
                        for key, value in saved[field].items():
                            if key in allowed and isinstance(value, str) and len(value) <= 1000:
                                config[field][key] = value
                config['command_mode']=active_mode(config)
                categories=saved.get('command_categories',{})
                config['command_categories']={k:v for k,v in categories.items() if k in allowed and v in CATEGORIES} if isinstance(categories,dict) else {}
                # Store only custom sequence entries. Invalid rows remain blocked
                # rather than falling through to a single key action.
                raw_sequences=saved.get('sequences',{})
                config['sequences']={k:v if isinstance(v,list) and len(v)<=12 else []
                    for k,v in raw_sequences.items() if k in allowed and k.startswith('custom_')} if isinstance(raw_sequences,dict) else {}
                for cid in config['sequences']:config['keybindings'][cid]=''
                config['hold_enabled']={}
                config['hold_stop_aliases']={}
                raw=saved.get('hold_stop_aliases',{})
                if isinstance(raw,dict):
                    config['hold_stop_aliases']={k:v for k,v in raw.items() if k in allowed and isinstance(v,str) and len(v)<=1000}
                flags=saved.get('hold_enabled',{})
                if isinstance(flags,dict):
                    for cid,flag in flags.items():
                        if cid not in allowed or flag is not True or is_sequence(config,cid):continue
                        try:
                            validate_hold(config,cid,config['keybindings'].get(cid,''),config['aliases'].get(cid,''),
                                ', '.join(hold_stops(config,cid)),bool((custom_command(config,cid) or {}).get('requires_confirmation')),
                                bool(config['repeat_enabled'].get(cid)))
                            config['hold_enabled'][cid]=True
                        except ValueError:pass
                # No dangerous or confirmation-protected command can auto-repeat.
                config['repeat_enabled'] = {cid: flag for cid, flag in config['repeat_enabled'].items()
                                            if can_repeat(config, cid)}
        except (OSError, ValueError, TypeError):
            pass
    return config


def save_config(data: dict, path: Path | None = None) -> None:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def normalize(value: str) -> str:
    text = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", value.lower())).strip()
    text = re.sub(r"\b(?:mobi|moby) ?glas{1,2}\b", "mobiglas", text)
    text = re.sub(r"\bmobilgass\b", "mobiglas", text)
    return re.sub(r"\bmed (pen|gun)\b", r"med\1", text)


def all_commands(config: dict) -> list[tuple[str, str, str]]:
    """Built-in catalogue plus user-defined keyboard command entries."""
    result = list(COMMANDS)
    for custom in config.get("custom_commands", []):
        if isinstance(custom, dict) and custom.get("id") and custom.get("name"):
            result.append((custom["id"], custom["name"], config.get("aliases", {}).get(custom["id"], "")))
    return result


def custom_command(config: dict, cmd_id: str) -> dict | None:
    return next((c for c in config.get("custom_commands", []) if c["id"] == cmd_id), None)


def aliases_for(config: dict, cmd_id: str) -> list[str]:
    raw = config["aliases"]
    phrases = [normalize(x) for x in raw.get(cmd_id, "").split(",") if normalize(x)]
    # Only extend explicitly configured door phrases, never invent a key binding.
    occupied = {normalize(x) for k,v in raw.items() if k != cmd_id for x in v.split(",")}
    for phrase in list(phrases):
        m = re.fullmatch(r"(open|close|lock|unlock) (?:all )?doors", phrase)
        if m:
            alt = m[1] + (" doors" if " all " in phrase else " all doors")
            if alt not in occupied and alt not in phrases:
                phrases.append(alt)
            if m[1] == "close":
                # Known recognizer confusion, scoped to configured door commands.
                for variant in ("close the doors", "close all the doors",
                                "closed doors", "closed the doors", "closed all doors"):
                    if variant not in occupied and variant not in phrases:
                        phrases.append(variant)
    return phrases


def repeat_control_phrases(config: dict, cmd_id: str, mode: str) -> list[str]:
    """Voice triggers for a repeating command. Absent saved values get convenient
    'Scanner on' / 'Scanner off' defaults, but explicit values are editable.
    """
    if mode not in ('start', 'stop'):
        raise ValueError('Unknown repeating mode.')
    field = 'repeat_start_aliases' if mode == 'start' else 'repeat_stop_aliases'
    saved = config.get(field, {})
    if isinstance(saved, dict) and cmd_id in saved:
        value = saved[cmd_id]
    else:
        name = next((name for cid, name, _ in all_commands(config) if cid == cmd_id), '')
        value = f'{normalize(name)} {"on" if mode == "start" else "off"}' if name else ''
    return [normalize(part) for part in str(value).split(',') if normalize(part)]


def validate_repeat_control_aliases(config: dict, cmd_id: str,
                                    start: str, stop: str) -> tuple[list[str], list[str]]:
    """Prevent an 'on' phrase accidentally triggering another command.

    Overlap with *the same command's* tap aliases is allowed. In that case
    the explicit on/off control takes precedence over the single-tap action.
    """
    def parse(raw: str) -> list[str]:
        if len(raw) > 1000:
            raise ValueError('Keep repeat phrases under 1,000 characters.')
        phrases = [normalize(p) for p in raw.split(',')]
        if not 1 <= len(phrases) <= 20 or any(not p or len(p) > 70 for p in phrases):
            raise ValueError('Provide 1–20 short start and stop phrases (comma-separated).')
        if len(set(phrases)) != len(phrases):
            raise ValueError('Duplicate repeat phrases are not allowed.')
        wake = normalize(str(config.get('wake_word', 'serenity'))) or 'serenity'
        reserved = {'confirm', 'confirm shutdown', 'confirm departure', 'yes confirm',
                    'cancel', 'never mind', 'stop command', 'abort', wake,
                    'stop all repeats', 'stop repeating everything'}
        reserved.update(MODE_PHRASES)
        reserved.update(HOLD_STOP_ALL)
        reserved.update(SEQUENCE_CANCEL)
        if any(p in reserved or p.startswith(wake + ' ') or p.startswith('hey ' + wake + ' ')
               or p.startswith('start repeating ') or p.startswith('stop repeating ')
               for p in phrases):
            raise ValueError('Repeat phrases must not contain wake or reserved control words.')
        return phrases

    start_phrases, stop_phrases = parse(start), parse(stop)
    if set(start_phrases) & set(stop_phrases):
        raise ValueError('A start phrase cannot also be a stop phrase.')
    taken = {p for cid, _, _ in all_commands(config) if cid != cmd_id
             for p in aliases_for(config, cid)}
    for cid, _, _ in all_commands(config):
        if cid != cmd_id and can_repeat(config, cid):
            taken.update(repeat_control_phrases(config, cid, 'start'))
            taken.update(repeat_control_phrases(config, cid, 'stop'))
    for cid,_,_ in all_commands(config):
        if cid!=cmd_id and can_hold(config,cid):taken.update(hold_stops(config,cid))
    overlap = (set(start_phrases) | set(stop_phrases)) & taken
    if overlap:
        raise ValueError(f"Repeat phrase '{sorted(overlap)[0]}' is already assigned to another command.")
    return start_phrases, stop_phrases


def validate_aliases(config: dict, cmd_id: str, aliases: str) -> list[str]:
    """Avoid ambiguous voice input and accidentally using a control keyword."""
    if len(aliases) > 1000:
        raise ValueError("Keep your spoken phrases under 1,000 characters total.")
    phrases = [normalize(x) for x in aliases.split(",")]
    if not phrases or any(not p for p in phrases) or len(phrases) > 20:
        raise ValueError("Provide 1–20 spoken phrases, separated by commas (no blanks).")
    if any(len(p) > 70 for p in phrases):
        raise ValueError("Each spoken phrase must be 70 characters or fewer.")
    if len(set(phrases)) != len(phrases):
        raise ValueError("Duplicate spoken phrases are not allowed.")
    wake = normalize(str(config.get("wake_word", "serenity"))) or "serenity"
    reserved = {"confirm", "confirm shutdown", "confirm departure", "yes confirm",
                "cancel", "never mind", "stop command", "abort", wake, f"hey {wake}",
                "stop all repeats", "stop repeating everything"}
    reserved.update(MODE_PHRASES)
    reserved.update(HOLD_STOP_ALL)
    reserved.update(SEQUENCE_CANCEL)
    if any(p in reserved or p.startswith(wake + " ") or p.startswith("hey " + wake + " ") or
           p.startswith('start repeating ') or p.startswith('stop repeating ') for p in phrases):
        raise ValueError("Don't include the wake phrase or control words in spoken aliases.")
    existing = {p: cid for cid, _, _ in all_commands(config) if cid != cmd_id
                for p in aliases_for(config, cid)}
    for cid, _, _ in all_commands(config):
        if cid != cmd_id and can_repeat(config, cid):
            for control in (repeat_control_phrases(config, cid, 'start') +
                            repeat_control_phrases(config, cid, 'stop')):
                existing[control] = cid
    for cid,_,_ in all_commands(config):
        if cid!=cmd_id and can_hold(config,cid):
            for phrase in hold_stops(config,cid):existing[phrase]=cid
    for phrase in phrases:
        if phrase in existing:
            name = next(name for cid, name, _ in all_commands(config) if cid == existing[phrase])
            raise ValueError(f"'{phrase}' is already used by '{name}'.")
    return phrases


def add_custom_command(config: dict, name: str, aliases: str,
                       keybinding: str, requires_confirmation: bool = False) -> str:
    name = name.strip()
    if not name or len(name) > 70:
        raise ValueError("Enter a command name up to 70 characters.")
    validate_aliases(config, "__new__", aliases)
    if len(config.get("custom_commands", [])) >= 200:
        raise ValueError("Maximum 200 custom commands reached.")
    existing_ids = {cid for cid, _, _ in all_commands(config)}
    cmd_id = "custom_" + uuid.uuid4().hex[:12]
    while cmd_id in existing_ids:
        cmd_id = "custom_" + uuid.uuid4().hex[:12]
    config.setdefault("custom_commands", []).append({
        "id": cmd_id, "name": name,
        "requires_confirmation": bool(requires_confirmation),
    })
    config["aliases"][cmd_id] = aliases.strip()
    config["keybindings"][cmd_id] = keybinding.strip()
    return cmd_id


def delete_custom_command(config: dict, cmd_id: str) -> None:
    if not custom_command(config, cmd_id):
        raise ValueError("Only custom commands can be deleted.")
    config["custom_commands"] = [c for c in config["custom_commands"] if c["id"] != cmd_id]
    config.get("command_categories",{}).pop(cmd_id,None)
    config.get("command_disabled",{}).pop(cmd_id,None)
    config.get("hold_enabled",{}).pop(cmd_id,None)
    config.get("sequences",{}).pop(cmd_id,None)
    config.get("hold_stop_aliases",{}).pop(cmd_id,None)
    config["aliases"].pop(cmd_id, None)
    config["keybindings"].pop(cmd_id, None)
    config.setdefault("press_durations", {}).pop(cmd_id, None)
    config.setdefault("repeat_enabled", {}).pop(cmd_id, None)
    config.setdefault("repeat_intervals", {}).pop(cmd_id, None)
    config.setdefault("repeat_start_aliases", {}).pop(cmd_id, None)
    config.setdefault("repeat_stop_aliases", {}).pop(cmd_id, None)


def cortana_selected(config):
    return normalize(str(config.get("wake_word", "serenity"))) == "cortana"


def cortana_transcript(config, text):
    """Cortona is an in-vocabulary pronunciation proxy, never an additional wake
    phrase for another user's selected wake word. Require a phrase prefix."""
    if not cortana_selected(config):
        return text
    if "[unk]" in text.lower():
        return ""
    return re.sub(r"^(?:(hey +)|(?:o|oh) +)?(?:cortana|cortona|ocortona)(?= |$)", lambda m: (m.group(1) or "") + "cortana",
                  text.strip().lower())


def wake_audio_allowed(config, phrase, words, threshold):
    """Preserve the confidence gate; reject unknown-word Cortana results."""
    if not cortana_selected(config):
        wake = config.get("wake_word", "serenity")
        scores = [float(w.get("conf", 0)) for w in words
                  if wake.lower() in str(w.get("word", "")).lower()]
        return not scores or max(scores) >= threshold
    if "[unk]" in phrase.lower():
        return False
    match = re.match(r"^(?:(?:hey|o|oh) +)?(cortana|cortona|ocortona)(?= |$)", phrase.strip().lower())
    if not match:
        # No wake prefix: existing active wake/confirmation window handles it.
        return not re.search(r"\b(?:cortana|cortona|ocortona)\b", phrase.lower())
    scores = [float(w.get("conf", 0)) for w in words
              if str(w.get("word", "")).lower() == match.group(1)]
    return bool(scores) and min(scores) >= threshold


def command_grammar(config: dict) -> list[str]:
    wake = normalize(config.get("wake_word", "serenity")) or "serenity"
    phrases = [wake, f"hey {wake}", "confirm", "confirm shutdown", "cancel", "never mind"]
    special = ('stop all repeats', 'stop repeating everything')
    for phrase in (*special, *available_mode_phrases(config), *available_hold_stop_all(config), *available_sequence_cancel(config)):
        phrases.extend([phrase, f'{wake} {phrase}', f'hey {wake} {phrase}'])
    for cmd_id, _, _ in all_commands(config):
        if can_hold(config,cmd_id):
            for phrase in hold_stops(config,cmd_id):phrases.extend([phrase,f'{wake} {phrase}',f'hey {wake} {phrase}'])
        for phrase in aliases_for(config, cmd_id):
            phrases.extend([phrase, f"{wake} {phrase}", f"hey {wake} {phrase}"])
            if can_repeat(config, cmd_id):
                for prefix in ('start repeating ', 'stop repeating '):
                    control = prefix + phrase
                    phrases.extend([control, f'{wake} {control}', f'hey {wake} {control}'])
        if can_repeat(config, cmd_id):
            for mode in ('start', 'stop'):
                for phrase in repeat_control_phrases(config, cmd_id, mode):
                    phrases.extend([phrase, f'{wake} {phrase}', f'hey {wake} {phrase}'])
    if cortana_selected(config):
        phrases = [re.sub(r"\b(?:cortana)\b", "cortona", p) for p in phrases]
    # The installed Vosk vocabulary contains both mobi and moby, but not the compound.
    spoken = []
    for p in phrases:
        if re.search(r"\bmobiglas\b", p):
            spoken.extend(re.sub(r"\bmobiglas\b", proxy, p) for proxy in ("mobi glass", "moby glass"))
        else:
            spoken.append(p)
    spoken = [re.sub(r"\bmed(pen|gun)\b", r"med \1", phrase) for phrase in spoken]
    return list(dict.fromkeys(spoken)) + ["[unk]"]


class CommandRouter:
    def __init__(self, config: dict):
        self.config = config
        self.wake_until = 0.0
        self.pending_confirm: str | None = None
        self.confirm_until = 0.0
        self.pending_phrase = ""

    def reset(self):
        self.wake_until = 0.0
        self.pending_confirm = None
        self.confirm_until = 0.0
        self.pending_phrase = ""

    def handle(self, recognized: str, now: float | None = None) -> dict:
        now = time.monotonic() if now is None else now
        if cortana_selected(self.config):
            recognized = cortana_transcript(self.config, recognized)
            if not recognized or (re.search(r"\bcortana\b", recognized) and not re.match(r"^(?:hey +)?cortana(?= |$)", recognized)):
                return {"kind": "ignore"}
        text = normalize(recognized)
        if not text:
            return {"kind": "ignore"}
        wake = normalize(str(self.config.get("wake_word", "serenity"))) or "serenity"
        included_wake = bool(re.search(r"\b" + re.escape(wake) + r"\b", text))
        if included_wake:
            text = re.sub(r"\b" + re.escape(wake) + r"\b", "", text, count=1).strip()
            if text == "hey":
                text = ""
            elif text.startswith("hey "):
                text = normalize(text[4:])
            self.wake_until = now + float(self.config.get("wake_window_seconds", 7))
            if not text:
                return {"kind": "wake", "message": "Listening for your command."}
        elif now > self.wake_until and not self.pending_confirm:
            return {"kind": "ignore"}

        if text in available_sequence_cancel(self.config):
            self.reset()
            return {'kind':'sequence_cancel','message':'Cancel sequence.'}
        if text in available_hold_stop_all(self.config):
            self.reset()
            return {'kind':'hold_stop_all','message':'Release all held movement keys.'}
        for cid,_,_ in all_commands(self.config):
            if can_hold(self.config,cid) and text in hold_stops(self.config,cid):
                self.reset()
                return {'kind':'hold_stop','command':cid}
        # Emergency stop works even when a confirmation is pending.
        if text in ('stop all repeats', 'stop repeating everything'):
            self.reset()
            return {'kind': 'repeat_stop_all', 'message': 'Stop all repeating commands.'}

        if text in ("cancel", "never mind", "stop command", "abort"):
            self.reset()
            return {"kind": "cancel", "message": "Cancelled."}

        modes=available_mode_phrases(self.config)
        if text in modes:
            self.reset()
            return {'kind':'mode','mode':modes[text],'message':'Command mode: '+modes[text]}
        if self.pending_confirm:
            if not command_enabled(self.config,self.pending_confirm):
                self.reset()
                return {'kind':'blocked','message':'Confirmation cancelled: command category inactive.'}
            if now > self.confirm_until:
                self.pending_confirm = None
                self.wake_until = 0.0
                return {"kind": "expired", "message": "Confirmation expired. Try again."}
            if text in ("confirm", "confirm shutdown", "confirm departure", "yes confirm"):
                cmd_id = self.pending_confirm
                phrase = self.pending_phrase
                self.reset()
                label = next((name for cid, name, _ in all_commands(self.config) if cid == cmd_id), cmd_id)
                return {"kind": "action", "command": cmd_id, "phrase": phrase, "message": f"Confirmed: {label}."}
            # Don't accidentally execute a different command while awaiting confirmation.
            return {"kind": "confirm_pending", "message": "Say confirm, or cancel."}

        # Keep all phrases in the recognizer to avoid coercing an inactive
        # utterance into a different active command. Enforce mode in the router.
        for cid,label,_ in all_commands(self.config):
            if command_enabled(self.config,cid):continue
            blocked=set(aliases_for(self.config,cid))
            if can_repeat(self.config,cid):
                for m in ('start','stop'):blocked.update(repeat_control_phrases(self.config,cid,m))
                for a in aliases_for(self.config,cid):
                    blocked.update(('start repeating '+a,'stop repeating '+a))
            if text in blocked:
                self.reset()
                return {'kind':'blocked','message':f'Command disabled: {label}.'}
        # Route repeat controls before normal tap aliases. The same command
        # may use 'scanner on/off' as both legacy aliases and new controls.
        for cmd_id, label, _ in all_commands(self.config):
            if can_repeat(self.config, cmd_id):
                if text in repeat_control_phrases(self.config, cmd_id, 'stop'):
                    self.wake_until = 0
                    return {'kind': 'repeat_stop', 'command': cmd_id,
                            'message': f'Stop repeating: {label}.'}
                if text in repeat_control_phrases(self.config, cmd_id, 'start'):
                    self.wake_until = 0
                    return {'kind': 'repeat_start', 'command': cmd_id,
                            'message': f'Start repeating: {label}.'}
                for phrase in aliases_for(self.config, cmd_id):
                    if text == 'start repeating ' + phrase:
                        self.wake_until = 0
                        return {'kind': 'repeat_start', 'command': cmd_id,
                                'message': f'Start repeating: {label}.'}
                    if text == 'stop repeating ' + phrase:
                        self.wake_until = 0
                        return {'kind': 'repeat_stop', 'command': cmd_id,
                                'message': f'Stop repeating: {label}.'}
        for cmd_id, label, _ in all_commands(self.config):
            if text in aliases_for(self.config, cmd_id):
                self.wake_until = 0
                custom = custom_command(self.config, cmd_id)
                if can_hold(self.config,cmd_id):return {"kind":"hold_start","command":cmd_id}
                if cmd_id=="auto_walk":return {"kind":"blocked","message":"Configure Auto walk as Hold Until Stopped and assign W first."}
                if cmd_id in DANGEROUS or (custom and custom["requires_confirmation"]):
                    self.pending_confirm = cmd_id
                    self.pending_phrase = text
                    self.confirm_until = now + 9
                    self.wake_until = self.confirm_until
                    return {"kind": "confirm", "command": cmd_id,
                            "message": f"Confirm {label} within nine seconds, or say cancel."}
                return {"kind": "action", "command": cmd_id, "phrase": text,
                        "message": f"Command: {label}."}
        return {"kind": "unknown", "message": "Command not recognized. Try again."}
