"""SERENITY / Epic Arrival Desktop — no-console Windows UI.

A graphical frontend around the user's existing Star Citizen screen-OCR engines:
- engine_auto: adaptive multi-region engine (experimental across different ship HUDs)
- engine_ironclad: original working V9 Ironclad OCR/ETA

All capture is screen-only. No game injection, input simulation or game-file edits.
The window can be minimized while scanning continues. F9/F10 are non-blocking
GetAsyncKeyState polls in the existing engines; the UI never sends keypresses.
"""
from __future__ import annotations

import json
import math
import os
import queue
import random
import shutil
import sys
import threading
import time
import traceback
import uuid
from tkinter import simpledialog
from pathlib import Path
from types import SimpleNamespace
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from warhorn import WarhornPlayer, GlobalHotkey, normalize_settings, parse_hotkey, SFX_EXTENSIONS
from warhorn_profiles import effective_warhorn, normalize_ship_warhorns, serialize_ship_warhorns, ship_sound_settings
from warhorn_broadcast import IndependentBroadcast, available_devices, normalize_broadcast_settings
from discord_soundtrack import DiscordBroadcast, MixerMirror, normalize_discord_settings
from voip_ptt import CapsLockPTT

from storage_paths import prepare_user_data_dir
from interface_feedback import InterfaceSounds, hover_color

def travel_display_eta(distance, speed, calibrated, moving):
    # Long-range distance/current-speed is misleading during acceleration.
    # Keep the proven approach model; the full-trip countdown is display-only.
    if moving < 2:
        return None, 'CALCULATING'
    if calibrated is not None and math.isfinite(calibrated) and calibrated > 0:
        return calibrated, 'EST. ARRIVAL (MIN:SEC)'
    return None, 'ESTIMATE PENDING'


APP_DIR = prepare_user_data_dir()
APP_NAME = 'QUANTUM  /  EPIC ARRIVAL'

BG = '#071019'
SURFACE = '#0E1A27'
PANEL = '#101F2E'
PANEL_LIGHT = '#172B3C'
BORDER = '#294254'
TEXT = '#E7F2F7'
MUTED = '#829BAE'
CYAN = '#76DCEB'
GOLD = '#EFC17B'
GREEN = '#7BE2AD'
RED = '#EE8F8F'
FONT = 'Segoe UI'

# The three proven/experimental starter profiles keep the EXACT legacy filenames.
# Existing Polaris and Ironclad calibrations are never migrated or overwritten.
BUILTIN_PROFILES = [
    {'id': 'polaris', 'name': 'Polaris', 'engine': 'auto',
     'settings_file': 'song_settings.json', 'builtin': True},
    {'id': 'ironclad', 'name': 'Ironclad', 'engine': 'ironclad',
     'settings_file': 'song_settings_ironclad.json', 'builtin': True},
    {'id': 'wolf', 'name': 'Wolf', 'engine': 'auto',
     'settings_file': 'song_settings_wolf.json', 'builtin': True},
]
PROFILES_PATH = APP_DIR / 'ship_profiles.json'
ENGINE_LABELS = {'auto': 'Universal / Auto Detection',
                 'ironclad': 'Classic / Fixed HUD (V9)'}


def load_ship_profiles() -> list[dict]:
    """Treat the editable registry as untrusted; never accept arbitrary file paths."""
    profiles = [dict(x) for x in BUILTIN_PROFILES]
    data = read_json(PROFILES_PATH)
    overrides = data.get('builtin_scanners', {})
    if isinstance(overrides, dict):
        for profile in profiles:
            method = overrides.get(profile['id'])
            if isinstance(method, str) and method in ENGINE_LABELS:
                profile['engine'] = method
    values = data.get('custom', [])
    if not isinstance(values, list):
        return profiles
    names = {p['name'].casefold() for p in profiles}
    ids = {p['id'] for p in profiles}
    for item in values[:300]:
        if not isinstance(item, dict):
            continue
        name = item.get('name')
        ident = item.get('id')
        engine = item.get('engine')
        if (not isinstance(name, str) or not 1 <= len(name.strip()) <= 42 or
            not isinstance(ident, str) or not ident.startswith('ship_') or
            len(ident) != 17 or any(c not in '0123456789abcdef' for c in ident[5:]) or
            engine not in ENGINE_LABELS or ident in ids or name.strip().casefold() in names):
            continue
        profile = {'id': ident, 'name': name.strip(), 'engine': engine,
                   'settings_file': f'song_settings_{ident}.json', 'builtin': False}
        profiles.append(profile)
        names.add(profile['name'].casefold()); ids.add(ident)
    return profiles


def readable_distance(km: float | None) -> str:
    if km is None:
        return '--'
    if km >= 1_000_000:
        return f'{km / 1_000_000:.2f} Gm'
    if km >= 1_000:
        return f'{km / 1_000:.1f} Mm'
    return f'{km:,.0f} km'


def read_json(path: Path, fallback: dict | None = None) -> dict:
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else (fallback or {})
    except (OSError, ValueError, TypeError):
        return dict(fallback or {})


