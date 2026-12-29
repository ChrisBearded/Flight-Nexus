"""Read-only Star Citizen XML profile matching and optional SDL joystick detection.

Never writes to game files, transmits joystick input, or changes device mappings.
Joystick numbers in SDL are NOT guaranteed to equal Star Citizen js1/js2 slots.
"""
from __future__ import annotations
import os
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path

BUTTON = re.compile(r'(?<![a-z0-9])js(\d+)_button(\d+)(?![a-z0-9])', re.I)
HAT = re.compile(r'(?<![a-z0-9])js(\d+)_hat(\d+)_(up|down|left|right)(?![a-z0-9])', re.I)
# Pygame/SDL reports hats as (X,Y), with the centre at (0,0).
HAT_DIRECTIONS = {
    (0, 1): 'up', (0, -1): 'down', (-1, 0): 'left', (1, 0): 'right',
    (-1, 1): 'up-left', (1, 1): 'up-right',
    (-1, -1): 'down-left', (1, -1): 'down-right',
}


def hat_direction(value: tuple[int, int]) -> str | None:
    return HAT_DIRECTIONS.get(tuple(value))



def profile_bindings(path: str | Path) -> list[dict]:
    file = Path(path)
    if not file.is_file():
        raise ValueError('Choose an existing Star Citizen exported XML file.')
    if file.stat().st_size > 8 * 1024 * 1024:
        raise ValueError('XML file is unexpectedly large.')
    try:
        root = ET.parse(file).getroot()
    except ET.ParseError as exc:
        raise ValueError(f'Not a valid Star Citizen XML file: {exc}') from exc
    if root.tag.lower() != 'actionmaps':
        raise ValueError('Not an ActionMaps export from Star Citizen.')
    result = []
    for amap in root.findall('actionmap'):
        category = amap.attrib.get('name', '')
        for action in amap.findall('action'):
            name = action.attrib.get('name', '')
            for bind in action.findall('rebind'):
                value = bind.attrib.get('input', '')
                if value.strip():
                    result.append({'actionmap': category, 'action': name, 'input': value})
    return result


def matches_for_button(bindings: list[dict], joystick_slot: int, button_number: int) -> list[dict]:
    if joystick_slot < 1 or button_number < 1:
        return []
    out = []
    for row in bindings:
        for match in BUTTON.finditer(row['input']):
            if int(match.group(1)) == joystick_slot and int(match.group(2)) == button_number:
                out.append(row)
                break
    return out


def matches_for_hat(bindings: list[dict], joystick_slot: int,
                    hat_number: int, direction: str) -> list[dict]:
    """Find joystick POV hat mappings, e.g. js2_hat1_up.

    Diagonal SDL directions might correspond to 2 simultaneous cardinal
    directions. Show candidate bindings for both axes, never guess which
    function Star Citizen actually performs.
    """
    if joystick_slot < 1 or hat_number < 1:
        return []
    direction = direction.lower().replace('_', '-')
    wanted = direction.split('-')
    if not wanted or any(d not in ('up', 'down', 'left', 'right') for d in wanted):
        return []
    out = []
    for row in bindings:
        for match in HAT.finditer(row['input']):
            if (int(match.group(1)) == joystick_slot and
                int(match.group(2)) == hat_number and
                match.group(3).lower() in wanted):
                out.append(row)
                break
    return out


class JoystickScanner:
    """Capture physical button DOWN/UP events, never emulate/inject them.

    pygame SDL handles devices separately from Star Citizen. Names and order
    are displayed for confirmation, rather than inferring left/right sticks.
    """
    def __init__(self):
        self.pg = None
        self.devices = {}
        self.previous = {}
        self.down_since = {}
        self.hat_previous = {}
        self.hat_down_since = {}
        self.display_started = False

    def start(self):
        os.environ.setdefault('SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS', '1')
        os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')
        import pygame
        self.pg = pygame
        pygame.joystick.init()
        if not pygame.display.get_init():
            pygame.display.init()
            self.display_started = True
        if not pygame.display.get_surface():
            pygame.display.set_mode((1, 1), pygame.HIDDEN)
        self._refresh_devices()

    def _refresh_devices(self):
        pg = self.pg
        if pg is None:
            return
        found = {}
        for index in range(pg.joystick.get_count()):
            joy = pg.joystick.Joystick(index)
            instance = joy.get_instance_id()
            found[instance] = (joy, index)
        self.devices = found
        valid = {(instance, index) for instance, (joy, _) in found.items()
                 for index in range(joy.get_numbuttons())}
        self.previous = {k: v for k, v in self.previous.items() if k in valid}
        self.down_since = {k: v for k, v in self.down_since.items() if k in valid}
        valid_hats = {(instance, hat) for instance, (joy, _) in found.items()
                      for hat in range(joy.get_numhats())}
        self.hat_previous = {k: v for k, v in self.hat_previous.items() if k in valid_hats}
        self.hat_down_since = {k: v for k, v in self.hat_down_since.items() if k in valid_hats}

    def labels(self):
        return [f'Windows device #{idx+1}: {joy.get_name()} ({joy.get_numbuttons()} buttons, {joy.get_numhats()} POV hats)'
                for instance, (joy, idx) in self.devices.items()]

    def poll(self):
        """Returns five-tuples for read-only button and POV hat transitions.

        Button: ('down'/'up', device, name, button_number, seconds).
        POV: ('hat_down'/'hat_up', device, name, (hat_number, direction), seconds).
        No joystick inputs are ever transmitted or remapped.
        """
        if self.pg is None:
            return []
        self.pg.event.pump()
        self._refresh_devices()
        now = time.monotonic()
        events = []
        for instance, (joy, idx) in self.devices.items():
            for button in range(joy.get_numbuttons()):
                key = (instance, button)
                down = bool(joy.get_button(button))
                before = self.previous.get(key, down)
                if down and not before:
                    self.down_since[key] = now
                    events.append(('down', idx + 1, joy.get_name(), button + 1, 0.0))
                elif not down and before:
                    duration = now - self.down_since.pop(key, now)
                    events.append(('up', idx + 1, joy.get_name(), button + 1, max(0.0, duration)))
                elif down and key not in self.down_since:
                    self.down_since[key] = now
                self.previous[key] = down
            # The T.16000M's small thumb POV switch is reported as a HAT,
            # not an ordinary joystick button. Sample all hats, including
            # transition-to-centre and diagonal directions.
            for hat in range(joy.get_numhats()):
                key = (instance, hat)
                position = tuple(joy.get_hat(hat))
                before = self.hat_previous.get(key, (0, 0))
                if position != before:
                    prior = hat_direction(before)
                    current = hat_direction(position)
                    if prior:
                        duration = now - self.hat_down_since.pop(key, now)
                        events.append(('hat_up', idx + 1, joy.get_name(),
                                       (hat + 1, prior), max(0.0, duration)))
                    if current:
                        self.hat_down_since[key] = now
                        events.append(('hat_down', idx + 1, joy.get_name(),
                                       (hat + 1, current), 0.0))
                elif position != (0, 0) and key not in self.hat_down_since:
                    self.hat_down_since[key] = now
                self.hat_previous[key] = position
        return events

    def stop(self):
        if self.pg is None:
            return
        try:
            self.pg.joystick.quit()
            if self.display_started:
                self.pg.display.quit()
        finally:
            self.devices = {}
            self.previous = {}
            self.down_since = {}
            self.hat_previous = {}
            self.hat_down_since = {}
            self.pg = None