def atomic_write_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    tmp.replace(path)


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title('Quantum Epic Arrival')
        self.configure(bg=BG)
        self.geometry('1000x900')
        self.minsize(790, 710)
        self.protocol('WM_DELETE_WINDOW', self.close_app)
        try:
            icon = APP_DIR / 'quantum_epic_arrival.ico'
            if not icon.exists() and getattr(sys, 'frozen', False):
                icon = Path(sys._MEIPASS) / 'quantum_epic_arrival.ico'
            if icon.exists():
                self.iconbitmap(str(icon))
        except (OSError, tk.TclError, AttributeError):
            pass

        self._events: queue.Queue[dict] = queue.Queue()
        self._actions: queue.Queue[str] = queue.Queue()
        self._stop = threading.Event()
        self._worker: threading.Thread | None = None
        self._running = False
        self._closing = False
        self._frame = 0
        self._last_telemetry_at = 0.0
        self._current_distance: float | None = None
        self._current_eta: float | None = None
        self._current_speed: float | None = None
        self._locked = False
        self._music_enabled = True
        try:
            self._music_volume = max(0.0, min(1.0, float(read_json(APP_DIR / 'music_volume.json').get('volume', 0.85))))
        except (ValueError, TypeError):
            self._music_volume = 0.85
        self.music_volume_var = tk.DoubleVar(value=round(self._music_volume * 100))
        self.music_volume_label = tk.StringVar(value=f'MUSIC VOLUME  {self._music_volume:.0%}')
        self._overlay_enabled = read_json(APP_DIR / 'overlay_settings.json').get('enabled', True) is not False
        experimental = read_json(APP_DIR / 'experimental_settings.json')
        self._eta_mode = experimental.get('eta_mode', 'baseline')
        if self._eta_mode not in ('baseline', 'predictive'):
            self._eta_mode = 'baseline'
        self._flash_enabled = experimental.get('flash_enabled') is True
        self._experiment_summary_var = tk.StringVar(value=(
            f'ETA: {self._eta_mode.upper()}  |  FLASH: {"ON" if self._flash_enabled else "OFF"}'))
        # Independent warhorn subsystem; it never issues music or HUD commands.
        self._warhorn_config_path = APP_DIR / 'warhorn_settings.json'
        # Preserve the original shared sound as a fallback for unconfigured ships.
        self._warhorn_global_config = normalize_settings(read_json(self._warhorn_config_path))
        self._warhorn_profiles_path = APP_DIR / 'warhorn_ship_profiles.json'
        self._ship_warhorns = normalize_ship_warhorns(read_json(self._warhorn_profiles_path))
        self._warhorn_config = dict(self._warhorn_global_config)
        self._warhorn = WarhornPlayer(APP_DIR / 'warhorn_sfx')
        self._warhorn_hotkey = GlobalHotkey(lambda: self._events.put({'type': 'warhorn_hotkey'}))
        self._warhorn_hotkey.update(self._warhorn_config['hotkey'], self._warhorn_config['enabled'])
        self._warhorn_dialog_window = None
        self.warhorn_status_var = tk.StringVar(value=self._warhorn_status_text())
        # Optional Windows virtual-cable output. OFF by default, never configures game VOIP.
        self._broadcast_config_path = APP_DIR / 'warhorn_broadcast_settings.json'
        self._broadcast_config = normalize_broadcast_settings(read_json(self._broadcast_config_path))
        self._broadcast = IndependentBroadcast()
        self._discord = DiscordBroadcast(lambda message: self._events.put({'type': 'log', 'line': message}))
        self._broadcast.peer = self._discord
        self._discord.peer = self._broadcast
        self._discord_config_path = APP_DIR / 'warhorn_discord_settings.json'
        self._discord_config = normalize_discord_settings(read_json(self._discord_config_path))
        self._discord_config['auto_ptt'] = False
        self._discord_dialog_window = None
        self.discord_status_var = tk.StringVar(value=self._discord_status_text())
        self._auto_ptt = CapsLockPTT()
        # Auto-PTT is limited to the Warhorn route, not the soundtrack engine.
        self._ptt_start_job = None
        self._ptt_release_job = None
        self._ptt_pending = False
        self._broadcast_dialog_window = None
        self.broadcast_status_var = tk.StringVar(value=self._broadcast_status_text())
        self._state = 'STANDBY'
        self._profiles = load_ship_profiles()
        remembered = read_json(PROFILES_PATH).get('selected_profile', 'polaris')
        self._selected_profile_id = (remembered if any(p['id'] == remembered for p in self._profiles)
                                     else 'polaris')
        self._load_warhorn_for_profile(log=False)
        self._log_lines = 0
        self._logs_visible = False  # Session-only presentation; start uncluttered.
        self._stars = [(random.Random(72 + i).random(), random.Random(712 + i).random(),
                        1 + (i % 3), random.Random(91 + i).random()) for i in range(60)]

        style = ttk.Style(self)
        try:
            style.theme_use('clam')
        except tk.TclError:
            pass
        style.configure('Serenity.TCombobox', fieldbackground=PANEL_LIGHT, background=PANEL_LIGHT,
                        foreground=TEXT, selectforeground=TEXT, selectbackground=PANEL_LIGHT,
                        bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, arrowcolor=CYAN,
                        padding=6, relief='flat')
        style.map('Serenity.TCombobox', fieldbackground=[('readonly', PANEL_LIGHT)],
                  foreground=[('readonly', TEXT)], selectbackground=[('readonly', PANEL_LIGHT)])
        self.option_add('*TCombobox*Listbox.background', PANEL_LIGHT)
        self.option_add('*TCombobox*Listbox.foreground', TEXT)
        self.option_add('*TCombobox*Listbox.selectBackground', BORDER)

        self.profile_var = tk.StringVar(value=self._profile()['name'])
        self.engine_var = tk.StringVar(value='')
        self.song_var = tk.StringVar()
        self.monitor_var = tk.StringVar(value='1')
        self.music_var = tk.StringVar(value='MUSIC ON')
        self.overlay_var = tk.StringVar(value='POPUPS ON' if self._overlay_enabled else 'POPUPS OFF')
        self.delay_var = tk.StringVar(value='+0.0s')
        self.impact_var = tk.StringVar(value='14.7s')
        self.status_var = tk.StringVar(value='STANDBY — click START MONITORING')
        self._ui_audio = InterfaceSounds(APP_DIR / "interface_sfx")
        self._ui_sound_path = APP_DIR / 'interface_sound_settings.json'
        try:
            self._ui_sound_volume = max(0., min(1., float(read_json(self._ui_sound_path).get('volume', .35))))
        except (ValueError, TypeError):
            self._ui_sound_volume = .35
        self._build_ui()
        self._refresh_profiles()
        self._load_tracks()
        self._render_initial_log()
        if self._broadcast_config['enabled']:
            try:
                self._broadcast.start(self._broadcast_config)
                self.broadcast_status_var.set(self._broadcast_status_text())
                self._append_log('PROXIMITY WARHORN: virtual-cable routing active (user enabled).', 'good')
            except Exception as exc:
                self._append_log('PROXIMITY WARHORN: routing not available: ' + str(exc), 'warn')
                self._broadcast_config['enabled'] = False
                self.broadcast_status_var.set(self._broadcast_status_text())
        if not self._warhorn_hotkey.start() and sys.platform == 'win32':
            self._append_log('Warhorn global hotkey was not started. Use its PLAY/STOP button.', 'warn')
        self.after(80, self._process_events)
        self.after(100, self._animate)

    def lbl(self, parent, text, size=11, fg=TEXT, weight='normal', **kwargs):
        return tk.Label(parent, text=text, bg=parent.cget('bg'), fg=fg,
                        font=(FONT, size, weight), **kwargs)

    def btn(self, parent, text, command, bg=PANEL_LIGHT, fg=TEXT, activebg=None, height=2, sound=True, **kwargs):
        highlight = hover_color(bg, fg, activebg)
        def clicked():
            if sound:
                self._ui_audio.play(self._ui_sound_volume, "start" if command == self._start else "stop" if command == self._stop_scan else "click")
            try:
                return command()
            finally:
                if button.winfo_exists() and button.cget('state') == 'disabled':
                    button.configure(bg=bg)
        button = tk.Button(parent, text=text, command=clicked, bg=bg, fg=fg,
                           activebackground=highlight,
                           activeforeground=BG if bg == CYAN else TEXT,
                           relief='flat', bd=0, cursor='hand2', font=(FONT, 10, 'bold'),
                           height=height, highlightthickness=0, **kwargs)
        def enter(_):
            if button.cget('state') != 'disabled':
                button.configure(bg=highlight)
        def leave(_):
            button.configure(bg=bg)
        button.bind('<Enter>', enter, add='+')
        button.bind('<Leave>', leave, add='+')
        return button

    def _interface_sound_dialog(self):
        dlg = tk.Toplevel(self)
        dlg.title('Interface sounds')
        dlg.configure(bg=PANEL)
        dlg.transient(self)
        pad = tk.Frame(dlg, bg=PANEL, padx=18, pady=14)
        pad.pack(fill='both', expand=True)
        self.lbl(pad, 'LOCAL UI SOUND VOLUME', 11, CYAN, 'bold').pack(anchor='w')
        self.lbl(pad, '0 = muted. Click sounds never use the warhorn cable.', 9, MUTED).pack(anchor='w')
        level = tk.DoubleVar(value=round(self._ui_sound_volume*100))
        tk.Scale(pad, from_=0, to=100, orient='horizontal', variable=level, bg=PANEL,
                 fg=TEXT, troughcolor=PANEL_LIGHT, highlightthickness=0).pack(fill='x')
        self.btn(pad, 'PREVIEW CLICK', lambda: self._ui_audio.play(level.get()/100),
                 height=1, sound=False).pack(fill='x', pady=4)
        def save():
            self._ui_sound_volume = level.get()/100
            atomic_write_json(self._ui_sound_path, {'volume': self._ui_sound_volume})
            dlg.destroy()
        self.btn(pad, 'PREVIEW START', lambda: self._ui_audio.play(level.get()/100, 'start'), height=1, sound=False).pack(fill='x', pady=4)
        self.btn(pad, 'PREVIEW STOP', lambda: self._ui_audio.play(level.get()/100, 'stop'), height=1, sound=False).pack(fill='x', pady=4)
        self.btn(pad, 'SAVE / CLOSE', save, bg=CYAN, fg=BG, height=1).pack(fill='x')

    def section(self, parent, text):
        self.lbl(parent, text, 10, CYAN, 'bold').pack(anchor='w', pady=(11, 5))

    def _build_ui(self):
        shell = tk.Frame(self, bg=BG)
        shell.pack(fill='both', expand=True, padx=26, pady=18)
        header = tk.Frame(shell, bg=BG)
        header.pack(fill='x', pady=(0, 14))
        top_left = tk.Frame(header, bg=BG)
        top_left.pack(side='left')
        self.lbl(top_left, APP_NAME, 22, TEXT, 'bold').pack(anchor='w')
        self.lbl(top_left, 'QUANTUM MUSIC SYNCHRONIZATION  •  DESKTOP CONTROL STATION',
                 9, CYAN, 'bold').pack(anchor='w', pady=(3, 0))
        self._pill = tk.Label(header, text='●  STANDBY', bg=PANEL_LIGHT, fg=CYAN,
                              padx=16, pady=10, font=(FONT, 11, 'bold'))
        self._pill.pack(side='right')
        tk.Frame(shell, bg=BORDER, height=1).pack(fill='x', pady=(0, 14))

        row = tk.Frame(shell, bg=BG)
        row.pack(fill='both', expand=True)
        left = tk.Frame(row, bg=BG)
        left.pack(side='left', fill='both', expand=True, padx=(0, 18))
        right = tk.Frame(row, bg=PANEL, width=333)
        right.pack(side='right', fill='y')
        right.pack_propagate(False)
        # Ensure test-lab controls and all music buttons remain accessible even
        # on short laptop displays; the right panel scrolls independently.
        sidebar_scroll = tk.Scrollbar(right, orient='vertical', bg=PANEL_LIGHT)
        sidebar_scroll.pack(side='right', fill='y')
        sidebar_canvas = tk.Canvas(right, bg=PANEL, borderwidth=0,
                                   highlightthickness=0, yscrollcommand=sidebar_scroll.set)
        sidebar_canvas.pack(side='left', fill='both', expand=True)
        sidebar_scroll.configure(command=sidebar_canvas.yview)
        sidebar_content = tk.Frame(sidebar_canvas, bg=PANEL)
        sidebar_window = sidebar_canvas.create_window((0,0), window=sidebar_content, anchor='nw')
        sidebar_content.bind('<Configure>', lambda _e: sidebar_canvas.configure(
            scrollregion=sidebar_canvas.bbox('all')))
        sidebar_canvas.bind('<Configure>', lambda e: sidebar_canvas.itemconfigure(
            sidebar_window, width=e.width))
        sidebar_canvas.bind('<MouseWheel>', lambda e: sidebar_canvas.yview_scroll(
            -int(e.delta/120) if e.delta else 0, 'units'))
        self._sidebar(sidebar_content)

        viewer_frame = tk.Frame(left, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
        viewer_frame.pack(fill='x')
        self._canvas = tk.Canvas(viewer_frame, bg=SURFACE, height=336,
                                 bd=0, highlightthickness=0)
        self._canvas.pack(fill='x', expand=False)

        stats = tk.Frame(left, bg=BG)
        stats.pack(fill='x', pady=(13, 0))
        self._stat_widgets = {}
        for label in ('DESTINATION DISTANCE', 'QUANTUM SPEED', 'HUD TRACKING'):
            tile = tk.Frame(stats, bg=PANEL, highlightthickness=1,
                            highlightbackground=BORDER)
            tile.pack(side='left', fill='both', expand=True, padx=(0, 8) if label != 'HUD TRACKING' else 0)
            tk.Label(tile, text=label, bg=PANEL, fg=MUTED, font=(FONT, 9, 'bold')).pack(anchor='w', padx=12, pady=(12, 3))
            val = tk.Label(tile, text='--', bg=PANEL, fg=TEXT, font=(FONT, 15, 'bold'), anchor='w')
            val.pack(anchor='w', padx=12, pady=(0, 13))
            self._stat_widgets[label] = val

        # Display-only planner: no writes to engine state or command queue.
        self._travel_panel = None
        try:
            from travel_planner import TravelPanel
            self._travel_panel = TravelPanel(left, APP_DIR, self._selected_profile_id)
            self._travel_panel.pack(fill='x', pady=(10, 0))
        except Exception:
            self.lbl(left, 'Travel estimate unavailable; music monitoring is unaffected.', 9, GOLD).pack(anchor='w')

        logs_title = tk.Frame(left, bg=BG)
        logs_title.pack(fill='x', pady=(15, 6))
        self.lbl(logs_title, 'LIVE EVENT LOG', 10, CYAN, 'bold').pack(side='left')
        self.btn(logs_title, 'COPY LOG', self._copy_log, height=1, bg=PANEL, fg=MUTED).pack(side='right')
        self._log_toggle_button = self.btn(
            logs_title, 'HIDE LOGS' if self._logs_visible else 'SHOW LOGS',
            self._toggle_logs, height=1, bg=PANEL_LIGHT, fg=CYAN)
        self._log_toggle_button.pack(side='right', padx=(0, 8))
        self._log = tk.Text(left, bg=SURFACE, fg=MUTED, insertbackground=CYAN,
                            font=('Consolas', 10), relief='flat', bd=0, padx=12,
                            pady=9, height=8, wrap='word', state='disabled')
        if self._logs_visible:
            self._log.pack(fill='both', expand=True)
        else:
            self._canvas.config(height=440)
        self._log.tag_configure('focus', foreground=CYAN)
        self._log.tag_configure('good', foreground=GREEN)
        self._log.tag_configure('warn', foreground=GOLD)
        self._log.tag_configure('error', foreground=RED)

        bottom = tk.Frame(shell, bg=BG)
        bottom.pack(fill='x', pady=(10, 0))
        tk.Label(bottom, textvariable=self.status_var, bg=BG, fg=MUTED,
                 font=(FONT, 9), anchor='w').pack(side='left')
        tk.Label(bottom, text='v1.4.17', bg=BG, fg=MUTED, font=(FONT, 9), anchor='e').pack(side='right', padx=(0, 12))
        self.lbl(bottom, 'SCREEN CAPTURE ONLY  •  NO GAME FILE MODIFICATIONS', 9, MUTED).pack(side='right')

    def _sidebar(self, box):
        pad = tk.Frame(box, bg=PANEL)
        pad.pack(fill='both', expand=True, padx=17, pady=8)
        self.section(pad, 'FLIGHT PROFILE')
        self._profile_combo = ttk.Combobox(pad, textvariable=self.profile_var,
                                           values=[p['name'] for p in self._profiles], state='readonly',
                                           style='Serenity.TCombobox', font=(FONT, 10))
        self._profile_combo.pack(fill='x')
        self._profile_combo.bind('<<ComboboxSelected>>', self._change_profile)
        self.lbl(pad, 'Your soundtrack and timing are saved per ship.', 9, MUTED).pack(anchor='w', pady=(4, 0))
        profile_buttons = tk.Frame(pad, bg=PANEL)
        profile_buttons.pack(fill='x', pady=(6, 0))
        self._new_profile_btn = self.btn(profile_buttons, '+ NEW SHIP', self._add_profile,
                                         height=1, bg=PANEL_LIGHT, fg=CYAN)
        self._new_profile_btn.pack(side='left', fill='x', expand=True, padx=(0, 4))
        self._edit_profile_btn = self.btn(profile_buttons, 'EDIT', self._edit_profile,
                                          height=1, bg=PANEL_LIGHT)
        self._edit_profile_btn.pack(side='left', padx=(0, 4))
        self._remove_profile_btn = self.btn(profile_buttons, 'DELETE', self._delete_profile,
                                            height=1, bg=PANEL_LIGHT, fg=GOLD)
        self._remove_profile_btn.pack(side='left')
        self._experiment_button = self.btn(pad, 'TEST LAB: ETA + FLASH',
                                           self._experiment_dialog, height=1,
                                           bg=PANEL_LIGHT, fg=GOLD)
        self._experiment_button.pack(fill='x', pady=(5, 2))
        tk.Label(pad, textvariable=self._experiment_summary_var, bg=PANEL, fg=MUTED,
                 font=(FONT, 8)).pack(anchor='w')
        self._warhorn_button = self.btn(pad, 'WARHORN  /  SOUND EFFECTS',
                                        self._warhorn_dialog, height=1,
                                        bg=PANEL_LIGHT, fg=GOLD)
        self._warhorn_button.pack(fill='x', pady=(8, 2))
        self.btn(pad, 'PROXIMITY WARHORN  /  VOIP',
                 self._broadcast_dialog, height=1,
                 bg=PANEL_LIGHT, fg=GOLD).pack(fill='x', pady=(6, 2))
        tk.Label(pad, textvariable=self.broadcast_status_var, bg=PANEL, fg=MUTED,
                 font=(FONT, 8), anchor='w').pack(fill='x')
        self.btn(pad, 'DISCORD AUDIO / BROADCAST',
                 self._discord_dialog, height=1,
                 bg=PANEL_LIGHT, fg=GOLD).pack(fill='x', pady=(6, 2))
        tk.Label(pad, textvariable=self.discord_status_var, bg=PANEL, fg=MUTED,
                 font=(FONT, 8), anchor='w').pack(fill='x')
        tk.Label(pad, textvariable=self.warhorn_status_var, bg=PANEL, fg=MUTED,
                 font=(FONT, 8), anchor='w', wraplength=290).pack(fill='x')
        self.lbl(pad, 'SCANNER METHOD', 9, MUTED).pack(anchor='w', pady=(7, 0))
        tk.Label(pad, textvariable=self.engine_var, bg=PANEL, fg=CYAN,
                 font=(FONT, 9), anchor='w').pack(fill='x')

        line = tk.Frame(pad, bg=PANEL)
        line.pack(fill='x', pady=(11, 0))
        self.lbl(line, 'DISPLAY', 9, MUTED).pack(side='left')
        ttk.Combobox(line, textvariable=self.monitor_var, values=['1','2','3'], width=5,
                     state='readonly', style='Serenity.TCombobox').pack(side='right')
        self.section(pad, 'SOUNDTRACK')
        self._song_combo = ttk.Combobox(pad, textvariable=self.song_var, state='readonly',
                                        style='Serenity.TCombobox', font=(FONT, 10))
        self._song_combo.pack(fill='x')
        self._song_combo.bind('<<ComboboxSelected>>', self._change_song)
        songs_row = tk.Frame(pad, bg=PANEL)
        songs_row.pack(fill='x', pady=(8, 0))
        self.btn(songs_row, '+ ADD MP3', self._add_music, height=2, bg=PANEL_LIGHT).pack(side='left', fill='x', expand=True, padx=(0, 4))
        self.btn(songs_row, 'NEXT  F10', self._next_song, height=2, bg=PANEL_LIGHT).pack(side='left', fill='x', expand=True, padx=(0, 4))
        self.btn(songs_row, 'FOLDER', self._open_folder, height=2, bg=PANEL_LIGHT, fg=CYAN).pack(side='left', fill='x', expand=True)
        tk.Label(pad, textvariable=self.music_volume_label, bg=PANEL, fg=CYAN,
                 font=(FONT, 10, 'bold'), anchor='w').pack(fill='x', pady=(12, 0))
        self._music_volume_slider = tk.Scale(
            pad, from_=0, to=100, resolution=1, orient='horizontal',
            variable=self.music_volume_var, command=self._set_music_volume,
            showvalue=False, bg=PANEL, fg=TEXT, troughcolor=PANEL_LIGHT,
            activebackground=CYAN, highlightthickness=0, bd=0)
        self._music_volume_slider.pack(fill='x', pady=(0, 4))
        self.section(pad, 'ARRIVAL TIMING')
        timing_row = tk.Frame(pad, bg=PANEL)
        timing_row.pack(fill='x')
        self.lbl(timing_row, 'Extra offset', 11, MUTED).pack(side='left')
        tk.Label(timing_row, textvariable=self.delay_var, bg=PANEL, fg=GOLD,
                 font=(FONT, 19, 'bold')).pack(side='right')
        self.lbl(pad, 'Musical impact point:', 9, MUTED).pack(anchor='w')
        tk.Label(pad, textvariable=self.impact_var, bg=PANEL, fg=TEXT,
                 font=(FONT, 11, 'bold'), anchor='w').pack(fill='x', pady=(0, 5))
        tune = tk.Frame(pad, bg=PANEL)
        tune.pack(fill='x')
        self.btn(tune, '−1s  EARLIER', lambda: self._tune(-1), bg=PANEL_LIGHT,
                 height=2).pack(side='left', expand=True, fill='x', padx=(0, 4))
        self.btn(tune, '+1s  LATER', lambda: self._tune(1), bg=PANEL_LIGHT,
                 height=2).pack(side='left', expand=True, fill='x')
        self.lbl(pad, 'Ctrl+F9 / Shift+F9   •   applies next jump', 9, MUTED).pack(anchor='w', pady=(5, 0))
        self.btn(pad, 'SET MUSICAL HIT TIME', self._set_impact_time, height=1,
                 bg=PANEL_LIGHT, fg=CYAN).pack(fill='x', pady=(5, 0))

        self.section(pad, 'SYSTEM CONTROLS')
        self._start_btn = self.btn(pad, '▶   START MONITORING', self._start,
                                   bg=CYAN, fg=BG, activebg=GREEN, height=2)
        self._start_btn.pack(fill='x', pady=(0, 6))
        self._stop_btn = self.btn(pad, '■   STOP MONITORING', self._stop_scan,
                                  bg=PANEL_LIGHT, height=2, state='disabled')
        self._stop_btn.pack(fill='x')
        self._reset_btn = self.btn(pad, 'RESET HUD TRACKING', self._reset_tracking,
                                    height=1, bg=PANEL_LIGHT, fg=GOLD, state='disabled')
        self._reset_btn.pack(fill='x', pady=(6, 0))
        ctrls = tk.Frame(pad, bg=PANEL)
        ctrls.pack(fill='x', pady=(8, 0))
        self._music_btn = self.btn(ctrls, '', self._toggle_music, bg=PANEL_LIGHT, height=2)
        self._music_btn.configure(textvariable=self.music_var)
        self._music_btn.pack(fill='x', expand=True, side='left', padx=(0, 4))
        self._overlay_btn = self.btn(ctrls, '', self._toggle_popup, bg=PANEL_LIGHT, height=2)
        self._overlay_btn.configure(textvariable=self.overlay_var)
        self._overlay_btn.pack(fill='x', expand=True, side='left')
        self.btn(pad, 'INTERFACE SOUNDS', self._interface_sound_dialog, height=1, fg=CYAN).pack(fill='x', pady=(6, 0))
        self.lbl(pad, 'Minimize this window while flying; scanner stays active.',
                 9, MUTED).pack(anchor='w', pady=(7, 0))

    def _experiment_dialog(self):
        if self._running:
            messagebox.showinfo('Stop monitoring',
                'Stop the scanner before switching experiment modes. Your music settings are safe.')
            return
        dlg = tk.Toplevel(self)
        dlg.title('Quantum Epic Arrival - experimental sensors')
        dlg.configure(bg=PANEL)
        dlg.geometry('540x385')
        dlg.minsize(500, 360)
        dlg.transient(self)
        dlg.grab_set()
        pad = tk.Frame(dlg, bg=PANEL, padx=22, pady=18)
        pad.pack(fill='both', expand=True)
        self.lbl(pad, 'TEST LAB / OPTIONAL SENSORS', 16, CYAN, 'bold').pack(anchor='w', pady=(0, 9))
        self.lbl(pad, 'ARRIVAL ETA METHOD', 10, TEXT, 'bold').pack(anchor='w', pady=(4, 4))
        eta_labels = {'baseline': 'Baseline v1.3.7 (recommended)',
                      'predictive': 'Predictive model (experimental music timing)'}
        eta_var = tk.StringVar(value=eta_labels[self._eta_mode])
        ttk.Combobox(pad, textvariable=eta_var, values=list(eta_labels.values()),
                     state='readonly', style='Serenity.TCombobox').pack(fill='x')
        self.lbl(pad, 'Both predictions are logged. Experimental mode may change when music starts.',
                 9, MUTED, wraplength=465).pack(anchor='w', pady=(4, 13))
        self.lbl(pad, 'EXIT FLASH OBSERVER', 10, TEXT, 'bold').pack(anchor='w', pady=(0, 4))
        flash_var = tk.BooleanVar(value=self._flash_enabled)
        tk.Checkbutton(pad, text='Enable passive flash diagnostics', variable=flash_var,
                       bg=PANEL, fg=TEXT, activebackground=PANEL, activeforeground=TEXT,
                       selectcolor=PANEL_LIGHT, font=(FONT, 10)).pack(anchor='w')
        self.lbl(pad, 'Never starts/stops music or resets tracking. Logs a possible exit flash only.',
                 9, MUTED, wraplength=465).pack(anchor='w', pady=(0, 14))
        def save():
            self._eta_mode = next(key for key, value in eta_labels.items() if value == eta_var.get())
            self._flash_enabled = bool(flash_var.get())
            self._experiment_summary_var.set(
                f'ETA: {self._eta_mode.upper()}  |  FLASH: {"ON" if self._flash_enabled else "OFF"}')
            try:
                atomic_write_json(APP_DIR / 'experimental_settings.json', {
                    'eta_mode': self._eta_mode, 'flash_enabled': self._flash_enabled})
            except OSError as exc:
                messagebox.showerror('Settings error', str(exc), parent=dlg)
                return
            self._append_log(f'Test Lab: ETA {self._eta_mode}; flash diagnostic '
                             f'{"ON" if self._flash_enabled else "OFF"}. Music timing files unchanged.', 'focus')
            dlg.destroy()
        self.btn(pad, 'SAVE EXPERIMENT SETTINGS', save,
                 bg=CYAN, fg=BG, height=2).pack(fill='x', pady=(7, 0))

    def _broadcast_status_text(self) -> str:
        return ('VOIP ROUTING ON  •  selected virtual device' if self._broadcast.active
                else 'VOIP ROUTING OFF  •  local horn only')

    def _save_broadcast(self, values: dict) -> None:
        self._cancel_ptt_jobs()
        self._auto_ptt.release()
        cfg = normalize_broadcast_settings(values)
        original = dict(self._broadcast_config)
        try:
            self._broadcast.start(cfg)
        except Exception:
            try:
                self._broadcast.start(original)
            except Exception:
                pass
            raise
        atomic_write_json(self._broadcast_config_path, cfg)
        self._broadcast_config = cfg
        self.broadcast_status_var.set(self._broadcast_status_text())
        self._append_log('PROXIMITY WARHORN: ' + ('virtual audio routing enabled' if cfg['enabled'] else 'routing disabled') +
                         '; no Star Citizen or system audio settings modified.',
                         'good' if cfg['enabled'] else 'focus')

    def _broadcast_dialog(self) -> None:
        previous = self._broadcast_dialog_window
        if previous and previous.winfo_exists():
            previous.lift()
            return
        dlg = tk.Toplevel(self)
        self._broadcast_dialog_window = dlg
        dlg.title('Quantum Epic Arrival - Proximity Warhorn')
        dlg.configure(bg=PANEL)
        dlg.geometry('630x805')
        dlg.minsize(590, 755)
        dlg.transient(self)
        dlg.grab_set()
        pad = tk.Frame(dlg, bg=PANEL, padx=20, pady=12)
        pad.pack(fill='both', expand=True)
        self.lbl(pad, 'PROXIMITY WARHORN / VOIP', 16, CYAN, 'bold').pack(anchor='w', pady=(0, 6))
        self.lbl(pad, 'OPTIONAL BETA  •  OFF unless you explicitly enable it.', 9, GOLD,
                 wraplength=550).pack(anchor='w', pady=(0, 7))
        self.lbl(pad, 'Requires VB-CABLE (or another virtual audio device). Serenity sends audio to the virtual PLAYBACK device. In Star Citizen/Windows, use the matching virtual RECORDING device as the VOIP microphone.',
                 9, TEXT, wraplength=545, justify='left').pack(anchor='w', pady=(0, 7))
        self.lbl(pad, 'Example: Serenity output = CABLE Input; Windows/Star Citizen mic = CABLE Output. Enable VOIP and hold your in-game push-to-talk key while sounding the horn.',
                 9, MUTED, wraplength=545, justify='left').pack(anchor='w', pady=(0, 6))
        enabled = tk.BooleanVar(value=self._broadcast_config['enabled'])
        mic_on = tk.BooleanVar(value=self._broadcast_config['microphone_passthrough'])
        auto_ptt = tk.BooleanVar(value=self._broadcast_config['auto_ptt'])
        tk.Checkbutton(pad, text='Enable Proximity Broadcast', variable=enabled,
                       bg=PANEL, fg=CYAN, selectcolor=PANEL_LIGHT,
                       activebackground=PANEL, activeforeground=TEXT).pack(anchor='w')
        tk.Checkbutton(pad, text='Automatically hold Caps Lock while horn plays (experimental)',
                       variable=auto_ptt, bg=PANEL, fg=TEXT, selectcolor=PANEL_LIGHT,
                       activebackground=PANEL, activeforeground=TEXT).pack(anchor='w')
        self.lbl(pad, 'VIRTUAL CABLE PLAYBACK DEVICE (audio is sent here)', 10, CYAN, 'bold').pack(anchor='w', pady=(5, 4))
        output = tk.StringVar(value=self._broadcast_config['output_device'])
        out_box = ttk.Combobox(pad, textvariable=output, state='readonly',
                                style='Serenity.TCombobox')
        out_box.pack(fill='x')
        tk.Checkbutton(pad, text='Mix my Fifine microphone into the same VOIP feed',
                       variable=mic_on, bg=PANEL, fg=TEXT, selectcolor=PANEL_LIGHT,
                       activebackground=PANEL, activeforeground=TEXT).pack(anchor='w', pady=(8, 0))
        self.lbl(pad, 'PHYSICAL MICROPHONE (optional)', 10, CYAN, 'bold').pack(anchor='w', pady=(4, 4))
        microphone = tk.StringVar(value=self._broadcast_config['microphone_device'])
        mic_box = ttk.Combobox(pad, textvariable=microphone, state='readonly',
                                style='Serenity.TCombobox')
        mic_box.pack(fill='x')
        diagnostic = tk.StringVar(value='')
        def refresh():
            try:
                outputs = available_devices('output')
                inputs = available_devices('input')
                out_box['values'] = [''] + outputs
                mic_box['values'] = [''] + inputs
                diagnostic.set(f'{len(outputs)} playback and {len(inputs)} recording devices detected')
            except Exception as exc:
                diagnostic.set('Audio device enumeration unavailable: ' + str(exc))
        self.btn(pad, 'REFRESH AUDIO DEVICES', refresh,
                 height=1, bg=PANEL_LIGHT).pack(fill='x', pady=(7, 2))
        tk.Label(pad, textvariable=diagnostic, bg=PANEL, fg=MUTED,
                 wraplength=545, justify='left', anchor='w').pack(fill='x')
        self.lbl(pad, 'HORN BROADCAST VOLUME', 10, CYAN, 'bold').pack(anchor='w', pady=(7, 0))
        horn_volume = tk.IntVar(value=int(self._broadcast_config['horn_volume']*100))
        tk.Scale(pad, from_=0, to=100, orient='horizontal', variable=horn_volume,
                 bg=PANEL, fg=TEXT, troughcolor=PANEL_LIGHT,
                 highlightthickness=0, activebackground=CYAN).pack(fill='x')
        self.lbl(pad, 'MICROPHONE MIX VOLUME', 10, CYAN, 'bold').pack(anchor='w', pady=(4, 0))
        microphone_volume = tk.IntVar(value=int(self._broadcast_config['microphone_volume']*100))
        tk.Scale(pad, from_=0, to=100, orient='horizontal', variable=microphone_volume,
                 bg=PANEL, fg=TEXT, troughcolor=PANEL_LIGHT,
                 highlightthickness=0, activebackground=CYAN).pack(fill='x')
        self.lbl(pad, 'Auto PTT opens Caps Lock 300 ms before the horn and releases it 200 ms after playback; Star Citizen may ignore simulated keys. Caps Lock must be bound to Proximity Only PTT. Never route game audio as your mic.',
                 9, GOLD, wraplength=545, justify='left').pack(anchor='w', pady=(3, 6))
        def save(close: bool):
            cfg = {'enabled': enabled.get(), 'output_device': output.get(),
                   'microphone_device': microphone.get(),
                   'microphone_passthrough': mic_on.get(),
                   'auto_ptt': auto_ptt.get(),
                   'horn_volume': horn_volume.get()/100,
                   'microphone_volume': microphone_volume.get()/100}
            try:
                self._save_broadcast(cfg)
            except (ValueError, RuntimeError, OSError) as exc:
                messagebox.showerror('Proximity routing unavailable', str(exc), parent=dlg)
                return
            if close:
                dlg.destroy()
        btnrow = tk.Frame(pad, bg=PANEL)
        btnrow.pack(fill='x', pady=(3, 0))
        self.btn(btnrow, 'SAVE / APPLY ROUTING', lambda: save(False), bg=CYAN,
                 fg=BG, height=1).pack(side='left', fill='x', expand=True, padx=(0, 5))
        def turn_off():
            enabled.set(False)
            save(False)
        self.btn(btnrow, 'TURN OFF', turn_off, bg=PANEL_LIGHT,
                 height=1).pack(side='left', fill='x', expand=True)
        self.btn(pad, 'DONE', lambda: save(True), height=1).pack(fill='x', pady=(6, 0))
        refresh()

    def _discord_status_text(self):
        return 'DISCORD ROUTING ON' if self._discord.active else 'DISCORD ROUTING OFF'

    def _save_discord(self, values):
        cfg = normalize_discord_settings(values)
        cfg['auto_ptt'] = False
        original = dict(self._discord_config)
        original['enabled'] = self._discord.active
        try:
            self._discord.start(cfg)
            atomic_write_json(self._discord_config_path, cfg)
        except Exception:
            try:
                self._discord.start(original)
            except Exception:
                pass
            raise
        self._discord_config = cfg
        self.discord_status_var.set(self._discord_status_text())
        self._append_log('DISCORD WARHORN: ' + ('routing enabled' if cfg['enabled'] else 'routing disabled'), 'good' if cfg['enabled'] else 'focus')

    def _discord_dialog(self) -> None:
        previous = self._discord_dialog_window
        if previous and previous.winfo_exists():
            previous.lift()
            return
        dlg = tk.Toplevel(self)
        self._discord_dialog_window = dlg
        dlg.title('Quantum Epic Arrival - Discord Audio')
        dlg.configure(bg=PANEL)
        dlg.geometry('630x850')
        dlg.minsize(500, 450)
        dlg.transient(self)
        dlg.grab_set()
        canvas = tk.Canvas(dlg, bg=PANEL, highlightthickness=0)
        scroll = ttk.Scrollbar(dlg, orient='vertical', command=canvas.yview, style='Nexus.Vertical.TScrollbar')
        scroll.pack(side='right', fill='y')
        canvas.pack(side='left', fill='both', expand=True)
        canvas.configure(yscrollcommand=scroll.set)
        pad = tk.Frame(canvas, bg=PANEL, padx=20, pady=12)
        win = canvas.create_window((0,0),window=pad,anchor='nw')
        pad.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',lambda e:canvas.itemconfigure(win,width=e.width))
        def wheel(event):
            canvas.yview_scroll(-int(event.delta/120) or (-1 if event.delta>0 else 1),'units')
            return 'break'
        canvas.bind('<MouseWheel>',wheel)
        self.lbl(pad, 'DISCORD AUDIO / BROADCAST', 16, CYAN, 'bold').pack(anchor='w', pady=(0, 6))
        self.lbl(pad, 'OPTIONAL BETA  •  OFF unless you explicitly enable it.', 9, GOLD,
                 wraplength=550).pack(anchor='w', pady=(0, 7))
        self.lbl(pad, 'Select a virtual playback cable and use its matching recording endpoint as Discord input. Use separate cables for simultaneous game and Discord routing.',
                 9, TEXT, wraplength=545, justify='left').pack(anchor='w', pady=(0, 7))
        self.lbl(pad, 'Discord Voice & Video: select the matching recording endpoint. Use voice activity or hold Discord PTT. Disable noise suppression if it removes the music or horn.',
                 9, MUTED, wraplength=545, justify='left').pack(anchor='w', pady=(0, 6))
        enabled = tk.BooleanVar(value=self._discord_config['enabled'])
        mic_on = tk.BooleanVar(value=self._discord_config['microphone_passthrough'])
        tk.Checkbutton(pad, text='Enable Discord Broadcast', variable=enabled,
                       bg=PANEL, fg=CYAN, selectcolor=PANEL_LIGHT,
                       activebackground=PANEL, activeforeground=TEXT).pack(anchor='w')
        self.lbl(pad, 'VIRTUAL CABLE PLAYBACK DEVICE (audio is sent here)', 10, CYAN, 'bold').pack(anchor='w', pady=(5, 4))
        output = tk.StringVar(value=self._discord_config['output_device'])
        out_box = ttk.Combobox(pad, textvariable=output, state='readonly',
                                style='Serenity.TCombobox')
        out_box.pack(fill='x')
        tk.Checkbutton(pad, text='Mix my physical microphone into Discord',
                       variable=mic_on, bg=PANEL, fg=TEXT, selectcolor=PANEL_LIGHT,
                       activebackground=PANEL, activeforeground=TEXT).pack(anchor='w', pady=(8, 0))
        self.lbl(pad, 'PHYSICAL MICROPHONE (optional)', 10, CYAN, 'bold').pack(anchor='w', pady=(4, 4))
        microphone = tk.StringVar(value=self._discord_config['microphone_device'])
        mic_box = ttk.Combobox(pad, textvariable=microphone, state='readonly',
                                style='Serenity.TCombobox')
        mic_box.pack(fill='x')
        diagnostic = tk.StringVar(value='')
        def refresh():
            try:
                outputs = available_devices('output')
                inputs = available_devices('input')
                out_box['values'] = [''] + outputs
                mic_box['values'] = [''] + inputs
                diagnostic.set(f'{len(outputs)} playback and {len(inputs)} recording devices detected')
            except Exception as exc:
                diagnostic.set('Audio device enumeration unavailable: ' + str(exc))
        self.btn(pad, 'REFRESH AUDIO DEVICES', refresh,
                 height=1, bg=PANEL_LIGHT).pack(fill='x', pady=(7, 2))
        tk.Label(pad, textvariable=diagnostic, bg=PANEL, fg=MUTED,
                 wraplength=545, justify='left', anchor='w').pack(fill='x')
        horn_on = tk.BooleanVar(value=self._discord_config['warhorn_enabled'])
        music_on = tk.BooleanVar(value=self._discord_config['soundtrack_enabled'])
        for title, var in (('Broadcast warhorn', horn_on), ('Broadcast Epic Arrival soundtrack', music_on)):
            tk.Checkbutton(pad, text=title, variable=var, bg=PANEL, fg=TEXT, selectcolor=PANEL_LIGHT,
                           activebackground=PANEL, activeforeground=TEXT).pack(anchor='w')
        self.lbl(pad, 'HORN BROADCAST VOLUME', 10, CYAN, 'bold').pack(anchor='w', pady=(7, 0))
        horn_volume = tk.IntVar(value=int(self._discord_config['horn_volume']*100))
        tk.Scale(pad, from_=0, to=100, orient='horizontal', variable=horn_volume,
                 bg=PANEL, fg=TEXT, troughcolor=PANEL_LIGHT,
                 highlightthickness=0, activebackground=CYAN).pack(fill='x')
        self.lbl(pad, 'MICROPHONE MIX VOLUME', 10, CYAN, 'bold').pack(anchor='w', pady=(4, 0))
        microphone_volume = tk.IntVar(value=int(self._discord_config['microphone_volume']*100))
        tk.Scale(pad, from_=0, to=100, orient='horizontal', variable=microphone_volume,
                 bg=PANEL, fg=TEXT, troughcolor=PANEL_LIGHT,
                 highlightthickness=0, activebackground=CYAN).pack(fill='x')
        self.lbl(pad, 'SOUNDTRACK BROADCAST VOLUME', 10, CYAN, 'bold').pack(anchor='w', pady=(4, 0))
        soundtrack_volume = tk.IntVar(value=int(self._discord_config['soundtrack_volume']*100))
        tk.Scale(pad, from_=0, to=100, orient='horizontal', variable=soundtrack_volume,
                 bg=PANEL, fg=TEXT, troughcolor=PANEL_LIGHT,
                 highlightthickness=0, activebackground=CYAN).pack(fill='x')
        self.lbl(pad, 'Apply before the next quantum music cue. Changing routing stops the current Discord audio; local soundtrack continues.',
                 9, MUTED, wraplength=545, justify='left').pack(anchor='w', pady=(3, 6))
        self.lbl(pad, 'Apply routing each session. No automatic Discord keypresses. Select a physical microphone, not game audio or the output cable.',
                 9, GOLD, wraplength=545, justify='left').pack(anchor='w', pady=(3, 6))
        def save(close: bool):
            cfg = {'enabled': enabled.get(), 'output_device': output.get(),
                   'microphone_device': microphone.get(),
                   'microphone_passthrough': mic_on.get(),
                   'auto_ptt': False,
                   'horn_volume': horn_volume.get()/100,
                   'microphone_volume': microphone_volume.get()/100,
                   'warhorn_enabled': horn_on.get(), 'soundtrack_enabled': music_on.get(),
                   'soundtrack_volume': soundtrack_volume.get()/100}
            try:
                self._save_discord(cfg)
            except (ValueError, RuntimeError, OSError) as exc:
                messagebox.showerror('Discord routing unavailable', str(exc), parent=dlg)
                return
            if close:
                dlg.destroy()
        btnrow = tk.Frame(pad, bg=PANEL)
        btnrow.pack(fill='x', pady=(3, 0))
        self.btn(btnrow, 'SAVE / APPLY ROUTING', lambda: save(False), bg=CYAN,
                 fg=BG, height=1).pack(side='left', fill='x', expand=True, padx=(0, 5))
        def turn_off():
            enabled.set(False)
            save(False)
        self.btn(btnrow, 'TURN OFF', turn_off, bg=PANEL_LIGHT,
                 height=1).pack(side='left', fill='x', expand=True)
        self.btn(pad, 'DONE', lambda: save(True), height=1).pack(fill='x', pady=(6, 0))
        refresh()
        def bind_wheel(widget):
            if not isinstance(widget,(tk.Scale,ttk.Combobox,tk.Entry)):
                widget.bind('<MouseWheel>',wheel,add='+')
            for child in widget.winfo_children(): bind_wheel(child)
        bind_wheel(pad)
        try:
            from nexus_scroll_theme import apply_scrollbar_theme
            apply_scrollbar_theme(self.winfo_toplevel(),dlg)
        except Exception: pass

    def _load_warhorn_for_profile(self, log: bool = True) -> None:
        # A different ship must not continue sounding the previous ship's horn.
        if self._warhorn.is_playing() or self._ptt_pending:
            self._stop_warhorn()
        self._warhorn_config = effective_warhorn(
            self._warhorn_global_config, self._ship_warhorns, self._selected_profile_id)
        self.warhorn_status_var.set(self._warhorn_status_text())
        if log:
            self._append_log('WARHORN PROFILE: ' + self._profile()['name'] +
                             (' (custom)' if self._selected_profile_id in self._ship_warhorns
                              else ' (shared default)'), 'focus')

    def _reset_ship_warhorn(self) -> None:
        # Remove an override, never the user's original global horn file.
        if self._selected_profile_id in self._ship_warhorns:
            updated = dict(self._ship_warhorns)
            updated.pop(self._selected_profile_id)
            atomic_write_json(self._warhorn_profiles_path, serialize_ship_warhorns(updated))
            self._ship_warhorns = updated
        self._load_warhorn_for_profile()

    def _warhorn_status_text(self) -> str:
        cfg = self._warhorn_config
        if not cfg['file']:
            return 'NO SFX LOADED  •  choose your own horn sound'
        state = 'HOTKEY ' + cfg['hotkey'] if cfg['enabled'] else 'HOTKEY OFF'
        return cfg['file'][:30] + '  •  ' + state

    def _save_warhorn(self, settings: dict) -> None:
        settings = normalize_settings(settings)
        parse_hotkey(settings['hotkey'])  # Always validate before saving.
        if settings['file']:
            self._warhorn.resolve_sound(settings['file'])
        if self._warhorn.is_playing() or self._ptt_pending:
            self._stop_warhorn()
        shared = dict(self._warhorn_global_config)
        # Only hotkey/enabled are shared. Preserve the original default sound.
        shared['hotkey'] = settings['hotkey']
        shared['enabled'] = settings['enabled']
        overrides = dict(self._ship_warhorns)
        overrides[self._selected_profile_id] = ship_sound_settings(
            settings['file'], settings['volume'], settings['loop'])
        atomic_write_json(self._warhorn_profiles_path, serialize_ship_warhorns(overrides))
        atomic_write_json(self._warhorn_config_path, shared)
        self._ship_warhorns = overrides
        self._warhorn_global_config = shared
        self._load_warhorn_for_profile(log=False)
        self._warhorn_hotkey.update(settings['hotkey'], settings['enabled'])

    def _cancel_ptt_jobs(self) -> None:
        for attr in ('_ptt_start_job', '_ptt_release_job'):
            job = getattr(self, attr, None)
            if job is not None:
                self.after_cancel(job)
                setattr(self, attr, None)
        self._ptt_pending = False

    def _release_ptt_after_tail(self) -> None:
        """Keep VOIP open for 200 ms after the horn output stops."""
        if not self._auto_ptt.held or self._ptt_release_job is not None:
            return
        self._ptt_release_job = self.after(200, self._finish_ptt_release)

    def _finish_ptt_release(self) -> None:
        self._ptt_release_job = None
        self._auto_ptt.release()

    def _check_auto_ptt(self) -> None:
        if self._closing or not self._auto_ptt.held or self._ptt_pending:
            return
        if not self._warhorn.is_playing():
            self._release_ptt_after_tail()
            return
        self.after(40, self._check_auto_ptt)

    def _play_warhorn_now(self, origin: str) -> None:
        """Start both existing horn outputs without touching the quantum soundtrack."""
        cfg = self._warhorn_config
        action = self._warhorn.toggle(cfg['file'], cfg['volume'], cfg['loop'])
        self._append_log('WARHORN: ' + ('BLASTING' if action == 'playing' else 'STOPPED') +
                         f'  ({origin}; {cfg["file"]})', 'good' if action == 'playing' else 'focus')
        self.warhorn_status_var.set(('BLASTING  •  ' + cfg['hotkey']) if action == 'playing'
                                    else self._warhorn_status_text())
        if self._broadcast.active:
            try:
                if action == 'playing':
                    self._broadcast.play(self._warhorn.resolve_sound(cfg['file']), cfg['loop'])
                else:
                    self._broadcast.stop_sound()
            except Exception as exc:
                self._broadcast.stop_sound()
                self._append_log('PROXIMITY WARHORN: could not route SFX: ' + str(exc), 'warn')
                self._auto_ptt.release()
        if self._discord.active:
            try:
                if action == 'playing':
                    self._discord.play(self._warhorn.resolve_sound(cfg['file']), cfg['loop'])
                else:
                    self._discord.stop_sound()
            except Exception as exc:
                self._discord.stop_sound()
                self._append_log('DISCORD WARHORN: could not route SFX: ' + str(exc), 'warn')
        if self._auto_ptt.held:
            self.after(40, self._check_auto_ptt)

    def _start_warhorn_after_ptt(self, origin: str) -> None:
        self._ptt_start_job = None
        if self._closing or not self._ptt_pending:
            return
        self._ptt_pending = False
        try:
            self._play_warhorn_now(origin)
        except Exception as exc:
            self._auto_ptt.release()
            self._append_log('WARHORN AUDIO ERROR: ' + str(exc), 'error')
            if origin != 'hotkey':
                messagebox.showerror('Warhorn playback error', str(exc))

    def _toggle_warhorn(self, origin: str = 'button') -> None:
        cfg = self._warhorn_config
        if not cfg['file']:
            self._append_log('WARHORN: No effect selected. Open Warhorn / Sound Effects to load one.', 'warn')
            if origin != 'hotkey':
                messagebox.showinfo('Warhorn', 'Load an MP3, WAV, or OGG sound effect first.')
            return
        try:
            if self._ptt_pending:
                # A second tap during the 300 ms lead-in cancels the horn.
                self._cancel_ptt_jobs()
                self._release_ptt_after_tail()
                self.warhorn_status_var.set(self._warhorn_status_text())
                return
            if self._warhorn.is_playing():
                self._warhorn.stop()
                self._broadcast.stop_sound()
                self._discord.stop_sound()
                self._release_ptt_after_tail()
                self.warhorn_status_var.set(self._warhorn_status_text())
                self._append_log('WARHORN: STOPPED (' + origin + ')', 'focus')
                return
            self._cancel_ptt_jobs()
            # Lead-in is ONLY used with the optional, active virtual-cable PTT.
            if self._broadcast.active and self._broadcast_config.get('auto_ptt'):
                self._auto_ptt.press()
                self._ptt_pending = True
                self._ptt_start_job = self.after(300, lambda: self._start_warhorn_after_ptt(origin))
                return
            self._play_warhorn_now(origin)
        except Exception as exc:
            self._cancel_ptt_jobs()
            self._auto_ptt.release()
            self._append_log('WARHORN AUDIO ERROR: ' + str(exc), 'error')
            if origin != 'hotkey':
                messagebox.showerror('Warhorn playback error', str(exc))

    def _stop_warhorn(self) -> None:
        self._cancel_ptt_jobs()
        self._warhorn.stop()
        self._broadcast.stop_sound()
        self._discord.stop_sound()
        self._release_ptt_after_tail()
        self.warhorn_status_var.set(self._warhorn_status_text())
        self._append_log('WARHORN: stopped manually.', 'focus')

    def _warhorn_dialog(self) -> None:
        existing = self._warhorn_dialog_window
        if existing and existing.winfo_exists():
            existing.lift()
            existing.focus_force()
            return
        dlg = tk.Toplevel(self)
        self._warhorn_dialog_window = dlg
        dlg.title('Quantum Epic Arrival - Warhorn Sound Effects')
        dlg.configure(bg=PANEL)
        dlg.geometry('545x655')
        dlg.minsize(505, 620)
        dlg.transient(self)
        dlg.grab_set()
        pad = tk.Frame(dlg, bg=PANEL, padx=20, pady=12)
        pad.pack(fill='both', expand=True)
        self.lbl(pad, 'WARHORN / SOUND EFFECTS', 16, CYAN, 'bold').pack(anchor='w', pady=(0, 7))
        self.lbl(pad, 'A separate audio channel. Does NOT interrupt or change your arrival soundtrack.',
                 9, MUTED, wraplength=480).pack(anchor='w', pady=(0, 7))
        self.lbl(pad, 'SHIP: ' + self._profile()['name'], 11, CYAN, 'bold').pack(anchor='w')
        self.lbl(pad, 'Each ship saves its own sound, volume and looping. Hotkey and VOIP remain shared.',
                 9, MUTED, wraplength=480).pack(anchor='w', pady=(2, 7))
        self.lbl(pad, 'YOUR WARHORN SOUND', 10, CYAN, 'bold').pack(anchor='w', pady=(5, 4))
        selection = tk.StringVar(value=self._warhorn_config['file'])
        files = self._warhorn.available()
        picker = ttk.Combobox(pad, textvariable=selection, values=files,
                              state='readonly', style='Serenity.TCombobox')
        picker.pack(fill='x')
        def use_shared_default():
            try:
                self._reset_ship_warhorn()
            except OSError as exc:
                messagebox.showerror('Warhorn settings', str(exc), parent=dlg)
                return
            cfg = self._warhorn_config
            selection.set(cfg['file'])
            volume.set(round(cfg['volume'] * 100))
            loop.set(cfg['loop'])
            self._append_log('WARHORN: ' + self._profile()['name'] +
                             ' reset to shared default.', 'focus')

        def add_sound():
            choices = filedialog.askopenfilenames(parent=dlg, title='Import warhorn sound effect(s)',
                filetypes=[('Sound effects (MP3 WAV OGG)', '*.mp3 *.wav *.ogg'),
                           ('MP3 files', '*.mp3'), ('WAV files', '*.wav'),
                           ('OGG files', '*.ogg')])
            if not choices:
                return
            imported = []
            try:
                self._warhorn.directory.mkdir(parents=True, exist_ok=True)
                for name in choices:
                    original = Path(name)
                    if original.suffix.lower() not in SFX_EXTENSIONS:
                        continue
                    destination = self._warhorn.directory / original.name
                    if original.resolve() != destination.resolve():
                        number = 2
                        while destination.exists():
                            destination = self._warhorn.directory / f'{original.stem}_{number}{original.suffix}'
                            number += 1
                        shutil.copy2(original, destination)
                    imported.append(destination.name)
            except OSError as exc:
                messagebox.showerror('Warhorn import failed', str(exc), parent=dlg)
                return
            picker['values'] = self._warhorn.available()
            if imported:
                selection.set(imported[-1])
                self._append_log(f'WARHORN: imported {len(imported)} effect(s).', 'good')
        self.btn(pad, '+ ADD SFX (MP3 / WAV / OGG)', add_sound,
                 height=1, bg=PANEL_LIGHT, fg=CYAN).pack(fill='x', pady=(6, 4))
        self.btn(pad, 'USE SHARED DEFAULT FOR THIS SHIP', use_shared_default,
                 height=1, bg=PANEL_LIGHT, fg=MUTED).pack(fill='x', pady=(0, 8))
        self.lbl(pad, 'GLOBAL HOTKEY', 10, CYAN, 'bold').pack(anchor='w', pady=(2, 4))
        key_value = tk.StringVar(value=self._warhorn_config['hotkey'])
        tk.Entry(pad, textvariable=key_value, bg=PANEL_LIGHT, fg=TEXT,
                 insertbackground=CYAN, relief='flat', font=(FONT, 11)).pack(fill='x', ipady=5)
        self.lbl(pad, 'Examples: 8, H, Ctrl+F8, Num7. F9/F10 are reserved.',
                 9, MUTED).pack(anchor='w', pady=(4, 7))
        enabled = tk.BooleanVar(value=self._warhorn_config['enabled'])
        loop = tk.BooleanVar(value=self._warhorn_config['loop'])
        tk.Checkbutton(pad, text='Enable hotkey (while Quantum Epic Arrival is open)', variable=enabled,
                       bg=PANEL, fg=TEXT, selectcolor=PANEL_LIGHT,
                       activebackground=PANEL, activeforeground=TEXT).pack(anchor='w')
        tk.Checkbutton(pad, text='Loop effect until toggled OFF', variable=loop,
                       bg=PANEL, fg=TEXT, selectcolor=PANEL_LIGHT,
                       activebackground=PANEL, activeforeground=TEXT).pack(anchor='w')
        self.lbl(pad, 'WARHORN VOLUME', 10, CYAN, 'bold').pack(anchor='w', pady=(9, 0))
        volume = tk.IntVar(value=round(self._warhorn_config['volume'] * 100))
        slider = tk.Scale(pad, from_=0, to=100, orient='horizontal', variable=volume,
                          bg=PANEL, fg=TEXT, troughcolor=PANEL_LIGHT,
                          activebackground=CYAN, highlightthickness=0, resolution=1,
                          command=lambda x: self._warhorn.set_volume(float(x)/100))
        slider.pack(fill='x', pady=(0, 3))
        def save_changes():
            try:
                hotkey = parse_hotkey(key_value.get())[0]
                sound_file = selection.get()
                if sound_file:
                    self._warhorn.resolve_sound(sound_file)
                self._save_warhorn({'file': sound_file, 'hotkey': hotkey,
                                    'volume': volume.get()/100, 'enabled': enabled.get(),
                                    'loop': loop.get()})
            except (OSError, ValueError) as exc:
                messagebox.showerror('Warhorn settings', str(exc), parent=dlg)
                return False
            self._append_log('WARHORN: settings saved. Shortcut ' + hotkey +
                             '; ' + ('looped' if loop.get() else 'play once') + '.', 'focus')
            return True
        actions = tk.Frame(pad, bg=PANEL)
        actions.pack(fill='x', pady=(7, 0))
        self.btn(actions, '▶  PLAY / TOGGLE',
                 lambda: self._toggle_warhorn('test button') if save_changes() else None,
                 height=1, bg=PANEL_LIGHT, fg=GREEN).pack(side='left', expand=True, fill='x', padx=(0, 5))
        self.btn(actions, '■  STOP', self._stop_warhorn,
                 height=1, bg=PANEL_LIGHT).pack(side='left', fill='x', expand=True)
        def save_and_close():
            if save_changes():
                dlg.destroy()
        self.btn(pad, 'SAVE WARHORN SETTINGS', save_and_close,
                 bg=CYAN, fg=BG, height=2).pack(fill='x', pady=(10, 0))

    def _profile(self, ident: str | None = None) -> dict:
        ident = ident or self._selected_profile_id
        return next((p for p in self._profiles if p['id'] == ident), self._profiles[0])

    def _refresh_profiles(self):
        profile = self._profile()
        self._profile_combo['values'] = [p['name'] for p in self._profiles]
        self.profile_var.set(profile['name'])
        self.engine_var.set(ENGINE_LABELS[profile['engine']])
        self._remove_profile_btn.config(state='disabled' if profile['builtin'] else 'normal')

    def _save_profiles(self):
        atomic_write_json(PROFILES_PATH, {'version': 1,
            'selected_profile': self._selected_profile_id,
            'builtin_scanners': {p['id']:p['engine'] for p in self._profiles if p['builtin']},
            'custom': [{k:p[k] for k in ('id','name','engine')}
                       for p in self._profiles if not p['builtin']]})

    def _settings_path(self, profile_id: str | None = None) -> Path:
        return APP_DIR / self._profile(profile_id)['settings_file']

    def _get_settings(self, profile_id: str | None = None) -> dict:
        return read_json(self._settings_path(profile_id), {'songs': {}})

    def _tracks(self) -> list[str]:
        return sorted([p.name for p in APP_DIR.glob('*.mp3')], key=str.casefold)

    def _load_tracks(self):
        songs = self._tracks()
        self._song_combo['values'] = songs
        data = self._get_settings()
        previous = self.song_var.get()
        selected = data.get('selected_song')
        if selected not in songs:
            selected = previous if previous in songs else next((n for n in songs if 'helldivers' in n.casefold()), songs[0] if songs else '')
        self.song_var.set(selected or '')
        self._show_timing()

    def _show_timing(self):
        data = self._get_settings()
        record = data.get('songs', {}).get(self.song_var.get(), {})
        try:
            delay = float(record.get('extra_delay_seconds', 0.0))
            impact = float(record.get('impact_at_seconds', 14.7))
        except (ValueError, TypeError):
            delay, impact = 0.0, 14.7
        self.delay_var.set(f'{delay:+.1f}s')
        self.impact_var.set(f'{impact:.1f}s into song')

    def _update_offline_setting(self, direction: int | None = None,
                                selected: str | None = None, impact: float | None = None):
        path = self._settings_path()
        data = self._get_settings()
        song = selected or self.song_var.get()
        if not song:
            return
        data.setdefault('songs', {})
        record = data['songs'].setdefault(song, {'impact_at_seconds': 14.7, 'extra_delay_seconds': 0.0})
        if direction is not None:
            value = float(record.get('extra_delay_seconds', 0.0))
            record['extra_delay_seconds'] = round(max(-20.0, min(20.0, value + direction)), 2)
        if impact is not None:
            record['impact_at_seconds'] = round(impact, 2)
        data['selected_song'] = song
        atomic_write_json(path, data)
        self._show_timing()

    def _set_impact_time(self):
        if self._running:
            messagebox.showinfo('Stop monitoring', 'Stop monitoring before changing the musical hit point.')
            return
        if not self.song_var.get():
            messagebox.showinfo('No MP3', 'Select a soundtrack first.')
            return
        current = self._get_settings().get('songs', {}).get(self.song_var.get(), {})
        value = simpledialog.askfloat('Musical hit point',
            'At what second in this MP3 does the dramatic climax begin?\n\nThis setting is saved for this ship and song.',
            initialvalue=float(current.get('impact_at_seconds', 14.7)),
            minvalue=0.1, maxvalue=300.0, parent=self)
        if value is not None:
            self._update_offline_setting(impact=value)
            self._append_log(f'Hit point saved: {value:.2f}s for {self._profile()["name"]}.', 'good')

    def _edit_profile_dialog(self, editing: dict | None = None):
        if self._running:
            messagebox.showinfo('Stop monitoring', 'Stop monitoring before editing ship profiles.')
            return
        if editing and editing['builtin']:
            self._edit_builtin_scanner(editing)
            return
        dialog = tk.Toplevel(self)
        dialog.title('Edit Ship' if editing else 'Add a Ship')
        dialog.configure(bg=PANEL)
        dialog.geometry('460x370')
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.grab_set()
        pad = tk.Frame(dialog, bg=PANEL, padx=22, pady=18)
        pad.pack(fill='both', expand=True)
        tk.Label(pad, text='YOUR SHIP PROFILE', bg=PANEL, fg=CYAN,
                 font=(FONT, 14, 'bold')).pack(anchor='w', pady=(0, 12))
        tk.Label(pad, text='Ship name', bg=PANEL, fg=TEXT, font=(FONT, 10)).pack(anchor='w')
        name_var = tk.StringVar(value=editing['name'] if editing else '')
        name_entry = tk.Entry(pad, textvariable=name_var, bg=PANEL_LIGHT, fg=TEXT,
                              insertbackground=CYAN, relief='flat', font=(FONT, 11))
        name_entry.pack(fill='x', ipady=5, pady=(4, 10))
        name_entry.focus_set()
        tk.Label(pad, text='Scanner method', bg=PANEL, fg=TEXT, font=(FONT, 10)).pack(anchor='w')
        choices = list(ENGINE_LABELS.values())
        engine_var = tk.StringVar(value=ENGINE_LABELS[editing['engine']] if editing else ENGINE_LABELS['auto'])
        ttk.Combobox(pad, textvariable=engine_var, values=choices, state='readonly',
                     style='Serenity.TCombobox').pack(fill='x', pady=(4, 10))
        tk.Label(pad, text='Preferred soundtrack', bg=PANEL, fg=TEXT, font=(FONT, 10)).pack(anchor='w')
        tracks = self._tracks()
        selected = self._get_settings(editing['id']).get('selected_song') if editing else self.song_var.get()
        if selected not in tracks: selected = tracks[0] if tracks else ''
        song_var = tk.StringVar(value=selected)
        ttk.Combobox(pad, textvariable=song_var, values=tracks, state='readonly',
                     style='Serenity.TCombobox').pack(fill='x', pady=(4, 10))
        tk.Label(pad, text='You can adjust timing and set the hit point after saving.\n'
                 'Universal detection is experimental; a ship name does not identify its HUD.', bg=PANEL, fg=MUTED,
                 font=(FONT, 9), justify='left').pack(anchor='w', pady=(1, 9))
        def save():
            name = name_var.get().strip()
            if not name or len(name) > 42:
                messagebox.showwarning('Invalid name', 'Enter a ship name up to 42 characters.', parent=dialog)
                return
            if any(p['name'].casefold() == name.casefold() and (not editing or p['id'] != editing['id']) for p in self._profiles):
                messagebox.showwarning('Duplicate name', 'A ship with that name already exists.', parent=dialog)
                return
            method = next((k for k,v in ENGINE_LABELS.items() if v == engine_var.get()), 'auto')
            song = song_var.get()
            if not editing:
                ident = 'ship_' + uuid.uuid4().hex[:12]
                item = {'id': ident, 'name': name, 'engine': method,
                        'settings_file': f'song_settings_{ident}.json', 'builtin': False}
                if song:
                    atomic_write_json(APP_DIR / item['settings_file'], {
                        'selected_song': song,
                        'songs': {song: {'impact_at_seconds': 14.7, 'extra_delay_seconds': 0.0}}
                    })
                self._profiles.append(item)
            else:
                editing['name'], editing['engine'] = name, method
                item = editing
                if song:
                    data = self._get_settings(item['id'])
                    data.setdefault('songs', {}).setdefault(song,
                        {'impact_at_seconds': 14.7, 'extra_delay_seconds': 0.0})
                    data['selected_song'] = song
                    atomic_write_json(self._settings_path(item['id']), data)
            self._selected_profile_id = item['id']
            try:
                self._save_profiles()
            except OSError as exc:
                messagebox.showerror('Save failed', str(exc), parent=dialog)
                return
            self._refresh_profiles()
            self._load_warhorn_for_profile()
            if self._travel_panel is not None:
                self._travel_panel.set_profile(self._selected_profile_id)
            self.song_var.set('')
            self._load_tracks()
            self._append_log(f'Profile saved: {name} ({method}).', 'good')
            dialog.destroy()
        self.btn(pad, 'SAVE SHIP', save, bg=CYAN, fg=BG, height=2).pack(fill='x')
        dialog.bind('<Return>', lambda e: save())

    def _edit_builtin_scanner(self, profile):
        # Built-in identity and legacy calibration paths remain immutable.
        dialog = tk.Toplevel(self)
        dialog.title('Edit Scanner Method')
        dialog.configure(bg=PANEL)
        dialog.geometry('460x230')
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.grab_set()
        pad = tk.Frame(dialog, bg=PANEL, padx=22, pady=18)
        pad.pack(fill='both', expand=True)
        tk.Label(pad, text=profile['name'].upper() + ' / SCANNER METHOD',
                 bg=PANEL, fg=CYAN, font=(FONT, 14, 'bold')).pack(anchor='w', pady=(0, 12))
        method = tk.StringVar(master=dialog, value=ENGINE_LABELS[profile['engine']])
        ttk.Combobox(pad, textvariable=method, values=list(ENGINE_LABELS.values()),
                     state='readonly', style='Serenity.TCombobox').pack(fill='x', pady=(0, 10))
        tk.Label(pad, text='Your soundtrack, arrival timing, warhorn and drive remain unchanged.',
                 bg=PANEL, fg=MUTED, font=(FONT, 10), wraplength=410, justify='left').pack(anchor='w', pady=(0, 12))
        def save():
            if self._running:
                messagebox.showinfo('Stop monitoring', 'Stop monitoring before changing scanner method.', parent=dialog)
                return
            chosen = next((k for k,v in ENGINE_LABELS.items() if v == method.get()), None)
            if chosen is None:
                return
            previous = profile['engine']
            profile['engine'] = chosen
            try:
                self._save_profiles()
            except OSError as exc:
                profile['engine'] = previous
                messagebox.showerror('Save failed', str(exc), parent=dialog)
                return
            self._refresh_profiles()
            self._append_log(f"Scanner method: {profile['name']} / {ENGINE_LABELS[chosen]} (calibration preserved).", 'good')
            dialog.destroy()
        self.btn(pad, 'SAVE SCANNER METHOD', save, bg=CYAN, fg=BG, height=2).pack(fill='x')
        dialog.bind('<Return>', lambda e: save())

    def _add_profile(self):
        self._edit_profile_dialog()

    def _edit_profile(self):
        self._edit_profile_dialog(self._profile())

    def _delete_profile(self):
        if self._running:
            messagebox.showinfo('Stop monitoring', 'Stop monitoring before deleting a ship profile.')
            return
        profile = self._profile()
        if profile['builtin']:
            return
        if not messagebox.askyesno('Delete profile',
                f'Remove {profile["name"]} from the ship list?\n\n'
                'Your timing file will be kept as a backup.'):
            return
        self._profiles = [p for p in self._profiles if p['id'] != profile['id']]
        self._selected_profile_id = 'polaris'
        self._save_profiles()
        self._refresh_profiles()
        self._load_warhorn_for_profile()
        if self._travel_panel is not None:
            self._travel_panel.set_profile(self._selected_profile_id)
        self.song_var.set('')
        self._load_tracks()
        self._append_log(f'Profile hidden: {profile["name"]} (timing file preserved).', 'warn')

    def _change_profile(self, _event=None):
        if self._running:
            self._refresh_profiles()
            return
        selected = next((p for p in self._profiles if p['name'] == self.profile_var.get()), None)
        if selected is None: return
        self._selected_profile_id = selected['id']
        self._save_profiles()
        self._refresh_profiles()
        self._load_warhorn_for_profile()
        if self._travel_panel is not None:
            self._travel_panel.set_profile(self._selected_profile_id)
        self.song_var.set('')
        self._current_eta = self._current_distance = self._current_speed = None
        self._trip_started_at = None
        self._load_tracks()
        self._append_log('Flight profile: ' + selected['name'], 'focus')
        self.status_var.set('Profile ready — click START MONITORING')

    def _change_song(self, _event=None):
        name = self.song_var.get()
        if not name:
            return
        if self._running:
            self._actions.put('select_song:' + name)
        else:
            self._update_offline_setting(selected=name)
        self._show_timing()

    def _next_song(self):
        if self._running:
            self._actions.put('next_song')
            return
        tracks = self._tracks()
        if not tracks:
            messagebox.showinfo('No MP3 found', 'Add an MP3 file to your music library first.')
            return
        current = self.song_var.get()
        new = tracks[(tracks.index(current) + 1) % len(tracks)] if current in tracks else tracks[0]
        self.song_var.set(new)
        self._update_offline_setting(selected=new)
        self._append_log('Selected next track: ' + new, 'focus')

    def _tune(self, direction: int):
        if not self.song_var.get():
            messagebox.showinfo('No music', 'Add or select an MP3 first.')
            return
        if self._running:
            self._actions.put('later' if direction > 0 else 'earlier')
        else:
            try:
                self._update_offline_setting(direction=direction)
                self._append_log(f'Timing saved: {self.delay_var.get()} (next jump)', 'good')
            except OSError as exc:
                messagebox.showerror('Settings error', str(exc))

    def _add_music(self):
        filenames = filedialog.askopenfilenames(title='Choose your music files',
                        filetypes=[('MP3 audio', '*.mp3')])
        if not filenames:
            return
        n = 0
        for filename in filenames:
            source = Path(filename)
            destination = APP_DIR / source.name
            if destination.exists():
                continue
            try:
                shutil.copy2(source, destination)
                n += 1
            except OSError as exc:
                messagebox.showerror('Music import error', str(exc))
        self._load_tracks()
        self._append_log(f'Imported {n} new MP3 file(s).', 'good')
        if self._running:
            self._append_log('To select an added song during monitoring, press F10 or choose it from the menu.', 'focus')

    def _toggle_music(self):
        if self._running:
            self._actions.put('toggle')
        else:
            self._music_enabled = not self._music_enabled
            self.music_var.set('MUSIC ON' if self._music_enabled else 'MUSIC OFF')
            self._append_log('Music preference will apply when scanning starts.', 'focus')

    def _set_music_volume(self, value):
        self._music_volume = max(0.0, min(1.0, float(value) / 100.0))
        self.music_volume_label.set(f'MUSIC VOLUME  {self._music_volume:.0%}')
        atomic_write_json(APP_DIR / 'music_volume.json', {'volume': self._music_volume})
        if self._running:
            self._actions.put(('music_volume', self._music_volume))

    def _toggle_popup(self):
        if self._running:
            self._actions.put('toggle_overlay')
        else:
            self._overlay_enabled = not self._overlay_enabled
            atomic_write_json(APP_DIR / 'overlay_settings.json', {'enabled': self._overlay_enabled})
            self.overlay_var.set('POPUPS ON' if self._overlay_enabled else 'POPUPS OFF')

    def _open_folder(self):
        if sys.platform == 'win32':
            os.startfile(str(APP_DIR))
        else:
            self._append_log(f'Music folder: {APP_DIR}', 'focus')

    def _start(self):
        if self._running:
            return
        if not self._tracks():
            messagebox.showinfo('Add a soundtrack', 'Copy or import an MP3 file before starting.')
            return
        self._running = True
        self._stop.clear()
        self._watchdog_last = time.monotonic()
        self._watchdog_warned = False
        self._watchdog_restart = False
        self._actions = queue.Queue()
        self._current_distance = self._current_eta = self._current_speed = None
        self._trip_started_at = None
        self._locked = False
        self._state = 'INITIALIZING'
        self._start_btn.config(state='disabled')
        self._stop_btn.config(state='normal')
        self._profile_combo.config(state='disabled')
        self._new_profile_btn.config(state='disabled')
        self._edit_profile_btn.config(state='disabled')
        self._remove_profile_btn.config(state='disabled')
        self._reset_btn.config(state='normal')
        self._experiment_button.config(state='disabled')
        self.status_var.set('Starting OCR monitor and music engine…')
        self._append_log('Starting ' + self._profile()['name'], 'focus')
        profile_id = self._selected_profile_id
        mode = self._profile()['engine']
        song = self.song_var.get()
        monitor = int(self.monitor_var.get())
        enabled = self._music_enabled
        eta_mode = self._eta_mode
        flash_enabled = self._flash_enabled
        if mode != 'auto' and (eta_mode != 'baseline' or flash_enabled):
            self._append_log('Experimental sensors are only available with Universal / Auto Detection.', 'warn')
            eta_mode, flash_enabled = 'baseline', False
        self._worker = threading.Thread(target=self._engine_worker, args=(mode,profile_id,song,monitor,enabled,eta_mode,flash_enabled),
                                        daemon=True, name='serenity-quantum-engine')
        self._worker.start()

    def _stop_scan(self):
        if not self._running:
            return
        self._stop.set()
        self._state = 'STOPPING'
        self.status_var.set('Stopping scanner; please wait…')
        self._append_log('Stop requested.', 'warn')

    def _reset_tracking(self):
        if self._running:
            self._actions.put('reset_tracking')
            self._append_log('Requested manual tracking reset (song timing untouched).', 'focus')

    def _engine_worker(self, mode: str, profile_id: str, song_name: str, monitor: int, enabled: bool, eta_mode: str, flash_enabled: bool):
        engine = None
        hotkey = None
        popup = None
        player = None
        try:
            import importlib
            engine = importlib.import_module('engine_ironclad' if mode == 'ironclad' else 'engine_auto')
            # Preserve the exact detection and ETA routines in each verified engine.
            # The profile only redirects its persistent song settings filename.
            engine.BASE_FOLDER = APP_DIR
            engine.LEGACY_TUNING_FILE = APP_DIR / 'timing_offset.json'
            engine.SONG_SETTINGS_FILE = self._settings_path(profile_id)
            engine.OVERLAY_SETTINGS_FILE = APP_DIR / 'overlay_settings.json'
            engine.print = lambda *values, **kw: self._events.put({
                'type': 'log', 'line': ' '.join(str(v) for v in values)})
            engine.setup_tesseract()
            library = engine.SongLibrary(APP_DIR)
            if song_name in [p.name for p in library.tracks] and library.selected_name != song_name:
                library.selected_name = song_name
                library.save()
            track = library.current
            if track is None:
                raise RuntimeError('No MP3 files found. Add your music in the main window.')
            from pygame import mixer
            player = MixerMirror(mixer, self._discord, lambda message: self._events.put({'type': 'log', 'line': message}))
            player.init()
            player.music.load(str(track))
            player.music.set_volume(self._music_volume)
            hotkey = engine.MusicHotkeys()
            popup = engine.TrackOverlay()
            popup.start()
            hotkey.start()
            args = SimpleNamespace(monitor=monitor, dry_run=False, music_volume=self._music_volume,
                                   eta_mode=eta_mode, flash_enabled=flash_enabled)
            self._events.put({'type': 'started', 'name': track.name,
                              'delay': library.params()[1], 'impact': library.params()[0],
                              'overlay': popup.enabled})
            if not enabled:
                # Execute F9 toggle in engine loop, not an emulated keypress.
                self._actions.put('toggle')
            engine.run_detector(args, player, hotkey, True, library, track.name, popup,
                                stop_event=self._stop, gui_commands=self._actions,
                                event_callback=lambda e: self._events.put(e))
        except Exception as exc:
            self._events.put({'type': 'error', 'message': f'{exc}',
                              'trace': traceback.format_exc()})
        finally:
            if hotkey:
                try: hotkey.close()
                except Exception: pass
            if popup:
                try: popup.close()
                except Exception: pass
            if player:
                try:
                    player.music.stop()
                    # If the independent warhorn is active, don't terminate the
                    # shared mixer and cut off its sound while stopping scanning.
                    if not self._warhorn.is_playing():
                        player.quit()
                except Exception:
                    pass
            self._events.put({'type': 'stopped'})

    def _process_events(self):
        try:
            for _ in range(200):
                try: event = self._events.get_nowait()
                except queue.Empty: break
                kind = event.get('type')
                if self._travel_panel is not None:
                    try:
                        self._travel_panel.observe(event)
                    except Exception:
                        # Planner failures must never interrupt music/UI events.
                        self._travel_panel.live.set('Travel estimate unavailable')
                if kind == 'log':
                    text = event.get('line','').strip()
                    if text:
                        tag = 'good' if 'MUSIC STARTED' in text or 'TRACK LOCKED' in text else ('warn' if 'waiting' in text.lower() or 'warning' in text.lower() else '')
                        self._append_log(text, tag)
                elif kind == 'scan_heartbeat':
                    self._watchdog_last = time.monotonic()
                    self._watchdog_warned = False
                elif kind == 'started':
                    self._state = 'MONITORING'
                    self.song_var.set(event['name'])
                    self.delay_var.set(f"{event['delay']:+.1f}s")
                    self.impact_var.set(f"{event['impact']:.1f}s into song")
                    self._overlay_enabled = event.get('overlay', True)
                    self.overlay_var.set('POPUPS ON' if self._overlay_enabled else 'POPUPS OFF')
                    self.status_var.set('Monitoring Star Citizen display — first-person cockpit view')
                    self._append_log('Scanner is active; use F9/F10 in-game.', 'good')
                elif kind == 'telemetry':
                    self._current_distance = event.get('distance')
                    if event.get('moving', 0) >= 2 and getattr(self, '_trip_started_at', None) is None:
                        self._trip_started_at = time.monotonic()
                    self._current_eta, self._eta_label = travel_display_eta(
                        event.get('distance'), event.get('speed'),
                        event.get('eta'), event.get('moving', 0))
                    self._current_speed = event.get('speed')
                    self._last_telemetry_at = time.monotonic()
                    if event.get('moving',0) >= 1 and self._state not in ('MUSIC PLAYING','STOPPING'):
                        self._state = 'QUANTUM TRACKING'
                        self._locked = True
                elif kind == 'state':
                    self._state = event.get('state','MONITORING')
                    if self._state in ('READY', 'SEARCHING HUD'):
                        self._locked = False
                        self._current_eta = self._current_speed = None
                        self._trip_started_at = None
                elif kind == 'music':
                    self._music_enabled = event.get('enabled', True)
                    self.music_var.set('MUSIC ON' if self._music_enabled else 'MUSIC OFF')
                    self._append_log('Music ' + ('armed' if self._music_enabled else 'disabled'), 'focus')
                elif kind == 'song':
                    self._load_tracks()
                    if event.get('name'):
                        self.song_var.set(event['name'])
                        self._show_timing()
                elif kind == 'tuning':
                    self.delay_var.set(f"{event['delay']:+.1f}s")
                elif kind == 'overlay':
                    self._overlay_enabled = event.get('enabled', True)
                    self.overlay_var.set('POPUPS ON' if self._overlay_enabled else 'POPUPS OFF')
                elif kind == 'warhorn_hotkey':
                    self._toggle_warhorn('hotkey')
                elif kind == 'flash_candidate':
                    delta = event.get('offset')
                    detail = f' ({delta:+.1f}s vs scheduled music impact)' if delta is not None else ''
                    self._append_log('Visual exit flash candidate detected' + detail +
                                     ' — diagnostic only; audio unchanged.', 'focus')
                elif kind == 'error':
                    self._state = 'ERROR'
                    self._append_log('ERROR: ' + event.get('message','Unknown error'), 'error')
                    self._append_log(event.get('trace','').strip(), 'error')
                    self.status_var.set('Scanner error — see event log')
                elif kind == 'stopped':
                    self._warhorn.engine_stopped()
                    self._running = False
                    self._start_btn.config(state='normal')
                    self._stop_btn.config(state='disabled')
                    self._profile_combo.config(state='readonly')
                    self._new_profile_btn.config(state='normal')
                    self._edit_profile_btn.config(state='normal')
                    self._reset_btn.config(state='disabled')
                    self._experiment_button.config(state='normal')
                    self._refresh_profiles()
                    if self._state != 'ERROR':
                        self._state = 'STANDBY'
                        self.status_var.set('Monitoring stopped. Ready when you are.')
                    self._show_timing()
                    self._append_log('Scanner stopped.', 'focus')
                    if getattr(self, '_watchdog_restart', False) and not self._closing:
                        self._watchdog_restart = False
                        self.after(500, self._start)
        finally:
            if not self._closing:
                if self._running and not self._stop.is_set() and hasattr(self, '_watchdog_last'):
                    age = time.monotonic() - self._watchdog_last
                    if age > 45 and not getattr(self, '_watchdog_warned', False):
                        self._watchdog_warned = True
                        self._watchdog_restart = True
                        self._append_log(f'SCANNER WATCHDOG: no completed OCR scan for {age:.0f}s; requesting safe restart.', 'warn')
                        self._stop_scan()
                self.after(80, self._process_events)

    def _render_initial_log(self):
        self._append_log('Welcome to Quantum Epic Arrival v1.4.17.', 'focus')
        self._append_log('Universal detection: experimental across ship HUDs. Classic: original V9 fixed reader.')
        self._append_log('F9 music ON/OFF  |  F10 next song  |  Alt+F10 popups  |  Ctrl/Shift+F9 timing')
        self._append_log('TEST LAB: Baseline vs Predictive ETA; optional visual exit flash observer. Both experimental.')
        self._append_log('WARHORN: separate local SFX; optional Proximity VOIP cable routing defaults OFF.')
        if not self._tracks():
            self._append_log('No MP3s found. Click + ADD MP3 to import your soundtrack.', 'warn')

    def _append_log(self, line, tag=''):
        if not line or self._closing:
            return
        self._log.config(state='normal')
        for linepart in str(line).splitlines():
            stamped = time.strftime('%H:%M:%S') + '  ' + linepart + '\n'
            self._log.insert('end', stamped, tag)
            self._log_lines += 1
            try:
                path = APP_DIR / 'epic_arrival_fast_controls.log'
                if path.exists() and path.stat().st_size > 1_500_000:
                    path.replace(APP_DIR / 'epic_arrival_fast_controls.previous.log')
                with path.open('a', encoding='utf-8') as stream:
                    stream.write(stamped)
            except OSError:
                pass
        if self._log_lines > 650:
            self._log.delete('1.0', '150.0')
            self._log_lines -= 149
        self._log.see('end')
        self._log.config(state='disabled')

    def _toggle_logs(self):
        # Only the visual panel collapses; the existing Text buffer continues
        # receiving diagnostics and COPY LOG remains available.
        self._logs_visible = not self._logs_visible
        if self._logs_visible:
            self._canvas.configure(height=336)
            self._log.pack(fill='both', expand=True)
            self._log_toggle_button.configure(text='HIDE LOGS')
        else:
            self._log.pack_forget()
            self._canvas.configure(height=440)
            self._log_toggle_button.configure(text='SHOW LOGS')

    def _copy_log(self):
        content = self._log.get('1.0','end-1c')
        self.clipboard_clear()
        self.clipboard_append(content)
        self.status_var.set('Diagnostic log copied to clipboard')

    def _animate(self):
        if self._closing:
            return
        self._frame += 1
        c = self._canvas
        w, h = max(600,c.winfo_width()), max(290,c.winfo_height())
        c.delete('all')
        # Fine structural grid.
        for x in range(0,w,45):
            c.create_line(x,0,x,h,fill='#132332',width=1)
        for y in range(0,h,45):
            c.create_line(0,y,w,y,fill='#132332',width=1)
        # Atmospheric stars: static points and restrained shimmer.
        for sx,sy,rad,phase in self._stars:
            x=sx*w; y=sy*h
            shade = '#35536B' if math.sin(self._frame*.035 + phase*8) > 0.25 else '#203849'
            c.create_oval(x-rad*.38,y-rad*.38,x+rad*.38,y+rad*.38,fill=shade,outline='')
        cx,cy = w*.50, h*.51
        locked = self._running and self._locked
        active = self._running
        color = GOLD if self._state == 'MUSIC PLAYING' else (GREEN if locked else CYAN)
        for i,r in enumerate((89,110,136)):
            c.create_oval(cx-r,cy-r,cx+r,cy+r,outline=('#253F53' if i<2 else BORDER),width=1)
        angle = (self._frame * (2.5 if active else 0.8)) % 360
        for j,r in enumerate((99,122)):
            c.create_arc(cx-r,cy-r,cx+r,cy+r,start=angle*(1 if j==0 else -1),
                         extent=45 if j==0 else 72,style='arc',outline=color,width=3 if j==0 else 2)
        # Radar sweep
        rr=129
        a=math.radians(angle)
        c.create_line(cx,cy,cx+rr*math.cos(a),cy-rr*math.sin(a),fill='#2A6674',width=1)
        c.create_line(cx-155,cy,cx+155,cy,fill='#1E3444',width=1)
        c.create_line(cx,cy-154,cx,cy+154,fill='#1E3444',width=1)
        c.create_oval(cx-5,cy-5,cx+5,cy+5,fill=color,outline='')
        c.create_text(cx,38,text='EPIC ARRIVAL  /  QUANTUM SYNC',fill=CYAN,
                      font=(FONT,11,'bold'))
        pulse = int((math.sin(self._frame*.045)+1)*20)
        age = max(0.0, time.monotonic()-self._last_telemetry_at)
        eta = max(0.0, self._current_eta-age) if self._current_eta is not None and age < 7 else None
        trip_start = getattr(self, '_trip_started_at', None)
        planner_seconds = None
        if eta is None and age < 7 and self._travel_panel is not None:
            # The calibrated music ETA only covers the final approach. For long
            # quantum jumps use the independent, per-ship drive estimate.
            # This is display-only: never modify engine/song event timing.
            planner_seconds = self._travel_panel.countdown()
        seconds = eta if eta is not None else planner_seconds
        label = getattr(self, '_eta_label', 'CALCULATING')
        desc = self._state if self._running else 'AWAITING ACTIVATION'
        if self._state == 'READY' or not self._running:
            label, seconds = 'READY FOR NEXT JUMP', None
        elif age >= 7:
            label, seconds = 'REACQUIRING HUD', None
        elif seconds is not None and seconds <= 0:
            label, seconds = 'AWAITING ARRIVAL', None
        elif eta is not None:
            desc = 'CALIBRATED ARRIVAL ESTIMATE'
        elif planner_seconds is not None:
            label = ('PARTIAL TRIP EST. (MIN:SEC)' if self._travel_panel.partial
                     else 'EST. REMAINING (MIN:SEC)')
            desc = 'SHIP DRIVE MODEL - APPROXIMATE'
        elif trip_start is not None:
            # Do not substitute an elapsed-time count-up for the countdown.
            label = 'ESTIMATE UNAVAILABLE'
            desc = 'SELECT QUANTUM DRIVE UNDER SHOW ESTIMATE +'
        c.create_text(cx,cy-42,text=label,fill=MUTED,font=(FONT,11,'bold'))
        display_eta = f'{int(seconds)//60}:{int(seconds)%60:02d}' if seconds is not None else '--:--'
        c.create_text(cx,cy,text=display_eta,fill=TEXT,font=(FONT,36,'bold'))
        c.create_text(cx,cy+49,text=desc,fill=color,font=(FONT,10,'bold'))
        c.create_text(19,20,anchor='nw',text='HUD SENSOR ARRAY  //  PASSIVE',
                      fill=MUTED,font=('Consolas',9))
        c.create_text(w-16,h-17,anchor='se',text='PASSIVE SCREEN MONITOR  •  STAR CITIZEN',
                      fill=MUTED,font=('Consolas',9))
        status_text = '●  ' + self._state
        self._pill.config(text=status_text, fg=color)
        self._stat_widgets['DESTINATION DISTANCE'].config(text=readable_distance(self._current_distance)
                     if time.monotonic()-self._last_telemetry_at < 7 else '--')
        self._stat_widgets['QUANTUM SPEED'].config(text=f'{self._current_speed:,.0f} km/s'
                     if self._current_speed and time.monotonic()-self._last_telemetry_at < 7 else '--')
        self._stat_widgets['HUD TRACKING'].config(text='LOCKED' if locked else ('SCANNING' if active else 'OFFLINE'),
                                                  fg=GREEN if locked else (CYAN if active else MUTED))
        self.after(100, self._animate)

    def close_app(self):
        self._closing = True
        self._stop.set()
        self._warhorn_hotkey.close()
        self._cancel_ptt_jobs()
        self._auto_ptt.release()
        self._broadcast.close()
        self._discord.close()
        self._warhorn.close()
        self.destroy()


if __name__ == '__main__':
    try:
        App().mainloop()
    except Exception as exc:
        # --windowed gives no visible console; retain diagnosable failures.
        try:
            (APP_DIR / 'serenity_startup_error.txt').write_text(traceback.format_exc(), encoding='utf-8')
        except OSError:
            pass
        try:
            root = tk.Tk(); root.withdraw()
            messagebox.showerror('Serenity Startup Error', f'{exc}\n\nSee serenity_startup_error.txt for details.')
            root.destroy()
        except Exception:
            pass
        raise
