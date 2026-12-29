"""Serenity Companion: a standalone, offline Star Citizen speech-to-command utility.
External keyboard shortcuts only. No modification of game files or game memory.
"""
from __future__ import annotations
import json
import math
import queue
import shutil
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from serenity_core import (VERSION, COMMANDS, DEFAULT_CONFIG, CommandRouter,
                           validate_press_duration, duration_for,
                           validate_repeat_interval, repeat_interval_for, can_repeat,
                           repeat_control_phrases, validate_repeat_control_aliases,
                           all_commands, custom_command, add_custom_command,
                           delete_custom_command, validate_aliases,
                           command_grammar, config_path, load_config, model_folder, save_config, wake_audio_allowed)
from serenity_core import cortana_transcript, normalize, aliases_for, DANGEROUS, available_sequence_cancel, available_hold_stop_all
import dynamic_chain as chaining
from serenity_core import command_category, command_enabled, active_mode, CATEGORIES, MODES
from serenity_core import can_hold,hold_stops,validate_hold
from continuous_hold import HoldController
from serenity_core import is_sequence,validate_sequence
from sequence_tools import SequenceController
from sequence_editor import open_editor
from joystick_tools import JoystickScanner, profile_bindings, matches_for_button, matches_for_hat
from repeat_tools import RepeatController
from voice_engine import OfflineListener
import door_overlay
from windows_keys import (parse_hotkey, parse_action_binding, is_mouse_binding,
                          press_hotkey, is_star_citizen_focused,
                          focused_window_title, focused_process_name, input_block_reason)

BG = '#0b1424'
PANEL = '#15233a'
PANEL2 = '#1b3049'
TEXT = '#e2edf6'
MUTED = '#9db1c6'
CYAN = '#54e3df'
GOLD = '#f5c777'
RED = '#f0a4a6'
MODEL_URL = 'https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip'


def button(parent, label, action, color=CYAN):
    return tk.Button(parent, text=label, command=action, bg=PANEL2, fg=color,
                     activebackground='#294966', activeforeground='#ffffff',
                     relief='flat', bd=0, cursor='hand2', padx=12, pady=8,
                     font=('Segoe UI', 10, 'bold'))


def lbl(parent, text, color=TEXT, size=10, bold=False):
    return tk.Label(parent, text=text, bg=parent.cget('bg'), fg=color,
                    font=('Segoe UI', size, 'bold' if bold else 'normal'),
                    justify='left', anchor='w')


class ScrollablePage(tk.Frame):
    """Vertically scrollable notebook tab that stretches with window width."""
    def __init__(self, master):
        super().__init__(master, bg=BG)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0, borderwidth=0)
        self.scrollbar = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview, style='Nexus.Vertical.TScrollbar')
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.scrollbar.pack(side='right', fill='y')
        self.canvas.pack(side='left', fill='both', expand=True)
        self.inner = tk.Frame(self.canvas, bg=BG)
        self.inner_id = self.canvas.create_window((0, 0), window=self.inner, anchor='nw')
        self.canvas.bind('<Configure>', self._canvas_resized)
        self.inner.bind('<Configure>', self._content_resized)

    def _canvas_resized(self, event):
        self.canvas.itemconfigure(self.inner_id, width=max(10, event.width))
        self._content_resized()

    def _content_resized(self, event=None):
        bounds = self.canvas.bbox('all')
        if bounds:
            self.canvas.configure(scrollregion=bounds)


class SerenityApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f'Serenity Companion · Command Control v{VERSION}')
        self.geometry('930x600')
        self.minsize(740, 440)
        self.configure(bg=BG)
        self.config_data = load_config()
        self.router = CommandRouter(self.config_data)
        self.events = queue.Queue()
        self.listener = OfflineListener(self.events)
        self.recognition_mode = tk.StringVar(value='Command focus')
        self.active_recognition_mode = 'Command focus'
        self.dynamic_chain_var=tk.BooleanVar(value=bool(self.config_data.get('dynamic_chaining',True)))
        def bounded(key,default,lo,hi):
            try:return max(lo,min(hi,float(self.config_data.get(key,default))))
            except (ValueError,TypeError):return default
        self.mic_gain_var=tk.DoubleVar(value=bounded('mic_gain_db',0,0,12))
        self.mic_gain_var.trace_add('write',lambda *_:self.listener.set_gain(self.mic_gain_var.get()))
        self.activation_volume_var=tk.IntVar(value=int(bounded('activation_volume',70,0,100)))
        self.engine_var=tk.StringVar(value=self.config_data.get('speech_engine','sherpa'))
        self.active_engine='vosk'
        self.calibrating=False
        self.meter_peak=tk.DoubleVar(value=-90)
        self.meter_hold=tk.DoubleVar(value=-90)
        self.meter_clip=tk.BooleanVar(value=False)
        self.calibration_text=tk.StringVar(value='Start calibration')
        self._peak_until=0.;self._clip_until=0.
        self.speech_pause_var=tk.DoubleVar(value=bounded('speech_pause_tolerance',2,.5,5))
        self.chain_delay_var=tk.DoubleVar(value=bounded('chain_action_delay',.3,.1,2))
        self.chain_active=False
        self.chain_collecting=False
        self.chain_pending=None
        self.chain_generation=0
        self.chain_state=tk.StringVar(value='Ready')
        self.mic_level = tk.DoubleVar(value=0)
        self.mic_level_text = tk.StringVar(value='MIC MUTED')
        self.speech_confidence_text = tk.StringVar(value='Confidence: --')
        self.repeats = RepeatController(on_end=lambda cid: self.events.put(('repeat_ended', cid)))
        self.key_output_lock = threading.Lock()
        self.holds=HoldController(self.key_output_lock,lambda msg:self.events.put(("log",msg)))
        self.sequences=SequenceController(self.key_output_lock,lambda msg:self.events.put(("log",msg)))
        self.profile_rows = []
        self.profile_name = '' 
        self.mic_items = {}
        self.start_after_download = False
        self.status = tk.StringVar(value='MUTED')
        self.last_heard = tk.StringVar(value='Waiting for activation…')
        self.test_var = tk.BooleanVar(value=bool(self.config_data['test_mode']))
        self.game_var = tk.BooleanVar(value=bool(self.config_data['game_only']))
        self.keyboard_method_var = tk.StringVar(value=self.config_data.get('keyboard_method', 'scancode'))
        self.key_status_var = tk.StringVar(value='')
        self.confidence_var = tk.IntVar(value=int(self.config_data['wake_confidence']))
        self.chime_var = tk.BooleanVar(value=bool(self.config_data['wake_chime']))
        self.execution_tone_var = tk.BooleanVar(value=bool(self.config_data.get('command_execution_tone', False)))
        self.selected_binding_id = COMMANDS[0][0]
        self.command_name_var = tk.StringVar(value=COMMANDS[0][1])
        self.command_category_var = tk.StringVar(value='Ship')
        self.hold_enabled_var=tk.BooleanVar(value=False)
        self.hold_stop_var=tk.StringVar(value='')
        self.hold_status_var=tk.StringVar(value='No held key')
        self.require_confirm_var = tk.BooleanVar(value=False)
        self.press_duration_var = tk.StringVar(value="0.09")
        self.repeat_enabled_var = tk.BooleanVar(value=False)
        self.repeat_interval_var = tk.StringVar(value='3.0')
        self.repeat_start_var = tk.StringVar(value='')
        self.repeat_stop_var = tk.StringVar(value='')
        self._setup_style()
        self._build_ui()
        self.bind_all('<MouseWheel>', self._wheel_scroll_page, add='+')
        self.bind_all('<Button-4>', self._wheel_scroll_page, add='+')
        self.bind_all('<Button-5>', self._wheel_scroll_page, add='+')
        self.test_var.trace_add('write', lambda *_: self._sync_test_safety())
        self.game_var.trace_add('write', lambda *_: self._refresh_key_status())
        self._refresh_key_status()
        self._refresh_commands()
        self._refresh_mics()
        self.after(120, self._pump)
        self.after(90, self._animate)
        self.protocol('WM_DELETE_WINDOW', self._close)
        self.log('Ready: voice commands, timed holds and optional repeat.')
        self.log('Press START LISTENING. If the speech model is missing, setup will offer to download it.')

    def _setup_style(self):
        style = ttk.Style(self)
        style.theme_use('clam')
        from nexus_scroll_theme import apply_scrollbar_theme
        apply_scrollbar_theme(self, self)
        style.configure('TNotebook', background=BG, borderwidth=0)
        style.configure('TNotebook.Tab', background=PANEL2, foreground=TEXT,
                        padding=(18, 9), font=('Segoe UI', 10, 'bold'))
        style.map('TNotebook.Tab', background=[('selected', '#28526c')],
                  foreground=[('selected', CYAN)])
        style.configure('Treeview', background=PANEL, foreground=TEXT,
                        fieldbackground=PANEL, borderwidth=0, rowheight=31,
                        font=('Segoe UI', 10))
        style.configure('Treeview.Heading', background=PANEL2, foreground=CYAN,
                        font=('Segoe UI', 10, 'bold'))
        style.map('Treeview', background=[('selected', '#285c73')],
                  foreground=[('selected', '#ffffff')])
        style.configure('TCombobox', fieldbackground=PANEL2, foreground=TEXT,
                        background=PANEL2)

    def _build_ui(self):
        top = tk.Frame(self, bg=BG)
        top.pack(fill='x', padx=13, pady=(7, 2))
        tk.Label(top, text='SERENITY / COMPANION', bg=BG, fg=TEXT,
                 font=('Segoe UI', 18, 'bold')).pack(side='left')
        tk.Label(top, text='OFFLINE VOICE COMMAND CENTER  •  STAR CITIZEN',
                 bg=BG, fg=CYAN, font=('Segoe UI', 9, 'bold')).pack(side='left', padx=9, pady=(6, 0))
        tk.Label(top, textvariable=self.status, bg=PANEL2, fg=CYAN,
                 font=('Segoe UI', 11, 'bold'), padx=14, pady=8).pack(side='right')

        header = tk.Frame(self, bg=PANEL)
        header.pack(fill='x', padx=13, pady=4)
        self.orb = tk.Canvas(header, width=78, height=78, bg=PANEL, highlightthickness=0)
        self.orb.pack(side='left', padx=8, pady=3)
        htext = tk.Frame(header, bg=PANEL)
        htext.pack(side='left', fill='x', expand=True, pady=4)
        lbl(htext, 'Wake phrase: “Serenity”', CYAN, 12, True).pack(anchor='w')
        lbl(htext, 'Say “Serenity, landing gear down” or “Serenity, combat mode”.',
            TEXT, 9).pack(anchor='w', pady=2)
        tk.Label(htext, textvariable=self.last_heard, bg=PANEL, fg=MUTED,
                 font=('Segoe UI', 10), anchor='w', wraplength=660).pack(anchor='w')
        buttons = tk.Frame(header, bg=PANEL)
        buttons.pack(side='right', padx=7)
        button(buttons, 'START LISTENING', self._start).pack(fill='x', pady=4)
        button(buttons, 'MUTE MICROPHONE', self._stop, GOLD).pack(fill='x', pady=4)
        tk.Label(htext, textvariable=self.key_status_var, bg=PANEL, fg=GOLD,
                 font=('Segoe UI', 11, 'bold'), anchor='w').pack(anchor='w', pady=(5, 2))

        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill='both', expand=True, padx=13, pady=(3, 5))
        self.commands_page = ScrollablePage(self.tabs)
        self.settings_page = ScrollablePage(self.tabs)
        self.tabs.add(self.commands_page, text='VOICE COMMANDS')
        self.tabs.add(self.settings_page, text='MICROPHONE / SAFETY')
        self._build_commands(self.commands_page.inner)
        self._build_settings(self.settings_page.inner)
        bottom = tk.Frame(self, bg=BG)
        bottom.pack(fill='x', padx=13, pady=(0, 6))
        lbl(bottom, 'LIVE ACTIVITY', CYAN, 9, True).pack(anchor='w')
        self.logbox = tk.Text(bottom, height=3, bg='#08111f', fg='#bed9e6',
                              insertbackground=TEXT, font=('Consolas', 9),
                              borderwidth=0, relief='flat', state='disabled')
        self.logbox.pack(fill='x')

    def _wheel_scroll_page(self, event):
        """Mouse wheel scrolls visible notebook page, not entries or the command list."""
        try:
            widget = self.winfo_containing(self.winfo_pointerx(), self.winfo_pointery())
            if not widget or widget.winfo_toplevel() is not self:
                return
            page_name = self.tabs.select()
            if not page_name:
                return
            page = self.nametowidget(page_name)
            current = widget
            while current is not None and current is not page:
                if isinstance(current, (ttk.Treeview, tk.Text, tk.Scale, ttk.Combobox, ttk.Scrollbar)):
                    return  # leave nested lists and controls to their own scrolling
                current = current.master
            if current is not page:
                return
            if getattr(event, 'num', None) == 4:
                delta = -3
            elif getattr(event, 'num', None) == 5:
                delta = 3
            else:
                delta = -int(event.delta / 120)
                if not delta and event.delta:
                    delta = -1 if event.delta > 0 else 1
            if delta:
                page.canvas.yview_scroll(delta, 'units')
                return 'break'
        except (tk.TclError, AttributeError):
            return

    def _build_commands(self, parent):
        lbl(parent, 'Use the built-in commands or add ANY ship function with your own spoken phrase and keybind.',
            MUTED).pack(anchor='w', padx=8, pady=(14, 8))
        treebox = tk.Frame(parent, bg=BG)
        treebox.pack(fill='both', expand=True, padx=8)
        self.tree = ttk.Treeview(treebox, columns=('command', 'binding'), show='headings', height=9)
        self.tree.heading('command', text='VOICE COMMAND')
        self.tree.heading('binding', text='YOUR KEYBIND')
        self.tree.column('command', width=380, stretch=True)
        self.tree.column('binding', width=180)
        scroll = ttk.Scrollbar(treebox, command=self.tree.yview, style='Nexus.Vertical.TScrollbar')
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        self.tree.bind('<<TreeviewSelect>>', self._select_command)
        controls = tk.Frame(parent, bg=BG)
        controls.pack(fill='x', padx=8, pady=(7, 0))
        button(controls, '+ ADD CUSTOM COMMAND', self._add_custom_command, GOLD).pack(side='left')
        button(controls, 'DELETE SELECTED CUSTOM', self._delete_custom_command, RED).pack(side='left', padx=9)
        button(controls, 'DETECT JOYSTICK', self._open_joystick_detector, CYAN).pack(side='left', padx=4)
        lbl(controls, 'Custom commands are kept in your saved settings.', MUTED, 9).pack(side='left', padx=7)
        edit = tk.Frame(parent, bg=PANEL, padx=14, pady=10)
        edit.pack(fill='x', padx=8, pady=10)
        lbl(edit, 'Selected command', CYAN, 10, True).grid(row=0, column=0, sticky='w')
        self.cmd_name = tk.Entry(edit, textvariable=self.command_name_var, bg=PANEL2, fg=TEXT,
                                 insertbackground=TEXT, relief='flat', font=('Segoe UI', 11, 'bold'))
        self.cmd_name.grid(row=0, column=1, sticky='ew', padx=10)
        lbl(edit, 'Key or mouse binding').grid(row=1, column=0, sticky='w', pady=7)
        self.binding_field = tk.Entry(edit, bg=PANEL2, fg=TEXT,
                                      insertbackground=TEXT, relief='flat', width=29,
                                      font=('Consolas', 11))
        self.binding_field.grid(row=1, column=1, sticky='ew', padx=10)
        button(edit, 'CHOOSE INPUT', self._capture_key, CYAN).grid(row=1, column=2, padx=6)
        lbl(edit, 'Spoken phrases (comma-separated)').grid(row=2, column=0, sticky='w', pady=7)
        self.alias_field = tk.Entry(edit, bg=PANEL2, fg=TEXT, insertbackground=TEXT,
                                    relief='flat', font=('Segoe UI', 10))
        self.alias_field.grid(row=2, column=1, columnspan=2, sticky='ew', padx=10)
        self.custom_confirm_check = tk.Checkbutton(
            edit, text='Require spoken CONFIRM before running this command',
            variable=self.require_confirm_var, bg=PANEL, fg=TEXT,
            activebackground=PANEL, activeforeground=CYAN,
            selectcolor=PANEL2, highlightthickness=0)
        self.custom_confirm_check.grid(row=3, column=1, columnspan=2, sticky='w', padx=10)
        duration_row = tk.Frame(edit, bg=PANEL)
        duration_row.grid(row=4, column=1, columnspan=2, sticky='w', padx=10, pady=(3, 6))
        lbl(duration_row, 'Press duration (seconds):').pack(side='left')
        tk.Entry(duration_row, textvariable=self.press_duration_var, bg=PANEL2, fg=TEXT,
                 insertbackground=TEXT, relief='flat', width=8).pack(side='left', padx=10)
        lbl(duration_row, '0.09 tap  •  1.5 hold  •  max 5s',
            MUTED, 9).pack(side='left')
        repeat_row = tk.Frame(edit, bg=PANEL)
        repeat_row.grid(row=5, column=1, columnspan=2, sticky='w', padx=10, pady=5)
        self.repeat_check = tk.Checkbutton(repeat_row, text='Enable voice-controlled repeating',
            variable=self.repeat_enabled_var, bg=PANEL, fg=TEXT,
            activebackground=PANEL, activeforeground=CYAN, selectcolor=PANEL2,
            highlightthickness=0)
        self.repeat_check.pack(anchor='w')
        subrow = tk.Frame(repeat_row, bg=PANEL)
        subrow.pack(anchor='w', pady=(4, 0))
        lbl(subrow, 'Pause after each press (sec):', MUTED).pack(side='left')
        tk.Entry(subrow, textvariable=self.repeat_interval_var, bg=PANEL2, fg=TEXT,
                 insertbackground=TEXT, relief='flat', width=7).pack(side='left', padx=9)
        start_row = tk.Frame(repeat_row, bg=PANEL)
        start_row.pack(fill='x', anchor='w', pady=(7, 0))
        lbl(start_row, 'Start repeating when I say:', MUTED, 9).pack(side='left')
        tk.Entry(start_row, textvariable=self.repeat_start_var, bg=PANEL2, fg=TEXT,
                 insertbackground=TEXT, relief='flat', width=28).pack(side='left', padx=9)
        stop_row = tk.Frame(repeat_row, bg=PANEL)
        stop_row.pack(fill='x', anchor='w', pady=(5, 0))
        lbl(stop_row, 'Stop repeating when I say:', MUTED, 9).pack(side='left')
        tk.Entry(stop_row, textvariable=self.repeat_stop_var, bg=PANEL2, fg=TEXT,
                 insertbackground=TEXT, relief='flat', width=28).pack(side='left', padx=9)
        lbl(edit, 'Say “Serenity, scanner on” to start; “Serenity, scanner off” to stop.\n'
                  'The old “start repeating” and “stop repeating” phrases also work.',
            MUTED, 9).grid(row=6, column=0, columnspan=3, sticky='w', pady=(3, 1))
        action_row = tk.Frame(edit, bg=PANEL)
        action_row.grid(row=7, column=1, columnspan=2, sticky='w', padx=10, pady=5)
        button(action_row, 'SAVE THIS COMMAND', self._save_command, GOLD).pack(side='left')
        button(action_row, 'STOP ALL REPEATS', self._stop_all_repeats, RED).pack(side='left', padx=8)
        lbl(edit, 'Repeat defaults OFF; unsafe or confirmed commands cannot repeat.',
            MUTED, 9).grid(row=8, column=0, columnspan=3, sticky='w', pady=3)
        edit.columnconfigure(1, weight=1)
        trybar = tk.Frame(parent, bg=BG)
        trybar.pack(fill='x', padx=8, pady=(2, 12))
        lbl(trybar, 'Test recognition only (never sends game keys):', MUTED).pack(anchor='w', pady=(0, 5))
        test_controls = tk.Frame(trybar, bg=BG)
        test_controls.pack(fill='x')
        self.sim_text = tk.Entry(test_controls, bg=PANEL2, fg=TEXT, insertbackground=TEXT,
                                 relief='flat')
        self.sim_text.insert(0, 'serenity landing gear down')
        self.sim_text.pack(side='left', padx=(0, 8), fill='x', expand=True)
        button(test_controls, 'TEST PHRASE (PARSER)', self._test_parser_phrase).pack(side='right')

    def _test_parser_phrase(self):
        """Never send an input when testing a typed phrase."""
        probe = CommandRouter(self.config_data).handle(self.sim_text.get())
        self.log('PARSER TEST (NO KEYS): ' + str(probe))

    def _build_settings(self, parent):
        frame = tk.Frame(parent, bg=PANEL, padx=20, pady=18)
        frame.pack(fill='both', expand=True, padx=8, pady=12)
        lbl(frame, 'MICROPHONE & LOCAL SPEECH', CYAN, 13, True).pack(anchor='w')
        wrow = tk.Frame(frame, bg=PANEL)
        wrow.pack(fill='x', pady=(10, 2))
        lbl(wrow, 'Wake phrase:').pack(side='left')
        self.wake_field = tk.Entry(wrow, bg=PANEL2, fg=TEXT, insertbackground=TEXT,
                                   relief='flat', width=22)
        self.wake_field.insert(0, self.config_data.get('wake_word', 'serenity'))
        self.wake_field.pack(side='left', padx=12)
        lbl(wrow, '(Cortana supported in Command focus; restart listening after changing)', MUTED, 9).pack(side='left')
        lbl(frame, 'Input device (Fifine or any working microphone):', MUTED).pack(anchor='w', pady=(14, 4))
        microw = tk.Frame(frame, bg=PANEL)
        microw.pack(fill='x')
        self.mic_var = tk.StringVar()
        self.mic_select = ttk.Combobox(microw, textvariable=self.mic_var, state='readonly')
        self.mic_select.pack(side='left', fill='x', expand=True)
        button(microw, 'REFRESH', self._refresh_mics).pack(side='left', padx=9)
        button(microw, 'TEST MIC', self._test_mic).pack(side='left', padx=4)
        lbl(frame, 'Offline model:', MUTED).pack(anchor='w', pady=(12, 4))
        self.model_var = tk.StringVar(value=self.config_data.get('model_path') or str(model_folder()))
        modelrow = tk.Frame(frame, bg=PANEL)
        modelrow.pack(fill='x')
        tk.Entry(modelrow, textvariable=self.model_var, bg=PANEL2, fg=TEXT,
                 insertbackground=TEXT, relief='flat').pack(side='left', fill='x', expand=True)
        button(modelrow, 'BROWSE', self._browse_model).pack(side='left', padx=8)
        button(frame, 'DOWNLOAD OFFLINE ENGLISH MODEL (~40 MB, once)',
               self._download_model, GOLD).pack(anchor='w', pady=12)
        lbl(frame, 'After the one-time download, command recognition runs locally without internet.',
            MUTED, 9).pack(anchor='w')
        lbl(frame, 'SAFETY & STATUS', CYAN, 13, True).pack(anchor='w', pady=(22, 8))
        self._check(frame, 'TEST MODE — recognize and log, but do NOT send game keys', self.test_var)
        lbl(frame, 'To send commands to Star Citizen, UNCHECK TEST MODE and click SAVE ALL SETTINGS.',
            GOLD, 10, True).pack(anchor='w', pady=(2, 8))
        self._check(frame, 'Only send game keys while Star Citizen is the foreground window', self.game_var)
        self._check(frame, 'Play a short activation tone when the wake phrase is heard', self.chime_var)
        self._check(frame, 'Command execution tone (successful input)', self.execution_tone_var)
        crow = tk.Frame(frame, bg=PANEL)
        crow.pack(anchor='w', fill='x', pady=3)
        lbl(crow, 'Minimum wake confidence').pack(side='left')
        tk.Scale(crow, from_=30, to=95, orient='horizontal', variable=self.confidence_var,
                 bg=PANEL, fg=TEXT, highlightthickness=0, troughcolor=PANEL2,
                 length=200).pack(side='left', padx=14)
        lbl(crow, 'Lower = more responsive; higher = fewer false wakes', MUTED, 9).pack(side='left')
        method_row = tk.Frame(frame, bg=PANEL)
        method_row.pack(anchor='w', fill='x', pady=(10, 4))
        lbl(method_row, 'Windows key output:').pack(side='left')
        method_select = ttk.Combobox(method_row, textvariable=self.keyboard_method_var,
                                     values=('scancode', 'virtual'), state='readonly', width=15)
        method_select.pack(side='left', padx=10)
        lbl(method_row, 'Scancode recommended for games; virtual = legacy compatibility.',
            MUTED, 9).pack(side='left')
        button(frame, 'TEST WINDOWS KEY OUTPUT (SAFE APP TEST)', self._test_key_output, CYAN).pack(
            anchor='w', pady=(8, 0))
        lbl(frame, 'This sends a harmless G to Companion itself, not to the game. It tests Windows key injection.',
            MUTED, 9).pack(anchor='w', pady=(3, 7))
        lbl(frame, 'No spoken responses. Commands and confirmations appear in LIVE ACTIVITY.',
            MUTED, 9).pack(anchor='w', pady=(12, 4))
        door_overlay.add_settings(self, frame)
        button(frame, 'SAVE ALL SETTINGS', self._save_options, GOLD).pack(anchor='w', pady=12)

    def _sync_test_safety(self):
        if self.test_var.get():
            self.config_data['test_mode']=True
            if hasattr(self,'router'):self.router.reset()
            if hasattr(self,'sequences'):self.sequences.cancel()
            if hasattr(self,'holds'):self.holds.stop_all()
            if hasattr(self,'repeats'):self._stop_all_repeats(silent=True)
            if hasattr(self,'chain_pending'):self._clear_chain()
        self._refresh_key_status()

    def _refresh_key_status(self):
        count = sum(bool(str(x).strip()) for x in self.config_data['keybindings'].values())
        if self.calibrating:
            message = 'KEY OUTPUT LOCKED: MIC CALIBRATION (NO KEYS WILL BE SENT)'
        elif self.active_recognition_mode=='Speech test (no keys)' or self.active_engine in ('sherpa','whisper-es','whisper-auto'):
            message='KEY OUTPUT LOCKED: SPEECH PREVIEW (NO KEYS)'
        elif self.test_var.get():
            message = 'KEY OUTPUT LOCKED: TEST MODE ON (NO KEYS WILL BE SENT)'
        elif self.active_engine=='hybrid-hold-trial':
            message='LOCAL HOLD TRIAL: afterburner only; auto release after six seconds'
        elif self.active_engine=='hybrid-sequence-trial':
            message='LOCAL TRIAL: one engines-on / open-doors sequence; game focus required'
        elif self.active_engine=='hybrid-light-trial':
            message='LOCAL TRIAL: one lights-on keypress; Star Citizen focus required'
        elif count == 0:
            message = 'KEY OUTPUT READY, BUT NO KEYBINDS ARE ASSIGNED'
        elif self.game_var.get() or self.active_engine=='whisper-en':
            message = f'KEY OUTPUT ENABLED ({count} BINDS) — STAR CITIZEN MUST BE FOCUSED'
        else:
            message = f'KEY OUTPUT ENABLED ({count} BINDS) — ANY FOREGROUND WINDOW'
        self.key_status_var.set(message)

    def _test_key_output(self):
        # Probe SendInput in Companion itself; never sends into the game.
        popup = tk.Toplevel(self)
        popup.title('Windows key output self-test')
        popup.configure(bg=PANEL)
        popup.geometry('580x180')
        popup.transient(self)
        popup.grab_set()
        lbl(popup, 'Checking the Windows keyboard sender...', CYAN, 12, True).pack(
            padx=15, pady=(15, 8), anchor='w')
        lbl(popup, 'Expected: Companion types a single letter G into the box below.',
            MUTED).pack(anchor='w', padx=15)
        field = tk.Entry(popup, bg=PANEL2, fg=TEXT, insertbackground=TEXT,
                         font=('Consolas', 18), width=20)
        field.pack(anchor='w', padx=15, pady=10)
        result = lbl(popup, 'Testing in 0.7 seconds. Do not change window focus.', GOLD)
        result.pack(anchor='w', padx=15)
        field.focus_force()
        def send_sample():
            if not popup.winfo_exists():
                return
            try:
                field.focus_set()
                press_hotkey('G', method=self.keyboard_method_var.get())
            except Exception as exc:
                self.log(f'KEY OUTPUT SELF-TEST FAILED: {exc}')
                if popup.winfo_exists():
                    result.configure(text='FAILED: ' + str(exc)[:90], fg=RED)
                return
            self.after(220, check_sample)
        def check_sample():
            if not popup.winfo_exists():
                return
            if field.get().lower() == 'g':
                result.configure(text='PASS: Windows keyboard injection works in Companion.', fg=CYAN)
                self.log('KEY OUTPUT SELF-TEST PASSED: G reached Companion. Game still requires focus and matching binds.')
            else:
                result.configure(text='NO G RECEIVED. Check Windows focus / input permissions.', fg=RED)
                self.log('KEY OUTPUT SELF-TEST FAILED: Windows accepted input, but Companion did not receive G.')
        popup.after(700, send_sample)

    def _check(self, parent, label, var):
        tk.Checkbutton(parent, text=label, variable=var, bg=PANEL, fg=TEXT,
                       activebackground=PANEL, activeforeground=CYAN,
                       selectcolor=PANEL2, font=('Segoe UI', 10),
                       anchor='w', highlightthickness=0).pack(anchor='w', pady=4)

    def _refresh_commands(self):
        selected = self.selected_binding_id
        self.tree.delete(*self.tree.get_children())
        for cmd_id, name, _ in all_commands(self.config_data):
            binding = self.config_data['keybindings'].get(cmd_id, '')
            label = ('[CUSTOM] ' if custom_command(self.config_data, cmd_id) else '') + name
            self.tree.insert('', 'end', iid=cmd_id, values=(label, binding or 'Not assigned'))
        if selected not in self.tree.get_children():
            selected = COMMANDS[0][0]
            self.selected_binding_id = selected
        self.tree.selection_set(selected)
        self.tree.see(selected)
        self._select_command()

    def _select_command(self, event=None):
        selected = self.tree.selection()
        if not selected:
            return
        cmd_id = selected[0]
        self.selected_binding_id = cmd_id
        self.command_category_var.set(command_category(self.config_data,cmd_id))
        self.hold_enabled_var.set(can_hold(self.config_data,cmd_id))
        self.hold_stop_var.set(", ".join(hold_stops(self.config_data,cmd_id)))
        name = next(name for cid, name, _ in all_commands(self.config_data) if cid == cmd_id)
        custom = custom_command(self.config_data, cmd_id)
        self.command_name_var.set(name)
        self.cmd_name.config(state='normal' if custom else 'readonly')
        self.require_confirm_var.set(bool(custom.get('requires_confirmation', False)) if custom else False)
        self.custom_confirm_check.config(state='normal' if custom else 'disabled')
        self.binding_field.config(state='normal')
        self.binding_field.delete(0, 'end')
        self.binding_field.insert(0, self.config_data['keybindings'].get(cmd_id, ''))
        self.alias_field.delete(0, 'end')
        self.alias_field.insert(0, self.config_data['aliases'].get(cmd_id, ''))
        self.press_duration_var.set(str(duration_for(self.config_data, cmd_id)))
        self.repeat_enabled_var.set(can_repeat(self.config_data, cmd_id))
        self.repeat_interval_var.set(str(repeat_interval_for(self.config_data, cmd_id)))
        self.repeat_start_var.set(', '.join(repeat_control_phrases(self.config_data, cmd_id, 'start')))
        self.repeat_stop_var.set(', '.join(repeat_control_phrases(self.config_data, cmd_id, 'stop')))
        self.repeat_check.configure(state=('disabled' if cmd_id in ('engines_off','power_off') or
                                              (custom and custom.get('requires_confirmation')) else 'normal'))

    def _add_custom_command(self, prefill=None):
        popup = tk.Toplevel(self)
        popup.title('Add custom Star Citizen voice command')
        popup.configure(bg=PANEL)
        popup.geometry('670x350')
        popup.minsize(540, 310)
        popup.transient(self)
        popup.grab_set()
        lbl(popup, 'NEW CUSTOM FUNCTION', CYAN, 14, True).pack(anchor='w', padx=20, pady=(16, 4))
        lbl(popup, 'Create a voice command with a Star Citizen key or mouse button binding.',
            MUTED, 9).pack(anchor='w', padx=20)
        grid = tk.Frame(popup, bg=PANEL)
        grid.pack(fill='x', padx=20, pady=12)
        for row, prompt in enumerate(('Function name', 'Spoken phrases (separate with commas)', 'Key or mouse binding')):
            lbl(grid, prompt).grid(row=row, column=0, sticky='w', pady=9)
        name_field = tk.Entry(grid, bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief='flat',
                              font=('Segoe UI', 10))
        name_field.grid(row=0, column=1, sticky='ew', padx=12, pady=9)
        phrases_field = tk.Entry(grid, bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief='flat')
        phrases_field.grid(row=1, column=1, sticky='ew', padx=12, pady=9)
        binding_field = tk.Entry(grid, bg=PANEL2, fg=TEXT, insertbackground=TEXT, relief='flat')
        binding_field.grid(row=2, column=1, sticky='ew', padx=12, pady=9)
        if prefill:
            name_field.insert(0, str(prefill.get('name', '')))
            phrases_field.insert(0, str(prefill.get('phrases', '')))
            binding_field.insert(0, str(prefill.get('binding', '')))
        grid.columnconfigure(1, weight=1)
        confirm_var = tk.BooleanVar(value=False)
        tk.Checkbutton(popup, text='Require spoken “Confirm” before sending the key', variable=confirm_var,
                       bg=PANEL, fg=TEXT, selectcolor=PANEL2, activebackground=PANEL,
                       activeforeground=CYAN).pack(anchor='w', padx=19)
        lbl(popup, 'Example: Open MobiGlas | open mobiglas | F1; Engage Quantum | Mouse Left',
            MUTED, 9).pack(anchor='w', padx=20, pady=7)
        actions = tk.Frame(popup, bg=PANEL)
        actions.pack(anchor='e', padx=20, pady=6)
        def create():
            name = name_field.get().strip()
            phrases = phrases_field.get().strip()
            bind = binding_field.get().strip()
            try:
                if bind:
                    parse_action_binding(bind)
                cmd_id = add_custom_command(self.config_data, name, phrases, bind, confirm_var.get())
            except ValueError as exc:
                messagebox.showerror('Custom command', str(exc), parent=popup)
                return
            self.selected_binding_id = cmd_id
            category=getattr(self,'category_filter_var',None)
            self.config_data.setdefault('command_categories',{})[cmd_id]=category.get() if category and category.get() in CATEGORIES else 'Universal'
            if prefill:
                self.config_data.setdefault('press_durations', {})[cmd_id] = validate_press_duration(prefill.get('duration', 0.09))
            self._persist()
            self._refresh_commands()
            self._refresh_key_status()
            self.log(f'Added custom command: {name} -> {bind or "NO KEYBIND"}.')
            popup.destroy()
            self._restart_command_vocabulary()
        button(actions, 'CANCEL', popup.destroy, MUTED).pack(side='left', padx=5)
        button(actions, 'ADD COMMAND', create, GOLD).pack(side='left')
        popup.bind('<Return>', lambda event: create())
        name_field.focus_set()

    def _delete_custom_command(self):
        cmd_id = self.selected_binding_id
        custom = custom_command(self.config_data, cmd_id)
        if not custom:
            messagebox.showinfo('Custom commands', 'Built-in commands cannot be deleted. Select a [CUSTOM] command.', parent=self)
            return
        if not messagebox.askyesno('Delete custom command',
                                   f'Delete "{custom["name"]}" and all its spoken phrases and keybind?\n\n'
                                   'This cannot be undone.', parent=self):
            return
        name = custom['name']
        self._stop_all_repeats(silent=True)
        delete_custom_command(self.config_data, cmd_id)
        self.selected_binding_id = COMMANDS[0][0]
        self._persist()
        self._refresh_commands()
        self._refresh_key_status()
        self.log(f'Deleted custom command: {name}.')
        self._restart_command_vocabulary()

    def _restart_command_vocabulary(self):
        """Refresh Vosk's fixed grammar when aliases change, without manual restarts."""
        if self.calibrating:return
        if self.listener.thread and self.listener.thread.is_alive():
            self.log('Voice vocabulary changed; restarting listening automatically.')
            self._stop()
            self._await_listener_stop(0)

    def _await_listener_stop(self, count):
        if self.listener.thread and self.listener.thread.is_alive():
            if count < 60:
                self.after(150, lambda: self._await_listener_stop(count + 1))
            else:
                self.log('Microphone restart timed out. Please click START LISTENING.')
            return
        self._start()

    def _capture_key(self):
        popup = tk.Toplevel(self)
        popup.title('Choose keyboard key or mouse button')
        popup.configure(bg=PANEL)
        popup.geometry('535x290')
        popup.transient(self)
        popup.grab_set()
        lbl(popup, 'Press a key / shortcut, then release it. Esc cancels.', CYAN, 12, True).pack(
            padx=16, pady=(13, 4))
        lbl(popup, 'Tab and left/right Shift, Ctrl or Alt can be assigned alone.', MUTED).pack(padx=16)
        lbl(popup, 'Fn is a hardware key: choose F1-F12 directly below, no Fn press needed.',
            MUTED, 9).pack(padx=16, pady=(2, 6))
        # A dedicated focus target catches TAB before Tk changes widget focus.
        focus_entry = tk.Entry(popup, bg=PANEL2, fg=TEXT, insertbackground=TEXT,
                               font=('Segoe UI', 10), justify='center')
        focus_entry.insert(0, 'Click here, then press your shortcut')
        focus_entry.pack(fill='x', padx=30)
        pending_modifier = {'name': None, 'used': False}
        modifier_names = {'Shift_L': 'Left Shift', 'Shift_R': 'Right Shift',
                          'Control_L': 'Left Ctrl', 'Control_R': 'Right Ctrl',
                          'Alt_L': 'Left Alt', 'Alt_R': 'Right Alt'}
        def record(value):
            try:
                parse_action_binding(value)
                self.binding_field.delete(0, 'end')
                self.binding_field.insert(0, value)
                popup.destroy()
            except ValueError:
                messagebox.showwarning('Keybind', f'Unsupported: {value}\nEnter it manually instead.',
                                       parent=popup)
        choice_row = tk.Frame(popup, bg=PANEL)
        choice_row.pack(fill='x', padx=30, pady=(10, 4))
        lbl(choice_row, 'ASSIGN:', CYAN, 9, True).pack(side='left', padx=(0, 8))
        quick_input = tk.StringVar(value='F1')
        choices = ([f'F{n}' for n in range(1, 13)] +
                   ['Left Shift', 'Right Shift', 'Left Ctrl', 'Right Ctrl', 'Left Alt', 'Right Alt',
                    'Mouse Left', 'Mouse Right', 'Mouse Middle', 'Mouse X1', 'Mouse X2'])
        quick_select = ttk.Combobox(choice_row, state='readonly', values=choices,
                                    textvariable=quick_input, width=18)
        quick_select.pack(side='left', fill='x', expand=True, padx=(0, 8))
        button(choice_row, 'USE SELECTED', lambda: record(quick_input.get()), CYAN).pack(side='left')
        lbl(popup, 'Mouse commands only click when Star Citizen has focus.',
            MUTED, 9).pack(anchor='w', padx=30)

        def keypress(event):
            main = event.keysym
            if main in modifier_names:
                if pending_modifier['name'] is None:
                    pending_modifier['name'] = modifier_names[main]
                    pending_modifier['used'] = False
                return 'break'
            if main in ('Meta_L', 'Meta_R'):
                return 'break'
            pending_modifier['used'] = True
            if main == 'Escape':
                popup.destroy()
                return 'break'
            names = {'space': 'Space', 'Return': 'Enter', 'BackSpace': 'Backspace',
                     'Delete': 'Delete', 'Prior': 'PageUp', 'Next': 'PageDown',
                     'Up': 'Up', 'Down': 'Down', 'Left': 'Left', 'Right': 'Right',
                     'Tab': 'Tab', 'bracketleft': '[', 'bracketright': ']',
                     'backslash': 'Backslash', 'semicolon': 'Semicolon',
                     'apostrophe': 'Apostrophe', 'comma': 'Comma', 'period': 'Period',
                     'slash': 'Slash', 'minus': 'Minus', 'equal': 'Equals',
                     'grave': 'Backtick'}
            key = names.get(main, main.upper() if len(main) == 1 else main)
            parts = []
            if event.state & 0x0004:
                parts.append('Ctrl')
            if event.state & 0x0008 or event.state & 0x20000:
                parts.append('Alt')
            if event.state & 0x0001:
                parts.append('Shift')
            parts.append(key)
            value = '+'.join(parts)
            record(value)
            return 'break'
        def keyrelease(event):
            if event.keysym in modifier_names:
                released = modifier_names[event.keysym]
                if pending_modifier['name'] == released and not pending_modifier['used']:
                    record(released)
                pending_modifier['name'] = None
                return 'break'
            return 'break'
        focus_entry.bind('<KeyPress>', keypress)
        focus_entry.bind('<KeyRelease>', keyrelease)
        focus_entry.focus_force()

    def _open_joystick_detector(self):
        """Read-only physical joystick capture plus optional exported XML lookup."""
        popup = tk.Toplevel(self)
        popup.title('Detect physical joystick buttons (READ ONLY)')
        popup.configure(bg=PANEL)
        popup.geometry('810x490')
        popup.minsize(670, 410)
        popup.transient(self)
        popup.grab_set()
        lbl(popup, 'JOYSTICK BUTTON DETECTOR', CYAN, 14, True).pack(anchor='w', padx=16, pady=(14, 3))
        lbl(popup, 'Press any button or move the small POV hat switch. Detection never changes joystick mappings.',
            MUTED, 9).pack(anchor='w', padx=16)
        detector = JoystickScanner()
        status = tk.StringVar(value='Starting joystick detector…')
        detected = tk.StringVar(value='Press a button or move a POV hat on either joystick.')
        slot = tk.StringVar(value='1')
        current = {'device': None, 'button': None, 'hat': None, 'direction': None, 'poll': None, 'duration': 0.09}
        matched = []
        choices = tk.StringVar(value='')
        try:
            detector.start()
            devs = detector.labels()
            status.set('Detected: ' + (' | '.join(devs) if devs else 'NO JOYSTICKS. Connect sticks and reopen detector.'))
        except Exception as exc:
            status.set(f'Joystick reader unavailable: {exc}. Install pygame-ce through BUILD_WINDOWS.bat.')
        tk.Label(popup, textvariable=status, bg=PANEL, fg=GOLD, wraplength=770,
                 justify='left').pack(fill='x', padx=16, pady=(10, 4))
        tk.Label(popup, textvariable=detected, bg=PANEL2, fg=CYAN,
                 font=('Segoe UI', 11, 'bold'), anchor='w', padx=12, pady=12).pack(fill='x', padx=16, pady=7)
        r = tk.Frame(popup, bg=PANEL)
        r.pack(fill='x', padx=16, pady=7)
        lbl(r, 'Star Citizen joystick slot in your exported XML:', MUTED).pack(side='left')
        ttk.Combobox(r, textvariable=slot, values=('1','2','3','4','5','6'), state='readonly', width=5).pack(side='left', padx=9)
        lbl(r, '(May differ from Windows device order!)', MUTED, 9).pack(side='left')
        selector = tk.Frame(popup, bg=PANEL)
        selector.pack(fill='x', padx=16)
        lbl(selector, 'Matched Star Citizen action:', MUTED, 9).pack(side='left')
        chooser = ttk.Combobox(selector, textvariable=choices, values=(), state='readonly', width=56)
        chooser.pack(side='left', padx=8, fill='x', expand=True)
        findings = tk.Text(popup, bg='#08111f', fg=TEXT, height=9, wrap='word',
                           font=('Consolas', 10), state='disabled', relief='flat')
        findings.pack(fill='both', expand=True, padx=16, pady=7)
        def set_finding(s):
            findings.configure(state='normal')
            findings.delete('1.0', 'end')
            findings.insert('1.0', s)
            findings.configure(state='disabled')
        def show_matches(*_):
            matched.clear()
            chooser.configure(values=())
            choices.set('')
            if not current['button'] and not current['hat']:
                return
            if not self.profile_rows:
                set_finding('No Star Citizen XML imported yet.\n\nUse IMPORT EXPORTED XML below.\nThe detector knows which button you press, not its in-game function.')
                return
            if current['hat']:
                hits = matches_for_hat(self.profile_rows, int(slot.get()), current['hat'], current['direction'])
                lookup = f'js{slot.get()}_hat{current["hat"]}_{current["direction"]}'
            else:
                hits = matches_for_button(self.profile_rows, int(slot.get()), current['button'])
                lookup = f'js{slot.get()}_button{current["button"]}'
            if not hits:
                set_finding(f'No matching function in imported XML for {lookup}.\n\nTry the other SC joystick slot if your sticks are reversed.\nAlso verify your XML was exported after assigning this control.')
                return
            matched.extend(hits[:35])
            values = [f"{m['actionmap']} / {m['action']}" for m in matched]
            chooser.configure(values=values)
            if len(values) == 1:
                chooser.current(0)
            lines = [f'PROFILE: {self.profile_name}', f'MATCHING {lookup}:', '']
            for match in hits[:35]:
                marker = '  [HOLD ACTION - verify duration]' if 'hold' in match['action'].lower() else ''
                lines.append(f"{match['actionmap']} / {match['action']}{marker}")
                lines.append(f"    input = {match['input']}")
            lines.append('\nImportant: some buttons map to multiple actions depending on context or hold duration.')
            lines.append('Companion needs a keyboard shortcut assigned to that action in Star Citizen to execute it.')
            set_finding('\n'.join(lines))
        def import_xml():
            filename = filedialog.askopenfilename(parent=popup, title='Select exported Star Citizen controls XML',
                filetypes=[('Star Citizen XML', '*.xml'), ('All files', '*.*')])
            if not filename:
                return
            try:
                self.profile_rows = profile_bindings(filename)
                self.profile_name = Path(filename).name
                self.log(f'Loaded read-only Star Citizen mapping: {self.profile_name}, {len(self.profile_rows)} inputs.')
                show_matches()
            except Exception as exc:
                messagebox.showerror('XML import', str(exc), parent=popup)
        slot.trace_add('write', show_matches)
        def create_from_match():
            index = chooser.current()
            if index < 0 or index >= len(matched):
                messagebox.showinfo('Select an action',
                    'Import your Star Citizen controls XML, press a joystick button, and choose an action from the list.\n\n'
                    'One joystick button can be assigned to several different actions.', parent=popup)
                return
            action = matched[index]['action']
            pretty = action[2:] if action.startswith('v_') else action
            spoken = pretty.replace('_', ' ').strip()[:70]
            name = spoken.title()
            duration = min(5.0, max(0.09, current['duration'])) if current['duration'] > .35 else (1.5 if 'hold' in action.lower() else .09)
            close()
            self._add_custom_command({'name': name, 'phrases': spoken,
                                      'binding': '', 'duration': duration})
            self.log(f'Prepared custom voice command for SC action {action}. A secondary keyboard shortcut is required.')
        actions = tk.Frame(popup, bg=PANEL)
        actions.pack(fill='x', padx=16, pady=(0, 12))
        button(actions, 'IMPORT EXPORTED XML (READ ONLY)', import_xml, GOLD).pack(side='left')
        button(actions, 'CREATE VOICE COMMAND FOR SELECTED ACTION', create_from_match, CYAN).pack(side='left', padx=8)
        button(actions, 'CLOSE', lambda: close()).pack(side='right')
        def poll():
            if not popup.winfo_exists():
                return
            try:
                for kind, device, name, control, seconds in detector.poll():
                    if kind == 'down':
                        current.update(button=control, hat=None, direction=None, device=device, duration=.09)
                        detected.set(f'Windows device #{device} ({name})  -  Button {control} DOWN')
                        show_matches()
                    elif kind == 'up' and current['device'] == device and current['button'] == control:
                        current['duration'] = seconds
                        detected.set(f'Windows device #{device} ({name})  -  Button {control}; held {seconds:.2f} seconds')
                    elif kind == 'hat_down':
                        hat, direction = control
                        current.update(button=None, hat=hat, direction=direction, device=device, duration=.09)
                        detected.set(f'Windows device #{device} ({name})  -  POV Hat {hat}: {direction.upper()}')
                        show_matches()
                    elif kind == 'hat_up' and current['device'] == device and (current['hat'], current['direction']) == control:
                        current['duration'] = seconds
                        detected.set(f'Windows device #{device} ({name})  -  POV Hat {control[0]}: {control[1].upper()}; held {seconds:.2f} seconds')
            except Exception as exc:
                status.set(f'Joystick capture error: {exc}')
            current['poll'] = popup.after(50, poll)
        def close():
            if current['poll']:
                popup.after_cancel(current['poll'])
            detector.stop()
            popup.destroy()
        popup.protocol('WM_DELETE_WINDOW', close)
        if detector.pg is not None:
            poll()
        else:
            set_finding('Unable to initialize joystick detector. Confirm the sticks are connected and pygame-ce is installed.')

    def _save_command(self):
        cmd_id = self.selected_binding_id
        if is_sequence(self.config_data,cmd_id):
            open_editor(self,cmd_id)
            return
        if cmd_id not in self.tree.get_children():
            self.log('Select a visible command before saving.')
            return
        custom = custom_command(self.config_data, cmd_id)
        value = self.binding_field.get().strip()
        if value:
            try:
                parse_action_binding(value)
            except ValueError as exc:
                messagebox.showerror('Keybind', str(exc), parent=self)
                return
        aliases = self.alias_field.get().strip()
        try:
            validate_aliases(self.config_data, cmd_id, aliases)
            if custom:
                name = self.command_name_var.get().strip()
                if not name or len(name) > 70:
                    raise ValueError('Enter a command name up to 70 characters.')
        except ValueError as exc:
            messagebox.showerror('Voice command', str(exc), parent=self)
            return
        try:
            duration = validate_press_duration(self.press_duration_var.get())
        except (ValueError, TypeError) as exc:
            messagebox.showerror('Press duration', str(exc), parent=self)
            return
        try:
            repeat_interval = validate_repeat_interval(self.repeat_interval_var.get())
            if self.repeat_enabled_var.get() and (cmd_id in ('engines_off','power_off') or
                  (custom and bool(self.require_confirm_var.get()))):
                raise ValueError('Repeating is disabled for dangerous or confirmation-required actions.')
            start_alias = self.repeat_start_var.get().strip()
            stop_alias = self.repeat_stop_var.get().strip()
            if self.repeat_enabled_var.get():
                validate_repeat_control_aliases(self.config_data, cmd_id, start_alias, stop_alias)
        except (TypeError, ValueError) as exc:
            messagebox.showerror('Repeat interval', str(exc), parent=self)
            return
        try:
            if self.hold_enabled_var.get():
                validate_hold(self.config_data,cmd_id,value,aliases,self.hold_stop_var.get(),
                              bool(self.require_confirm_var.get()),bool(self.repeat_enabled_var.get()))
        except ValueError as exc:
            messagebox.showerror('Continuous hold',str(exc),parent=self)
            return
        self.holds.stop_all()
        self.config_data.setdefault('hold_enabled',{})[cmd_id]=bool(self.hold_enabled_var.get())
        self.config_data.setdefault('hold_stop_aliases',{})[cmd_id]=self.hold_stop_var.get().strip()
        self.repeats.stop(cmd_id)
        self.config_data.setdefault('repeat_intervals', {})[cmd_id] = repeat_interval
        self.config_data.setdefault('repeat_enabled', {})[cmd_id] = bool(self.repeat_enabled_var.get())
        self.config_data.setdefault('repeat_start_aliases', {})[cmd_id] = start_alias
        self.config_data.setdefault('repeat_stop_aliases', {})[cmd_id] = stop_alias
        self.config_data['keybindings'][cmd_id] = value
        self.config_data.setdefault('press_durations', {})[cmd_id] = duration
        self.config_data['aliases'][cmd_id] = aliases
        self.config_data.setdefault('command_categories',{})[cmd_id]=self.command_category_var.get()
        if custom:
            custom['name'] = name
            custom['requires_confirmation'] = bool(self.require_confirm_var.get())
        if not self._persist():return False
        self._refresh_commands()
        self._refresh_key_status()
        self.log(f'Saved command: {cmd_id}.' +
                 (f' Say "Serenity, {start_alias}" to start repeats; '
                  f'"Serenity, {stop_alias}" to stop.' if self.repeat_enabled_var.get() else ''))
        self._restart_command_vocabulary()
        return True

    def _save_options(self):
        self._clear_chain()
        self.sequences.cancel()
        self.holds.stop_all()
        self.config_data['dynamic_chaining']=bool(self.dynamic_chain_var.get())
        self.config_data['speech_engine']=self.engine_var.get()
        self.config_data['mic_gain_db']=round(float(self.mic_gain_var.get()),1)
        self.config_data['speech_pause_tolerance']=round(float(self.speech_pause_var.get()),2)
        self.config_data['chain_action_delay']=round(float(self.chain_delay_var.get()),2)
        self.config_data['test_mode'] = bool(self.test_var.get())
        self.config_data['game_only'] = bool(self.game_var.get()) or self.engine_var.get()=='whisper-en'
        self.config_data['keyboard_method'] = self.keyboard_method_var.get()
        self.config_data['wake_confidence'] = int(self.confidence_var.get())
        self.config_data['wake_chime'] = bool(self.chime_var.get())
        self.config_data['command_execution_tone'] = bool(self.execution_tone_var.get())
        self.config_data['activation_volume']=int(self.activation_volume_var.get())
        wake = self.wake_field.get().strip().lower()
        if not wake or not wake.replace(' ', '').isalpha() or len(wake) > 30:
            messagebox.showerror('Wake phrase', 'Use a short phrase containing only letters and spaces.', parent=self)
            return False
        from whisper_live_gate import validate_wake_aliases
        if hasattr(self,'wake_alias_field'):
            try:alternates=validate_wake_aliases(self.config_data,wake,self.wake_alias_field.get())
            except ValueError as exc:
                messagebox.showerror('Wake aliases',str(exc),parent=self);return False
            self.config_data['wake_aliases']=alternates
        self.config_data['wake_word'] = wake
        self.config_data['mic_device_name'] = self.mic_var.get()
        self.config_data['model_path'] = self.model_var.get().strip()
        if hasattr(self, 'door_overlay_vars'):
            self.config_data['door_overlay'] = door_overlay.options({k:v.get() for k,v in self.door_overlay_vars.items()})
        if not self._persist():return False
        if hasattr(self,'refresh_hybrid_hint'):self.refresh_hybrid_hint()
        # Update both indicators only after the wake phrase is successfully saved.
        if hasattr(self,'wake_label'):
            self.wake_label.set('LISTENING FOR  '+wake.upper())
        if hasattr(self,'wake_footer_var'):
            self.wake_footer_var.set('WAKE PHRASE: '+wake.upper())
        self._refresh_key_status()
        self.log('Settings saved. '+('TEST MODE IS ON: NO KEYS WILL BE SENT.' if self.test_var.get() else
                                    'Live key output is enabled. Restart listening if you changed the microphone.'))
        return True

    def _persist(self):
        try:
            save_config(self.config_data)
            return True
        except Exception as exc:
            messagebox.showerror('Unable to save', str(exc), parent=self)
            return False

    def _refresh_mics(self):
        try:
            import sounddevice as sd
            self.mic_items = {'Default microphone': None}
            for idx, device in enumerate(sd.query_devices()):
                if device['max_input_channels']:
                    label = f"#{idx} {device['name']}"
                    self.mic_items[label] = idx
            self.mic_select['values'] = list(self.mic_items)
            previous = self.config_data.get('mic_device_name', '')
            self.mic_var.set(previous if previous in self.mic_items else 'Default microphone')
        except Exception as exc:
            self.mic_items = {'Default microphone': None}
            self.mic_select['values'] = list(self.mic_items)
            self.mic_var.set('Default microphone')
            self.log(f'Microphone listing unavailable: {exc}')

    def _test_mic(self):
        if self.listener.thread and self.listener.thread.is_alive():
            self.log('Mute listening before testing the microphone.')
            messagebox.showinfo('Microphone test', 'Mute the microphone listener first, then press TEST MIC.', parent=self)
            return
        name = self.mic_var.get()
        device = self.mic_items.get(name)
        self.log(f'Testing microphone input: {name}…')
        def job():
            try:
                from voice_engine import test_microphone
                info = test_microphone(device)
                self.events.put(('mic_test_ok', info))
            except Exception as exc:
                self.events.put(('mic_test_error', str(exc)))
        threading.Thread(target=job, name='serenity-mic-test', daemon=True).start()

    def _browse_model(self):
        path = filedialog.askdirectory(title='Select unpacked Vosk model folder', parent=self)
        if path:
            self.model_var.set(path)

    def _download_model(self, auto_start=False):
        dest = model_folder()
        if (dest / 'am' / 'final.mdl').exists():
            self.model_var.set(str(dest))
            self.log('Offline model found; ready to start listening.')
            if auto_start:
                self._start()
            else:
                messagebox.showinfo('Offline model', 'The speech model is already installed.', parent=self)
            return
        if not messagebox.askyesno('Install speech recognition',
                                   'To recognize your commands offline, Serenity needs a one-time English language model download (~40 MB).\n\nDownload it now?', parent=self):
            self.log('Speech model download skipped. Listening cannot start without this model.')
            return
        self.start_after_download = bool(auto_start)
        self.status.set('DOWNLOADING MODEL')
        self.last_heard.set('Installing offline speech recognition. Internet needed once.')
        self.log('Downloading offline English model from official Vosk site…')
        def job():
            root = dest.parent
            archive = root / 'model_download.zip'
            unpack = root / 'download_temp'
            try:
                root.mkdir(parents=True, exist_ok=True)
                req = urllib.request.Request(MODEL_URL, headers={'User-Agent': 'SerenityCompanion/0.1'})
                with urllib.request.urlopen(req, timeout=90) as src, archive.open('wb') as sink:
                    shutil.copyfileobj(src, sink)
                if unpack.exists():
                    shutil.rmtree(unpack)
                unpack.mkdir()
                with zipfile.ZipFile(archive) as z:
                    for info in z.infolist():
                        path = Path(info.filename)
                        if path.is_absolute() or '..' in path.parts or not path.parts or path.parts[0] != dest.name:
                            raise ValueError('Unexpected model archive path; extraction stopped.')
                    z.extractall(unpack)
                source = unpack / dest.name
                if not (source / 'am' / 'final.mdl').exists():
                    raise ValueError('The downloaded model is incomplete.')
                if dest.exists():
                    shutil.rmtree(dest)
                shutil.move(str(source), str(dest))
                self.events.put(('model_ready', str(dest)))
            except Exception as exc:
                self.events.put(('model_error', str(exc)))
            finally:
                archive.unlink(missing_ok=True)
                if unpack.exists():
                    shutil.rmtree(unpack, ignore_errors=True)
        threading.Thread(target=job, name='model-download', daemon=True).start()

    def _start(self):
        self.listener.wake_gate_state=(0,0.);self._gate_clear_at=0.
        self._fast_wake_id=None;self._last_heard_sid=0
        self._preview_confirm_until=0.
        self._preview_wake_reset()
        if self.calibrating:
            self.log('Stop microphone calibration before starting recognition.')
            return
        if not self._save_options():
            return
        if self.listener.thread and self.listener.thread.is_alive():
            self.log('Already starting/listening; use MUTE MICROPHONE first to restart.')
            return
        if self.engine_var.get() in ('hybrid-preview','hybrid-light-trial','hybrid-sequence-trial','hybrid-hold-trial','hybrid'):
            import hybrid_speech_test as hybrid
            from hybrid_handoff import Handoff
            self.active_engine=self.engine_var.get()
            trial=self.active_engine in ('hybrid-light-trial','hybrid-sequence-trial','hybrid-hold-trial')
            self.active_recognition_mode='Command focus' if (trial or self.active_engine=='hybrid') and not self.test_var.get() else 'Speech test (no keys)'
            self.hybrid_trial_used=False
            self.hybrid_consumed=-1
            self.hybrid_held_id=None
            self.hybrid_shutdown_binding=None
            self.hybrid_chain_confirmation=None
            self.listener.hybrid_confirm_active=False
            self.hybrid_trial_until=time.monotonic()+90.0 if trial else 0.0
            self.router.reset()
            self._stop_all_repeats(silent=True)
            self.holds.stop_all()
            self.sequences.cancel()
            self._clear_chain()
            self.chain_active=False
            self._refresh_key_status()
            self.status.set('STARTING')
            self.mic_level.set(0)
            self.mic_level_text.set('OPENING MIC')
            self.last_heard.set('Starting one-shot local trial' if trial else 'Starting Hybrid Voice Command')
            self.engine_select.configure(state='disabled')
            self.recognition_select.configure(state='disabled')
            if self.active_engine=='hybrid-hold-trial':self.log('HYBRID HOLD TRIAL: only afterburner, once per start; six-second cap; mute or focus loss releases.')
            elif self.active_engine=='hybrid-sequence-trial':self.log('HYBRID LOCAL TRIAL: only engines on then open doors; one run, focus required for both steps.')
            elif trial:self.log('HYBRID LOCAL TRIAL: one lights-on keypress maximum. Sequences, holds, and other commands cannot send keys.')
            elif self.active_engine=='hybrid':self.log('HYBRID: fixed commands use Vosk; explicitly cued sequences use Whisper. Route plotting is not part of Hybrid.')
            else:self.log('HYBRID PREVIEW ONLY: Vosk fixed commands; say the wake phrase followed by sequence to use Whisper. No game input.')
            session=hybrid.start_test(self.listener,self.config_data,self.mic_items.get(self.mic_var.get()),self.mic_gain_var.get(),continuous=self.active_engine=='hybrid')
            self.hybrid_handoff=Handoff(session,hybrid.short_result,hybrid.chain_result,hybrid.split,
                                       self._hybrid_single_test,self._execute_chain)
            return
        if self.engine_var.get()=='sherpa' or self.engine_var.get().startswith('whisper-'):
            self.active_engine=self.engine_var.get()
            self.active_recognition_mode=self.recognition_mode.get() if self.active_engine=='whisper-en' else 'Speech test (no keys)'
            if self.active_engine=='whisper-en' and self.active_recognition_mode!='Speech test (no keys)':
                self.game_var.set(True);self.config_data['game_only']=True;self._persist()
            self.router.reset();self._stop_all_repeats(silent=True);self._clear_chain()
            self.chain_active=bool(self.dynamic_chain_var.get())
            self._refresh_key_status()
            self.status.set('STARTING')
            self.last_heard.set('Starting '+self.active_engine+' / '+self.active_recognition_mode)
            self.speech_confidence_text.set('Confidence: not supplied by Whisper' if self.active_engine.startswith('whisper-') else 'Confidence: -- (preview)')
            self.recognition_select.configure(state='disabled')
            self.engine_select.configure(state='disabled')
            hotwords=list(dict.fromkeys([self.config_data['wake_word'].upper(),'MOBIGLAS','QUANTUM DRIVE','LANDING GEAR','COUNTERMEASURES']))
            if self.active_engine.startswith('whisper-'):
                from whisper_live_gate import wake_names
                self.listener.start_whisper(self.mic_items.get(self.mic_var.get()),self.speech_pause_var.get(),self.mic_gain_var.get(),self.active_engine.split('-',1)[1],wake_names(self.config_data))
                self.log('WHISPER: CPU, local speech; '+('no game keys' if self.active_recognition_mode=='Speech test (no keys)' or self.test_var.get() else 'strict command matching; Star Citizen focus required.'))
            else:
                self.listener.start_sherpa(self.mic_items.get(self.mic_var.get()),self.speech_pause_var.get(),self.mic_gain_var.get(),hotwords)
                self.log('SHERPA PREVIEW: offline streaming with vocabulary bias; no game inputs.')
            return
        self.active_engine='vosk'
        self._refresh_key_status()
        self.engine_select.configure(state='disabled')
        model_path = Path(self.model_var.get().strip()).expanduser()
        if not (model_path / 'am' / 'final.mdl').exists():
            standard_model = model_folder()
            if (standard_model / 'am' / 'final.mdl').exists():
                model_path = standard_model
                self.model_var.set(str(model_path))
                self.config_data['model_path'] = str(model_path)
                self._persist()
                self.log('Found the installed offline model; restored its path automatically.')
            else:
                self.status.set('MODEL MISSING')
                self.last_heard.set('Speech recognition needs a one-time English model download.')
                self.log('Start blocked: English model not installed. Offering one-time download.')
                self._download_model(auto_start=True)
                return
        self.router.reset()
        self.status.set('STARTING')
        self.last_heard.set('Initializing microphone. Watch LIVE ACTIVITY for details.')
        device = self.mic_items.get(self.mic_var.get())
        self.active_recognition_mode = self.recognition_mode.get()
        self._stop_all_repeats(silent=True)
        if hasattr(self, 'recognition_select'):
            self.recognition_select.configure(state='disabled')
        self.speech_confidence_text.set('Confidence: --')
        phrases = command_grammar(self.config_data) if self.active_recognition_mode == 'Command focus' else None
        self.chain_active=bool(self.dynamic_chain_var.get())
        if self.chain_active:
            # Full model vocabulary permits spontaneous phrasing; strict full-coverage parsing follows.
            phrases=None
            self.log('NATURAL CHAINING: open vocabulary, '+str(self.speech_pause_var.get())+'s speech pause.')
        self.listener.start(str(model_path),device,phrases,self.speech_pause_var.get() if self.chain_active else None, self.mic_gain_var.get())
        self.log(f'MIC INPUT GAIN: +{self.mic_gain_var.get():g} dB (local recognition only).')
        self.log('RECOGNITION MODE: ' + self.active_recognition_mode)
        if self.active_recognition_mode == 'Speech test (no keys)':
            self.log('SPEECH TEST: transcription only; all spoken actions blocked.')
        self.log(f'Opening microphone: {self.mic_var.get()} | model: {model_path.name}')

    def _reset_meter(self):
        self.meter_peak.set(-90);self.meter_hold.set(-90);self.meter_clip.set(False)
        self._peak_until=0.;self._clip_until=0.

    def _toggle_calibration(self):
        if self.calibrating:
            self._stop()
            return
        # Explicitly require a stopped listener; never reuse its queued speech.
        if self.listener.thread and self.listener.thread.is_alive():
            self.log('Mute listening first, then start calibration.')
            self.calibration_text.set('Mute first / retry')
            return
        self._stop_all_repeats(silent=True)
        self._clear_chain()
        self.router.reset()
        self.chain_active=False
        if not self.key_output_lock.acquire(blocking=False):
            self.log('Wait for the current key release, then retry calibration.')
            return
        self.key_output_lock.release()
        self._reset_meter()
        self.calibrating=True
        self._refresh_key_status()
        self.calibration_text.set('Stop calibration')
        self.status.set('CALIBRATING')
        self.last_heard.set('Microphone calibration only / no game commands')
        if not self.listener.start_calibration(self.mic_items.get(self.mic_var.get()),self.mic_gain_var.get()):
            self.calibrating=False
            self.calibration_text.set('Start calibration')
            self.status.set('MUTED')
            self._refresh_key_status()
        else:self.log('MIC CALIBRATION: local level measurement only; no recognition or game input.')

    def _stop(self):
        self.listener.wake_gate_state=(0,0.);self._gate_clear_at=0.
        self._fast_wake_id=None;self._last_heard_sid=0
        self._preview_confirm_until=0.
        self._preview_wake_reset()
        self.listener.stop()
        self.calibrating=False
        self._refresh_key_status()
        self.calibration_text.set('Start calibration')
        self._reset_meter()
        self._clear_chain()
        self.chain_active=False
        self._stop_all_repeats(silent=True)
        self.listener.stop()
        self.router.reset()
        self.status.set('MUTED')
        self.mic_level.set(0)
        self.mic_level_text.set('MIC MUTED')
        self.log('Microphone mute requested.')

    def _play_activation(self):
        try:
            import pygame
            volume=max(0,min(100,int(self.activation_volume_var.get())))/100
            if volume<=0:return
            if not pygame.mixer.get_init():pygame.mixer.init()
            tone=Path(__file__).resolve().parent/'assets'/'interface_sfx'/'activation.wav'
            cached=getattr(self,'_activation_sound',None)
            if cached is None:
                cached=pygame.mixer.Sound(str(tone))
                self._activation_sound=cached
            cached.set_volume(volume)
            cached.play()
        except Exception as exc:
            self.log('Activation sound unavailable: '+str(exc))

    def _play_execution_tone(self):
        # Independent sound and cache; retain the shared acknowledgment volume.
        if not self.config_data.get('command_execution_tone', False):return
        try:
            import pygame
            volume=max(0,min(100,int(self.activation_volume_var.get())))/100
            if volume<=0:return
            if not pygame.mixer.get_init():pygame.mixer.init()
            tone=Path(__file__).resolve().parent/'assets'/'interface_sfx'/'confirmation_accepted.wav'
            cached=getattr(self,'_execution_sound',None)
            if cached is None:
                cached=pygame.mixer.Sound(str(tone))
                self._execution_sound=cached
            cached.set_volume(volume)
            channel=cached.play()
            if channel is None:
                import winsound
                winsound.PlaySound(str(tone),winsound.SND_FILENAME|winsound.SND_ASYNC|winsound.SND_NODEFAULT)
            if self.active_engine=='hybrid':self.log('HYBRID: execution tone queued.')
        except Exception as exc:
            self.log('Execution sound unavailable: '+str(exc))

    def _preview_wake_reset(self):
        self._preview_wake_until=0.
        if hasattr(self,'wake_label'):
            self.wake_label.set('LISTENING FOR  '+self.config_data.get('wake_word','serenity').upper())

    def _show_wake_result(self,text):
        self._preview_wake_until=0.
        if not hasattr(self,'wake_label'):return
        self.wake_label.set(text)
        self.after(1800,lambda:self._preview_wake_reset() if self.wake_label.get()==text else None)

    def _preview_wake_tick(self,deadline):
        if getattr(self,'_preview_wake_until',0.)!=deadline:return
        if self.listener.stop_event.is_set() or time.monotonic()>=deadline:
            if self.active_engine=='whisper-en' and self.router.wake_until==deadline and not self.router.pending_confirm:self.router.wake_until=0.
            self._preview_wake_reset()
            return
        if hasattr(self,'wake_label'):
            self.wake_label.set('AWAITING COMMAND  |  '+str(max(1,int(deadline-time.monotonic()+.999)))+'s')
        self.after(200,lambda:self._preview_wake_tick(deadline))

    def _play_preview_confirmation(self):
        try:
            import winsound
            tone=config_path().parent/'interface_sfx'/'confirmation.wav'
            if not tone.is_file():
                tone=Path(__file__).resolve().parent/'assets'/'interface_sfx'/'confirmation.wav'
            winsound.PlaySound(str(tone),winsound.SND_FILENAME|winsound.SND_ASYNC|winsound.SND_NODEFAULT)
        except (OSError,RuntimeError) as exc:
            self.log('Confirmation tone unavailable: '+str(exc))

    def _fast_wake_hit(self,sid):
        if self.listener.stop_event.is_set() or not self.active_engine.startswith('whisper-'):return
        if sid<=getattr(self,'_last_heard_sid',0) or sid==getattr(self,'_fast_wake_id',None):return
        if time.monotonic()<getattr(self,'_preview_confirm_until',0.) or self.router.pending_confirm or self.chain_pending:return
        if time.monotonic()<getattr(self,'_preview_wake_until',0.):return
        self._fast_wake_id=sid
        if hasattr(self,'wake_label'):
            self.wake_label.set('VERIFYING WAKE PHRASE...')
        self.log('FAST WAKE: checking phrase; command window not open yet.')
        def expire_candidate():
            if getattr(self,'_fast_wake_id',None)==sid:
                self._fast_wake_id=None
                if not getattr(self,'_preview_wake_until',0.):self._preview_wake_reset()
        self.after(12000,expire_candidate)

    def _play_confirmation_accepted(self):
        try:
            import winsound
            tone=Path(__file__).resolve().parent/'assets'/'interface_sfx'/'confirmation_accepted.wav'
            winsound.PlaySound(str(tone),winsound.SND_FILENAME|winsound.SND_ASYNC|winsound.SND_NODEFAULT)
        except (OSError,RuntimeError) as exc:
            self.log('Confirmation acknowledgment unavailable: '+str(exc))

    def _preview_wake(self,phrase,segment_id=None):
        early=segment_id is not None and segment_id==getattr(self,'_fast_wake_id',None)
        if early:
            self._fast_wake_id=None
            if not getattr(self,'_preview_wake_until',0.):self._preview_wake_reset()
        body=chaining.wake_body(self.config_data,phrase)
        now=time.monotonic()
        text=normalize(phrase) if body is None else body
        if now<getattr(self,'_preview_confirm_until',0.):
            if text in ('confirm','confirm shutdown','confirm departure','yes confirm','cancel','never mind','abort'):
                self._preview_confirm_until=0.
                if text in ('confirm','confirm shutdown','confirm departure','yes confirm'):self._play_confirmation_accepted()
                self.log('CONFIRMATION PREVIEW: '+text+' | NO GAME KEYS')
                return
            if body is None:
                self.log('CONFIRMATION PREVIEW: awaiting confirm or cancel; no game keys.')
                return
        self._preview_confirm_until=0.
        if body=='':
            if self.chime_var.get():self._play_activation()
            if early:self.log('FAST WAKE verified by Whisper; command window open.')
            deadline=time.monotonic()+max(1.,min(30.,float(self.config_data.get('wake_window_seconds',7))))
            self._preview_wake_until=deadline
            self._preview_wake_tick(deadline)
            self.log('WAKE PREVIEW: awaiting command; no game keys.')
            return
        elif body is None and now<getattr(self,'_preview_wake_until',0.):
            body=normalize(phrase)
            if not body:return
            self._preview_wake_reset()
            self.log('WAKE PREVIEW: follow-up received: '+body+' | NO GAME KEYS')
        elif body is not None:
            self._preview_wake_reset()
        else:
            self._preview_wake_reset()
        if body:
            try:
                actions=chaining.parse(self.config_data,body)
                self.log('CHAIN PREVIEW: '+self._chain_names(actions))
                if any(action[0]=='confirm' for action in actions):
                    self._play_preview_confirmation()
                    self._preview_confirm_until=time.monotonic()+9.
                    self.log('CONFIRMATION PREVIEW: say confirm or cancel within nine seconds; no game keys.')
            except ValueError as exc:self.log('CHAIN PREVIEW: '+str(exc))

    def _heard(self, phrase, word_info=None, segment_id=None):
        if self.calibrating or self.listener.stop_event.is_set():
            return
        whisper_live=self.active_engine=='whisper-en' and self.active_recognition_mode!='Speech test (no keys)'
        early=False
        if whisper_live:
            if segment_id is None:return
            self._last_heard_sid=max(getattr(self,'_last_heard_sid',0),segment_id)
            early=segment_id==getattr(self,'_fast_wake_id',None)
            if early:
                self._fast_wake_id=None
                if not getattr(self,'_preview_wake_until',0.):self._preview_wake_reset()
            self.last_heard.set('Heard: '+phrase)
            self.log('HEARD  '+phrase)
            # Whisper has no calibrated per-word confidence. No fabricated scores:
            # require exact configured wake prefix, full alias coverage, existing confirmation.
            if not self.test_var.get() and not is_star_citizen_focused():
                self.router.reset();self._clear_chain();self._preview_wake_reset()
                if hasattr(self,'wake_label'):
                    self.wake_label.set('GAME NOT FOCUSED')
                    self.after(2500,lambda:self._preview_wake_reset() if self.wake_label.get()=='GAME NOT FOCUSED' else None)
                self.log('KEY BLOCKED: Star Citizen is not focused. Use Test Mode for desktop speech testing.');return
            from whisper_live_gate import verified_phrase
            routed_text=verified_phrase(self.config_data,phrase,fast_match=early)
            if routed_text is None:
                self.log('IGNORED: invalid or misplaced wake phrase.');return
            phrase=routed_text
            body=chaining.wake_body(self.config_data,phrase)
        shown = cortana_transcript(self.config_data, phrase) or phrase
        scores = [float(w.get('conf', 0)) for w in (word_info or [])]
        self.speech_confidence_text.set('Confidence: not supplied by Whisper' if self.active_engine.startswith('whisper-') else 'Confidence: -- (preview)' if self.active_engine=='sherpa' else (f'Confidence: {sum(scores)/len(scores)*100:.0f}%' if scores else 'Confidence: --'))
        if self.active_recognition_mode == 'Speech test (no keys)':
            self.last_heard.set('Heard: ' + shown)
            self.log('HEARD  ' + shown + ' | SPEECH TEST (NO KEYS)')
            if segment_id is not None:self._last_heard_sid=max(getattr(self,'_last_heard_sid',0),segment_id)
            if self.active_engine.startswith('whisper-'):
                from whisper_live_gate import verified_phrase
                phrase=verified_phrase(self.config_data,phrase,fast_match=segment_id is not None and segment_id==getattr(self,'_fast_wake_id',None))
                if phrase is None:
                    if segment_id==getattr(self,'_fast_wake_id',None):
                        self._fast_wake_id=None;self._preview_wake_reset()
                    return
            self._preview_wake(phrase,segment_id)
            return
        if '[unk]' in phrase:
            self.log('IGNORED: Unknown word in speech; no command executed.')
            return
        if not whisper_live and ((self.chain_active and not scores) or ((self.active_recognition_mode == 'Expanded commands' or self.chain_active) and scores and min(scores) < 0.60)):
            self.last_heard.set('Heard: ' + shown)
            self.log('IGNORED: Low word confidence in expanded mode: ' + phrase)
            return
        # A poor-confidence wake word cannot activate the listener. Typing in
        # TEST PHRASE intentionally bypasses confidence because it has no audio.
        wake = self.config_data.get('wake_word', 'serenity')
        if not whisper_live and not wake_audio_allowed(self.config_data, phrase, word_info or [], self.confidence_var.get() / 100):
            self.log('Wake word confidence too low or unknown speech; ignored: ' + phrase)
            return
        self.last_heard.set('Heard: ' + shown)
        self.log('HEARD  ' + shown)
        routed=phrase
        if self.chain_active:
            routed=self._interpret_chain(phrase)
            if routed is None:
                if whisper_live and not self.router.wake_until:
                    self._show_wake_result('AWAITING CONFIRMATION' if self.chain_pending else 'CHECK COMMAND LOG')
                return
        pending_confirmation=bool(self.router.pending_confirm)
        result = self.router.handle(routed)
        kind = result.get('kind')
        if whisper_live and kind!='wake':
            self.log('VOICE ROUTE: '+str(kind)+' | '+str(result.get('command','')))
            if kind in ('confirm','confirm_pending'):
                self._show_wake_result('AWAITING CONFIRMATION')
            elif kind in ('action','repeat_start','repeat_stop','repeat_stop_all','hold_start','hold_stop','hold_stop_all','sequence_cancel','cancel','mode'):
                self._show_wake_result('COMMAND RECOGNIZED')
            elif kind!='ignore':
                self._show_wake_result('COMMAND NOT ACCEPTED')
            elif getattr(self,'_preview_wake_until',0.) and self.router.wake_until<=time.monotonic():
                self._preview_wake_reset()
        if kind in ('ignore',):
            self.log(f'IGNORED: No active wake phrase. Say {wake.title()} followed by the command.')
            return
        if kind == 'sequence_cancel':
            self.sequences.cancel()
            self.log('SEQUENCE STOP REQUESTED')
            return
        if kind == 'hold_start':
            self._start_hold(result['command'])
            return
        if kind == 'hold_stop':
            if self.holds.stop(result['command']):
                self.events.put(('command_execution_tone',None))
            return
        if kind == 'hold_stop_all' or kind == 'cancel':
            self.sequences.cancel()
            self.holds.stop_all()
            if kind == 'hold_stop_all':return
        if kind == 'mode':
            self._set_command_mode(result['mode'])
            return
        if kind == 'repeat_stop_all':
            self._stop_all_repeats()
            return
        if kind == 'repeat_stop':
            self._stop_repeat(result['command'])
            return
        if kind == 'repeat_start':
            self._start_repeat(result['command'])
            return
        self.log(result.get('message', kind))
        if kind == 'wake' and (whisper_live or self.chime_var.get()):
            if self.chime_var.get():self._play_activation()
            if early:self.log('FAST WAKE verified by Whisper; command window open.')
            if whisper_live:
                self.router.wake_until=time.monotonic()+max(1.,min(30.,float(self.config_data.get('wake_window_seconds',7))))
                self._preview_wake_until=self.router.wake_until
                self._preview_wake_tick(self._preview_wake_until)
        if kind == 'confirm':
            # Play exactly once when entering the spoken confirmation window.
            # Do not play on repeated "confirm_pending" events or on execution.
            try:
                import winsound
                tone = config_path().parent / 'interface_sfx' / 'confirmation.wav'
                if not tone.is_file():
                    tone = Path(__file__).resolve().parent / 'assets' / 'interface_sfx' / 'confirmation.wav'
                winsound.PlaySound(
                    str(tone),
                    winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
                )
            except (OSError, RuntimeError) as exc:
                self.log('Confirmation tone unavailable: ' + str(exc))
        if kind == 'action':
            if pending_confirmation:self._dispatch(result['command'],result.get('phrase',''),confirmed=True)
            else:self._dispatch(result['command'], result.get('phrase',''))

    def _clear_chain(self):
        self.chain_pending=None
        self.chain_collecting=False
        self.chain_generation+=1
        self.chain_state.set('Ready')

    def _chain_names(self,plan):
        names={cid:name for cid,name,_ in all_commands(self.config_data)}
        return ' -> '.join(names.get(cid,cid)+(f' ({kind[7:]})' if kind.startswith('repeat_') else '') for kind,cid,_ in plan)

    def _interpret_chain(self,phrase):
        body=chaining.wake_body(self.config_data,phrase)
        text=normalize(phrase) if body is None else body
        cancels={'cancel','never mind','stop command','abort',*available_sequence_cancel(self.config_data),'stop all repeats','stop repeating everything',*available_hold_stop_all(self.config_data)}
        if text in cancels:
            self._clear_chain()
            self.sequences.cancel()
            return phrase
        if self.chain_pending is not None:
            plan,until=self.chain_pending
            if time.monotonic()>until:
                self._clear_chain();self.log('CHAIN CONFIRMATION EXPIRED. Repeat the whole request.');return None
            if text in ('confirm','yes confirm'):
                self.chain_pending=None
                self._execute_chain(plan,confirmed=True)
            else:self.log('CHAIN WAITING: say confirm or cancel.')
            return None
        # The original wake window and single-command confirmations remain authoritative.
        if self.router.pending_confirm or (body is None and time.monotonic()>self.router.wake_until):return phrase
        if not text:return phrase
        if self.sequences.active():
            self.log('CHAIN BLOCKED: Another sequence is active; say cancel sequence first.');return None
        # Preserve exact standalone stop/confirm and advanced control phrases.
        if text in cancels or text in ('confirm','confirm shutdown','confirm departure','yes confirm'):return phrase
        try:
            plan=chaining.parse(self.config_data,text)
        except ValueError as exc:
            # Old explicit repeat control syntax and exact legacy commands stay available,
            # but never fall back to a partial match of an unrecognized chain.
            if text.startswith(('start repeating ','stop repeating ')):
                suffix=text.split(' ',2)[2]
                if any(suffix in aliases_for(self.config_data,cid) for cid,_,_ in all_commands(self.config_data)):return phrase
            self.router.reset()
            self.log('CHAIN NOT RUN: '+str(exc))
            return None
        if len(plan)==1:
            _,_,alias=plan[0]
            # Raw confidence and wake checks already occurred above; the router
            # receives an exact configured alias, preserving its confirmation logic.
            return self.config_data.get('wake_word','serenity')+' '+alias if body is not None else alias
        self.router.reset()
        self._execute_chain(plan)
        return None

    def _execute_chain(self,plan,confirmed=False,trial_guard=None):
        if self.calibrating:return
        self.chain_pending=None
        cfg=self.config_data
        names={cid:name for cid,name,_ in all_commands(cfg)}
        steps=[]
        terminal=None
        try:
            if not 2<=len(plan)<=8:raise ValueError('Use two to eight commands.')
            delay=.4 if self.active_engine=='hybrid-sequence-trial' else float(self.chain_delay_var.get())
            if not .1<=delay<=2:raise ValueError('Invalid action delay.')
            for i,(kind,cid,alias) in enumerate(plan):
                if not command_enabled(cfg,cid):raise ValueError('Command unavailable.')
                if kind=='repeat_stop':
                    if not can_repeat(cfg,cid):raise ValueError('Repeat is not enabled.')
                    steps.append(dict(name='Stop '+names[cid],kind='repeat_stop',cid=cid,hold=0,delay=delay))
                    continue
                if kind in ('repeat_start','hold_start'):
                    if i!=len(plan)-1:raise ValueError('A repeating or held command must be last in a chain.')
                    if kind=='repeat_start' and not can_repeat(cfg,cid):raise ValueError('Repeat is not enabled.')
                    if kind=='hold_start' and not can_hold(cfg,cid):raise ValueError('Hold is not enabled.')
                    bind=cfg['keybindings'].get(cid,'').strip()
                    parse_action_binding(bind)
                    terminal=(kind,cid)
                    continue
                if kind not in ('action','confirm'):raise ValueError('Use stop controls as separate commands.')
                if is_sequence(cfg,cid):
                    sub=validate_sequence(cfg['sequences'][cid],parse_action_binding)
                    sub=[dict(x,alias='') for x in sub]
                    sub[-1]['delay']=delay
                    steps.extend(sub)
                else:
                    bind=cfg['keybindings'].get(cid,'').strip()
                    reason=input_block_reason(cid,bind,False,False,True)
                    if reason:raise ValueError(reason)
                    parse_action_binding(bind)
                    steps.append(dict(name=names[cid],binding=bind,hold=.09 if self.active_engine=='hybrid-sequence-trial' else duration_for(cfg,cid),delay=delay,alias=alias))
            if not steps or len(steps)>48 or sum(x['hold']+x['delay'] for x in steps)>120:
                raise ValueError('Chain exceeds the action or timing limit.')
        except (KeyError,ValueError,TypeError) as exc:
            self.log('CHAIN NOT RUN: '+str(exc));return
        self.log('CHAIN RECOGNIZED: '+self._chain_names(plan))
        if self.active_recognition_mode=='Speech test (no keys)':
            self.chain_state.set('Validated / no keys')
            self.log('CHAIN PREVIEW ONLY: Speech test; no game inputs sent.')
            if self.active_engine in ('hybrid-preview','hybrid') and self.test_var.get():
                speak=getattr(self,'_ship_voice_sequence_verified',None)
                if speak:speak(plan)
            return
        if not self.test_var.get() and not is_star_citizen_focused():
            self.log('CHAIN BLOCKED: Star Citizen must be focused.');return
        if any(k=='confirm' for k,_,_ in plan) and not confirmed:
            self.chain_pending=(list(plan),time.monotonic()+9)
            self.chain_state.set('Awaiting confirmation')
            self.log('CHAIN CONFIRMATION: say confirm within nine seconds, or cancel. Nothing sent.')
            try:
                import winsound
                tone=config_path().parent/'interface_sfx'/'confirmation.wav'
                if tone.is_file():winsound.PlaySound(str(tone),winsound.SND_FILENAME|winsound.SND_ASYNC|winsound.SND_NODEFAULT)
                else:winsound.Beep(940,80)
            except Exception:pass
            return
        if self.test_var.get():
            if confirmed:self._play_confirmation_accepted()
            self.chain_state.set('Validated / no keys')
            self.log('CHAIN PREVIEW ONLY: Test mode; no game inputs sent.');return
        self.chain_generation+=1;generation=self.chain_generation
        method=self.keyboard_method_var.get()
        # This experimental feature always requires Star Citizen foreground,
        # even if standalone key-output restrictions are relaxed.
        def allowed():
            return (not self.listener.stop_event.is_set() and not cfg.get('test_mode',True)
                    and is_star_citizen_focused() and generation==self.chain_generation
                    and (trial_guard is None or trial_guard()))
        acknowledgment_sent=False
        execution_sent=False
        trial_sent=0
        def send(step):
            nonlocal acknowledgment_sent, execution_sent, trial_sent
            if trial_guard and not allowed():raise RuntimeError('Sequence trial guard closed before keypress.')
            if step.get('kind')=='repeat_stop':
                cid=step['cid']
                stopped=self.repeats.stop(cid)
                self.events.put(('log',f'REPEAT {"STOP REQUESTED" if stopped else "NOT ACTIVE"}: {cid}.'))
                return
            press_hotkey(step['binding'],hold=step['hold'],method=method)
            if trial_guard:
                trial_sent+=1
                self.events.put(('log',f'HYBRID SEQUENCE: step {trial_sent}/{len(steps)} submitted: {step["alias"]}'))
            if confirmed and not acknowledgment_sent:
                acknowledgment_sent=True
                self.events.put(('confirmation_accepted',None))
            if not execution_sent:
                execution_sent=True
                self.events.put(('command_execution_tone',None))
            action=door_overlay.intent(step.get('alias',''))
            if action:self.events.put(('door_overlay',action))
        def complete(ok):
            self.events.put(('chain_finished',(generation,ok,terminal)))
            if trial_guard:self.events.put(('hybrid_sequence_trial_done',(generation,ok,trial_sent,tuple(alias for _,_,alias in plan))))
        if self.sequences.start('Natural voice chain',steps,allowed,send,on_complete=complete):
            self.chain_state.set('Executing chain')
        else:self.log('CHAIN BLOCKED: Another key operation is active.')

    def _set_command_mode(self, mode):
        if mode not in MODES:return
        self.config_data['command_mode']=mode
        self.router.reset()
        self._stop_all_repeats(silent=True)
        if hasattr(self,'command_mode_var'):self.command_mode_var.set(mode)
        self._persist()
        self.log('ACTIVE COMMAND MODE: '+mode.upper())

    def _start_hold(self,cid):
        if self.calibrating:return
        if not can_hold(self.config_data,cid) or not command_enabled(self.config_data,cid):return
        if self.test_var.get() or self.active_recognition_mode=='Speech test (no keys)':
            self.log('HOLD BLOCKED: test mode.');return
        if not is_star_citizen_focused():
            self.log('HOLD BLOCKED: Star Citizen is not focused.');return
        bind=self.config_data['keybindings'].get(cid,'').strip()
        def allowed():
            return (not self.listener.stop_event.is_set() and not self.config_data.get('test_mode',True)
                    and command_enabled(self.config_data,cid) and can_hold(self.config_data,cid)
                    and is_star_citizen_focused())
        try:
            if self.holds.start(cid,bind,self.keyboard_method_var.get(),allowed):
                self.log('HOLD STARTED: '+bind+' (stop phrase or 5-minute safety limit).')
                self.events.put(('command_execution_tone',None))
            else:self.log('HOLD BLOCKED: another key operation is active or input not allowed.')
        except Exception as exc:self.log('HOLD ERROR: '+str(exc))

    def _stop_all_repeats(self, silent=False):
        self.sequences.cancel()
        self.holds.stop_all()
        stopped = self.repeats.stop_all()
        if not silent:
            self.log('REPEATS STOP REQUESTED: ' + (', '.join(stopped) if stopped else 'No active repeats.'))

    def _stop_repeat(self, cmd_id):
        if self.repeats.stop(cmd_id):
            self.log(f'REPEAT STOP REQUESTED: {cmd_id}.')
        else:
            self.log(f'REPEAT NOT ACTIVE: {cmd_id}.')

    def _start_repeat(self, cmd_id):
        if self.calibrating:return
        if not command_enabled(self.config_data,cmd_id):
            self.log('REPEAT BLOCKED: Inactive command category.')
            return
        if self.active_recognition_mode == 'Speech test (no keys)':
            self.log('KEY BLOCKED: Speech test mode.')
            return
        label = next((name for cid, name, _ in all_commands(self.config_data) if cid == cmd_id), cmd_id)
        if not can_repeat(self.config_data, cmd_id):
            self.log(f'REPEAT BLOCKED: {label} is not enabled or requires confirmation.')
            return
        bind = self.config_data['keybindings'].get(cmd_id, '').strip()
        if not bind:
            self.log(f'REPEAT BLOCKED: No keyboard binding for {label}.')
            return
        if self.config_data.get('test_mode', True):
            self.log(f'REPEAT BLOCKED: TEST MODE ON ({label}).')
            return
        if not is_star_citizen_focused():
            self.log(f'REPEAT BLOCKED: Star Citizen is not focused ({label}).')
            return
        interval = repeat_interval_for(self.config_data, cmd_id)
        execution_sent=False
        def send_first_and_repeat(cid):
            nonlocal execution_sent
            ok=self._send_repeat_press(cid)
            if ok and not execution_sent:
                execution_sent=True
                self.events.put(('command_execution_tone',None))
            return ok
        if self.repeats.start(cmd_id, interval, send_first_and_repeat):
            stop_phrases = repeat_control_phrases(self.config_data, cmd_id, 'stop')
            stop_hint = (f'Say "Serenity, {stop_phrases[0]}" to stop.' if stop_phrases
                         else 'Say "Serenity, stop repeating [phrase]" to stop.')
            self.log(f'REPEAT STARTED: {label}; wait {interval:g}s AFTER each completed press. '
                     + stop_hint + ' Or "Serenity, stop all repeats".')
        else:
            self.log(f'REPEAT ALREADY RUNNING: {label}.')

    def _send_repeat_press(self, cmd_id):
        # Runs on a worker thread. Never access Tk variables here.
        if self.listener.stop_event.is_set() or self.config_data.get('test_mode', True):
            return False
        if not command_enabled(self.config_data,cmd_id) or not can_repeat(self.config_data, cmd_id):
            return False
        bind = self.config_data.get('keybindings', {}).get(cmd_id, '').strip()
        if not bind:
            self.events.put(('log', f'REPEAT STOPPED: {cmd_id} keybind removed.'))
            return False
        if not is_star_citizen_focused():
            self.events.put(('log', f'REPEAT STOPPED: Star Citizen lost foreground focus ({cmd_id}).'))
            return False
        try:
            with self.key_output_lock:
                # A repeat cancelled while waiting for the sequence lock must not send another key.
                if cmd_id not in self.repeats.active() or not command_enabled(self.config_data,cmd_id) or self.listener.stop_event.is_set() or self.config_data.get('test_mode', True) or not is_star_citizen_focused():
                    return False
                press_hotkey(bind, hold=duration_for(self.config_data, cmd_id),
                             method=self.config_data.get('keyboard_method', 'scancode'))
            self.events.put(('log', f'REPEAT KEY SUBMITTED: {cmd_id} -> {bind}.'))
            return True
        except Exception as exc:
            self.events.put(('log', f'REPEAT STOPPED: key output error ({cmd_id}): {exc}'))
            return False

    def _open_sequence_editor(self, edit=False):
        cid=self.selected_binding_id if edit else None
        return open_editor(self,cid)
    def _start_sequence(self,cid,confirmed=False):
        if self.calibrating:return
        if self.test_var.get() or self.active_recognition_mode=='Speech test (no keys)':
            if confirmed:self._play_confirmation_accepted()
            self.log('SEQUENCE BLOCKED: Test mode.');return
        if not command_enabled(self.config_data,cid) or not is_star_citizen_focused():
            self.log('SEQUENCE BLOCKED: Inactive mode or game not focused.');return
        try:steps=validate_sequence(self.config_data['sequences'][cid],parse_action_binding)
        except (KeyError,ValueError) as exc:self.log('SEQUENCE BLOCKED: '+str(exc));return
        name=next((n for c,n,_ in all_commands(self.config_data) if c==cid),cid)
        method=self.keyboard_method_var.get()
        def allowed():
            return (not self.listener.stop_event.is_set() and not self.config_data.get('test_mode',True)
                and command_enabled(self.config_data,cid) and is_star_citizen_focused())
        acknowledgment_sent=False
        execution_sent=False
        def send(step):
            nonlocal acknowledgment_sent, execution_sent
            press_hotkey(step['binding'],hold=step['hold'],method=method)
            if confirmed and not acknowledgment_sent:
                acknowledgment_sent=True
                self.events.put(('confirmation_accepted',None))
            if not execution_sent:
                execution_sent=True
                self.events.put(('command_execution_tone',None))
        if self.sequences.start(name,steps,allowed,send):
            self.log('SEQUENCE STARTED: '+name+'; say cancel sequence to stop remaining actions.')
        else:self.log('SEQUENCE BLOCKED: Another key operation is active.')
    def _hybrid_clear_confirm(self):
        self.router.reset()
        self.listener.hybrid_confirm_active=False
        self.hybrid_shutdown_binding=None
        self.hybrid_chain_confirmation=None
        self._preview_wake_reset()

    def _hybrid_run_chain(self,plan,bridge,dry,confirmed=False,frozen=None):
        cfg=self.config_data
        if self.sequences.active() or self.holds.active():
            self.log('HYBRID: wait for the active key operation; no chain started.')
            return
        if any(not command_enabled(cfg,cid) or is_sequence(cfg,cid) or can_hold(cfg,cid)
               or can_repeat(cfg,cid) for _,cid,_ in plan):
            self.log('HYBRID: a sequence step is disabled or is not a tap command; no keys sent.')
            return
        if any(kind=='confirm' for kind,_,_ in plan) and not confirmed:
            if dry:
                # The confirmation can be rehearsed without handing off a game input.
                pass
            elif not is_star_citizen_focused():
                self.log('HYBRID: focus the game before requesting a shutdown sequence.')
                return
            keys={cid:cfg['keybindings'].get(cid,'') for _,cid,_ in plan}
            self.hybrid_chain_confirmation=(tuple(plan),bridge.session,time.monotonic()+9.,keys)
            self.listener.hybrid_confirm_active=True
            self.wake_label.set('AWAITING SEQUENCE CONFIRMATION')
            self._play_preview_confirmation()
            self.log('Confirm the full sequence within nine seconds, or say cancel: '+self._chain_names(plan))
            return
        if dry:
            self._execute_chain(plan,confirmed=confirmed)
            return
        keys=dict(frozen) if frozen is not None else {cid:cfg['keybindings'].get(cid,'') for _,cid,_ in plan}
        def allowed(generation=bridge.session,bindings=keys):
            return (self.active_engine=='hybrid' and self.hybrid_handoff.session is generation
                    and not self.listener.stop_event.is_set() and not cfg.get('test_mode',True)
                    and is_star_citizen_focused()
                    and all(cfg['keybindings'].get(cid,'')==binding and command_enabled(cfg,cid)
                            and not is_sequence(cfg,cid) and not can_hold(cfg,cid) and not can_repeat(cfg,cid)
                            for cid,binding in bindings.items()))
        self._execute_chain(plan,confirmed=confirmed,trial_guard=allowed)

    def _hybrid_handle(self,match,revision):
        from hybrid_handoff import unified_result
        bridge=self.hybrid_handoff
        if self.calibrating or self.listener.stop_event.is_set() or getattr(self.listener,'ship_audio_gate',False):
            return
        result=unified_result(match,bridge.session,revision(),self.hybrid_consumed,time.monotonic(),
                              bridge.short_result,bridge.chain_result,bridge.split)
        if result is None:
            self.log('HYBRID: unmatched, duplicate or stale result; no input.')
            return
        self.hybrid_consumed=match.revision
        if bridge.split(match.text) is not None:
            try:self._ship_voice.deck_wake_visual()
            except (AttributeError,OSError):pass
        kind,data=result
        cfg=self.config_data
        dry=(self.test_var.get() or cfg.get('test_mode',True) or self.active_recognition_mode=='Speech test (no keys)')
        if kind=='hold_stop':
            cid,alias=data
            if self.hybrid_held_id==cid:
                if self.holds.stop(cid):
                    self.hybrid_held_id=None
                    self.events.put(('ship_voice_submitted',(cid,'hold_stop',alias)))
                return
            if dry:self.log('HYBRID HOLD STOP: Test Mode; no game input.')
            return
        if kind=='cancel_sequence':
            self.sequences.cancel()
            self._hybrid_clear_confirm()
            self.log('HYBRID: sequence cancelled.')
            return
        if not dry and (not is_star_citizen_focused() or not self.game_var.get()):
            if self.router.pending_confirm or self.hybrid_chain_confirmation:self._hybrid_clear_confirm()
            self.log('HYBRID: game focus is required; no input.')
            return
        if self.hybrid_chain_confirmation:
            plan,session,deadline,bindings=self.hybrid_chain_confirmation
            if (time.monotonic()>deadline or session is not bridge.session
                    or any(cfg['keybindings'].get(cid,'')!=key or not command_enabled(cfg,cid) for cid,key in bindings.items())):
                self._hybrid_clear_confirm()
                self.log('HYBRID: sequence confirmation expired or bindings changed; no keys sent.')
                return
            if kind!='confirmation_reply':
                self.log('HYBRID: sequence awaits confirm or cancel; no keys sent.')
                return
            _,alias=data
            self._hybrid_clear_confirm()
            if alias in ('cancel','never mind'):
                self.log('HYBRID: full sequence cancelled; no keys sent.')
                return
            if alias in ('confirm','confirm shutdown'):
                self.log('HYBRID: full sequence confirmed.'+(' Test Mode; no keys.' if dry else ''))
                self._hybrid_run_chain(plan,bridge,dry,confirmed=True,frozen=bindings)
            return
        if self.router.pending_confirm:
            cid=self.router.pending_confirm
            if (time.monotonic()>self.router.confirm_until or not command_enabled(cfg,cid)
                    or self.hybrid_shutdown_binding!=(cid,cfg['keybindings'].get(cid,''))):
                self._hybrid_clear_confirm()
                self.log('HYBRID: shutdown confirmation expired or binding changed; no input.')
                return
            if kind!='confirmation_reply':
                self.log('HYBRID: shutdown awaits confirm or cancel; no input.')
                return
            _,alias=data
            if alias in ('cancel','never mind'):
                self._hybrid_clear_confirm()
                self.log('HYBRID: shutdown cancelled; no input.')
                return
            result=self.router.handle(alias)
            self._hybrid_clear_confirm()
            if result.get('kind')=='action' and result.get('command')==cid:
                self.log('HYBRID: confirmed '+cid+(' in Test Mode; no game input.' if dry else '.'))
                self._dispatch(cid,result.get('phrase',''),confirmed=True)
            return
        if kind=='confirmation_reply':
            self.log('HYBRID: no shutdown pending; no input.')
            return
        if kind=='confirm':
            cid,alias=data
            if (cid not in ('engines_off','power_off') or alias not in aliases_for(cfg,cid)
                    or not command_enabled(cfg,cid) or self.sequences.active() or self.holds.active()
                    or is_sequence(cfg,cid) or can_hold(cfg,cid) or can_repeat(cfg,cid)):
                self.log('HYBRID: confirmation-required command not available here; use the original voice engine.')
                return
            wake=cfg.get('wake_word','serenity')
            pending=self.router.handle(wake+' '+alias)
            if pending.get('kind')=='confirm' and pending.get('command')==cid:
                self.hybrid_shutdown_binding=(cid,cfg['keybindings'].get(cid,''))
                self.listener.hybrid_confirm_active=True
                self.wake_label.set('AWAITING SHUTDOWN CONFIRMATION')
                self._play_preview_confirmation()
                self.log(pending['message'])
            return
        if kind=='chain':
            self._hybrid_run_chain(data,bridge,dry)
            return
        cid,alias=data
        if not command_enabled(cfg,cid):
            self.log('HYBRID: disabled command; no input.')
        elif kind=='action' and is_sequence(cfg,cid):
            if cid in DANGEROUS or (custom_command(cfg,cid) or {}).get('requires_confirmation'):
                self.log('HYBRID: this saved Multi-Action needs confirmation; use the original voice engine.')
            elif alias not in aliases_for(cfg,cid):
                self.log('HYBRID: saved Multi-Action phrase changed; no keys sent.')
            elif dry:
                try:
                    steps=validate_sequence(cfg['sequences'][cid],parse_action_binding)
                except (KeyError,ValueError) as exc:
                    self.log('HYBRID: saved Multi-Action blocked: '+str(exc))
                else:
                    self.log(f'HYBRID: saved Multi-Action verified ({len(steps)} steps); Test Mode, no keys sent.')
                    self._ship_voice_submitted((cid,'action',alias),simulated=True)
            else:
                self._dispatch(cid,alias)
        elif kind=='action' and not can_hold(cfg,cid) and not can_repeat(cfg,cid):
            self._dispatch(cid,alias)
        elif kind=='hold_start' and can_hold(cfg,cid):
            self._start_hold(cid)
            if not dry and self.holds.active()==cid:self.hybrid_held_id=cid
        elif kind=='repeat_start' and can_repeat(cfg,cid):
            if dry:self.log('HYBRID REPEAT START: Test Mode; no game input.')
            else:self._start_repeat(cid)
        elif kind=='repeat_stop' and can_repeat(cfg,cid):
            if dry:self.log('HYBRID REPEAT STOP: Test Mode; no game input.')
            else:self._stop_repeat(cid)
        else:self.log('HYBRID: unsupported command type; no keys sent.')

    def _hybrid_single_test(self,kind,cid,phrase):
        if kind=='hold_stop':
            self.log('HYBRID HOLD STOP: Test Mode; no real hold or release.')
        elif kind=='hold_start':
            self._start_hold(cid)
        else:
            self._dispatch(cid,phrase)

    def _dispatch(self, command, phrase='',confirmed=False):
        if self.calibrating:return
        if is_sequence(self.config_data,command):
            self._start_sequence(command,confirmed=confirmed)
            return
        if can_hold(self.config_data,command):
            self._start_hold(command)
            return
        if not command_enabled(self.config_data,command):
            self.log('KEY BLOCKED: Inactive command category.')
            return
        if self.active_recognition_mode == 'Speech test (no keys)':
            self.log('KEY BLOCKED: Speech test mode.')
            return
        command_name = next((name for cid, name, _ in all_commands(self.config_data) if cid == command), command)
        if self.test_var.get():
            if confirmed:self._play_confirmation_accepted()
            self._announce(f'KEY BLOCKED: TEST MODE is ON. Recognized {command_name}. '
                           'Uncheck TEST MODE under MICROPHONE / SAFETY and save settings to send game keys.')
            return
        bind_for_focus = self.config_data['keybindings'].get(command, '').strip()
        if (self.active_engine=='whisper-en' or self.game_var.get() or is_mouse_binding(bind_for_focus)) and not is_star_citizen_focused():
            title = focused_window_title() or '(untitled)'
            process = focused_process_name() or '(unknown)'
            self._announce(f'KEY BLOCKED: Star Citizen is not focused. Foreground: {title} [{process}]. '
                           'Return to the game to send keys.')
            return
        bind = self.config_data['keybindings'].get(command, '').strip()
        reason = input_block_reason(command, bind, False, False, True)
        if reason:
            self._announce('KEY BLOCKED: ' + reason)
            return
        method = self.keyboard_method_var.get()
        duration = duration_for(self.config_data, command)
        if not self.key_output_lock.acquire(blocking=False):
            self._announce('KEY BLOCKED: Another key press is still active.')
            return
        def send_key():
            try:
                if self.listener.stop_event.is_set() or self.config_data.get('test_mode',True) or not command_enabled(self.config_data,command):return
                if (self.active_engine=='whisper-en' or self.config_data.get('game_only', True) or is_mouse_binding(bind)) and not is_star_citizen_focused():
                    self.events.put(('log', 'KEY BLOCKED: Star Citizen lost focus.'))
                    return
                press_hotkey(bind, hold=duration, method=method)
                if confirmed:self.events.put(('confirmation_accepted',None))
                self.events.put(('command_execution_tone',None))
                self.events.put(('log', f'KEY SUBMITTED: {command_name} -> {bind}, held {duration:g}s ({method}). '
                                         'Windows accepted the input; verify Star Citizen acted on it.'))
                action = door_overlay.intent(phrase)
                if action:
                    self.events.put(('door_overlay', action))
            except Exception as exc:
                self.events.put(('log', f'KEY OUTPUT ERROR ({bind}): {exc}'))
            finally:
                self.key_output_lock.release()
        threading.Thread(target=send_key, daemon=True).start()

    def _announce(self, text):
        self.log(text)

    def _publish_wake_gate(self,sid=None):
        if not getattr(self.listener,'wake_gate_enabled',False):return
        now=time.monotonic()
        prev,old_deadline=self.listener.wake_gate_state
        if self.listener.stop_event.is_set():deadline=0.
        elif self.active_recognition_mode=='Speech test (no keys)':
            deadline=max(getattr(self,'_preview_wake_until',0.),getattr(self,'_preview_confirm_until',0.))
        else:
            deadline=max(self.router.wake_until,
                         self.router.confirm_until if self.router.pending_confirm else 0.,
                         self.chain_pending[1] if self.chain_pending else 0.)
        if deadline<=now:deadline=0.
        self.listener.wake_gate_state=(max(prev,sid or 0),deadline)
        if deadline:
            self._gate_clear_at=0.
        elif sid is not None or old_deadline:
            self._gate_clear_at=now+1.8
        elif getattr(self,'_gate_clear_at',0.) and now>=self._gate_clear_at:
            self._gate_clear_at=0.
            self.last_heard.set('Listening for '+self.config_data.get('wake_word','serenity').title()+'...')

    def _pump(self):
        try:
            for _ in range(40):
                tag, value = self.events.get_nowait()
                if tag == 'heard':
                    try:self._heard(*value)
                    except Exception:
                        import traceback
                        try:
                            with (config_path().parent/'voice-routing-errors.log').open('a',encoding='utf-8') as err:
                                err.write(time.strftime('%Y-%m-%d %H:%M:%S')+'\n'+traceback.format_exc()+'\n')
                        except OSError:pass
                        self.router.reset();self._clear_chain();self._preview_wake_reset()
                        self.log('VOICE ROUTING ERROR: phrase ignored; listening continues.')
                    finally:
                        self._publish_wake_gate(value[2] if len(value)>2 else None)
                elif tag == 'wake_rejected':
                    if value==getattr(self,'_fast_wake_id',None):
                        self._fast_wake_id=None
                        if not self.listener.wake_gate_state[1]:
                            self._preview_wake_reset()
                            self.last_heard.set('Listening for '+self.config_data.get('wake_word','serenity').title()+'...')
                elif tag == 'fast_wake':
                    self._fast_wake_hit(value)
                elif tag == 'confirmation_accepted':
                    self._play_confirmation_accepted()
                elif tag == 'command_execution_tone':
                    self._play_execution_tone()
                elif tag == 'chain_collecting':
                    self.chain_collecting=bool(value) and self.chain_active and not self.listener.stop_event.is_set()
                    if self.chain_collecting:self.chain_state.set('Collecting speech')
                    elif self.chain_state.get()=='Collecting speech':self.chain_state.set('Ready')
                elif tag == 'chain_finished':
                    generation,ok,terminal=value
                    if generation==self.chain_generation:
                        self.chain_state.set('Complete' if ok else 'Stopped')
                        if ok and terminal:
                            def finish_terminal(g=generation,t=terminal):
                                if g!=self.chain_generation or self.test_var.get() or self.listener.stop_event.is_set() or not is_star_citizen_focused():return
                                kind,cid=t
                                if kind=='repeat_start':self._start_repeat(cid)
                                elif kind=='hold_start':self._start_hold(cid)
                            self.after(round(float(self.chain_delay_var.get())*1000),finish_terminal)
                elif tag == 'door_overlay':
                    try: door_overlay.show(self, value, self.config_data.get('door_overlay'))
                    except Exception as exc: self.log('Door overlay unavailable: '+str(exc))
                elif tag == 'hybrid_handoff':
                    if self.active_engine=='hybrid' and hasattr(self,'hybrid_handoff'):
                        match,revision=value
                        self._hybrid_handle(match,revision)
                    elif self.active_engine=='hybrid-preview' and hasattr(self,'hybrid_handoff'):
                        match,revision=value
                        result=self.hybrid_handoff.consume(
                            match,revision(),listening=not self.listener.stop_event.is_set(),
                            test_mode=(self.test_var.get() and self.config_data.get('test_mode',True)
                                       and self.active_recognition_mode=='Speech test (no keys)'))
                        self.log('HYBRID CONTROL CHECK: '+result+' | no game inputs')
                    elif self.active_engine=='hybrid-light-trial' and hasattr(self,'hybrid_handoff'):
                        from hybrid_handoff import light_trial_eligible
                        match,revision=value
                        handoff=self.hybrid_handoff
                        enabled=(command_enabled(self.config_data,'lights_on')
                                 and not is_sequence(self.config_data,'lights_on')
                                 and not can_hold(self.config_data,'lights_on')
                                 and not can_repeat(self.config_data,'lights_on'))
                        if (not self.listener.stop_event.is_set() and light_trial_eligible(
                                match,handoff.session,revision(),time.monotonic(),self.hybrid_trial_until,
                                self.hybrid_trial_used,self.test_var.get(),self.config_data.get('test_mode',True),
                                is_star_citizen_focused(),self.calibrating or getattr(self,'_qa_speaking',False)
                                or getattr(self.listener,'ship_audio_gate',False),
                                self.config_data['keybindings'].get('lights_on',''),enabled,handoff.short_result,handoff.split)):
                            self.hybrid_trial_used=True
                            self._dispatch('lights_on','lights on')
                            self.log('HYBRID LOCAL TRIAL: lights-on submitted to game-focus guard; trial disarmed.')
                        else:self.log('HYBRID LOCAL TRIAL: no key sent by this request.')
                    elif self.active_engine=='hybrid-sequence-trial' and hasattr(self,'hybrid_handoff'):
                        from hybrid_handoff import LIVE_BINDINGS,sequence_trial_plan
                        match,revision=value
                        handoff=self.hybrid_handoff
                        def trial_guard(m=match,read_revision=revision,session=handoff.session):
                            return (self.active_engine=='hybrid-sequence-trial'
                                    and self.hybrid_handoff.session is session and read_revision()==m.revision
                                    and self.active_recognition_mode=='Command focus' and not self.calibrating
                                    and not self.listener.stop_event.is_set() and not self.config_data.get('test_mode',True)
                                    and not getattr(self,'_qa_speaking',False)
                                    and not getattr(self.listener,'ship_audio_gate',False)
                                    and is_star_citizen_focused()
                                    and all(self.config_data['keybindings'].get(cid,'').strip().casefold()==key
                                            and command_enabled(self.config_data,cid) and not is_sequence(self.config_data,cid)
                                            and not can_hold(self.config_data,cid) and not can_repeat(self.config_data,cid)
                                            for cid,key in LIVE_BINDINGS))
                        # Snapshot the HUD control's Test Mode on the Tk thread.
                        if self.test_var.get():plan=None
                        else:plan=sequence_trial_plan(match,handoff.session,revision(),time.monotonic(),
                                    self.hybrid_trial_until,self.hybrid_trial_used,trial_guard(),handoff.chain_result)
                        if plan and not self.sequences.active():
                            self.hybrid_trial_used=True
                            self.log('HYBRID SEQUENCE TRIAL: both steps verified; trial disarmed.')
                            self._execute_chain(plan,trial_guard=trial_guard)
                        else:self.log('HYBRID SEQUENCE TRIAL: no keys sent by this request.')
                    elif self.active_engine=='hybrid-hold-trial' and hasattr(self,'hybrid_handoff'):
                        from hybrid_handoff import HOLD_TRIAL_ID,hold_trial_request,hold_trial_safe
                        match,revision=value
                        bridge=self.hybrid_handoff
                        request=hold_trial_request(match,bridge.session,revision(),time.monotonic(),
                                                   bridge.short_result,bridge.split)
                        cid=HOLD_TRIAL_ID
                        if request=='stop':
                            if self.holds.stop(cid):self.log('HYBRID HOLD TRIAL: released by stop phrase.')
                            else:self.log('HYBRID HOLD TRIAL: no active trial hold.')
                        elif (request=='start' and not self.hybrid_trial_used and not self.test_var.get()
                              and not self.calibrating and not self.sequences.active() and not self.repeats.active()
                              and self.active_recognition_mode=='Command focus'
                              and time.monotonic()<=self.hybrid_trial_until):
                            deadline=time.monotonic()+6.
                            def allowed(session=bridge.session,expires=deadline,identity=cid):
                                cfg=self.config_data
                                return hold_trial_safe(now=time.monotonic(),deadline=expires,
                                    focused=is_star_citizen_focused(),mode=self.active_engine,
                                    session_valid=self.hybrid_handoff.session is session,
                                    muted=self.listener.stop_event.is_set(),test_mode=cfg.get('test_mode',True),
                                    enabled=(command_enabled(cfg,identity) and can_hold(cfg,identity)
                                             and not can_repeat(cfg,identity) and not is_sequence(cfg,identity)),
                                    binding=cfg['keybindings'].get(identity,''))
                            if allowed():
                                try:
                                    if self.holds.start(cid,'Shift',self.keyboard_method_var.get(),allowed):
                                        self.hybrid_trial_used=True
                                        self.log('HYBRID HOLD TRIAL: key held, six-second maximum. No other commands enabled.')
                                    else:self.log('HYBRID HOLD TRIAL: hold was blocked.')
                                except Exception as exc:self.log('HYBRID HOLD TRIAL: '+str(exc))
                            else:self.log('HYBRID HOLD TRIAL: focus, binding, or mode check blocked the hold.')
                        else:self.log('HYBRID HOLD TRIAL: no key sent by this request.')
                elif tag == 'hybrid_sequence_trial_done':
                    generation,ok,count,aliases=value
                    self.log(f'HYBRID SEQUENCE: {count}/{len(aliases)} keys submitted; '+('completed.' if ok else 'stopped.'))
                    if ok and count==len(aliases) and generation==self.chain_generation and self.active_engine in ('hybrid-sequence-trial','hybrid'):
                        speak=getattr(self,'_ship_voice_sequence_sent',None)
                        if speak:speak(aliases)
                elif tag == 'hybrid_feedback':
                    if self.active_engine in ('hybrid-preview','hybrid-light-trial','hybrid-sequence-trial','hybrid-hold-trial','hybrid') and not self.listener.stop_event.is_set():
                        self.last_heard.set(value)
                elif tag == 'mic_level':
                    if not self.listener.stop_event.is_set():
                        rms, peak = value
                        now=time.monotonic()
                        self.meter_peak.set(peak)
                        if peak>=self.meter_hold.get() or now>=self._peak_until:
                            self.meter_hold.set(peak);self._peak_until=now+1.2
                        if peak>=-0.05:self._clip_until=now+1.5
                        self.meter_clip.set(now<self._clip_until)
                        self.mic_level.set(max(0, min(100, (rms + 60) * 100 / 60)))
                        hint = 'CLIPPING' if peak >= -0.2 else ('LOW' if rms < -45 else 'SIGNAL')
                        self.mic_level_text.set(f'{rms:.1f} dBFS  |  {hint}')
                elif tag == 'status':
                    if self.listener.stop_event.is_set() and value not in ('MUTED', 'STOPPED', 'MIC ERROR'):
                        continue
                    if value in ('MUTED', 'STOPPED', 'MIC ERROR'):
                        if self.calibrating and self.listener.thread and self.listener.thread.is_alive() and not self.listener.stop_event.is_set():
                            continue
                        self.calibrating=False
                        self._refresh_key_status()
                        self.calibration_text.set('Start calibration')
                        self._reset_meter()
                        self._stop_all_repeats(silent=True)
                        self.mic_level.set(0)
                        self.mic_level_text.set('MIC MUTED')
                        if hasattr(self, 'recognition_select'):
                            self.recognition_select.configure(state='readonly')
                    self.status.set(value)
                    if value == 'LISTENING':
                        if self.active_engine in ('hybrid-preview','hybrid-light-trial','hybrid-sequence-trial','hybrid-hold-trial','hybrid'):self.mic_level_text.set('MIC ACTIVE')
                        self.last_heard.set('Listening for '+self.config_data.get('wake_word','serenity').title()+'...' if getattr(self.listener,'wake_gate_enabled',False) else f'Microphone active. Say {self.config_data.get("wake_word", "serenity").title()} followed by a command.')
                    self.log('Microphone: ' + value)
                elif tag == 'listener_error':
                    self.calibrating=False
                    self._refresh_key_status()
                    self.calibration_text.set('Start calibration')
                    self._reset_meter()
                    self._stop_all_repeats(silent=True)
                    self.status.set('MIC ERROR')
                    self.mic_level.set(0)
                    self.mic_level_text.set('MIC ERROR')
                    if hasattr(self, 'recognition_select'):
                        self.recognition_select.configure(state='readonly')
                    self.last_heard.set('Cannot start listening: ' + value[:170])
                    self.log('MIC ERROR: ' + value)
                    if '_internal' in value and 'vosk' in value.lower():
                        self.log('PACKAGING ERROR: Vosk runtime folder missing. Rebuild this version and keep the entire application folder.')
                    self.log('Check Windows Settings > Privacy & security > Microphone, confirm desktop app access. Then choose your physical microphone and try TEST MIC.')
                    messagebox.showerror('Cannot start listening', value + '\n\nTry MICROPHONE / SAFETY > TEST MIC, or check Windows microphone privacy settings.', parent=self)
                elif tag == 'repeat_ended':
                    self.log(f'REPEAT ENDED: {value}.')
                elif tag == 'partial':
                    if not self.calibrating and self.status.get() == 'LISTENING':
                        self.last_heard.set('Hearing: ' + (cortana_transcript(self.config_data,value) or value))
                elif tag == 'mic_test_ok':
                    self.log('MIC TEST PASSED: ' + value)
                    messagebox.showinfo('Microphone is working', value + '\n\nNow press START LISTENING.', parent=self)
                elif tag == 'mic_test_error':
                    self.log('MIC TEST FAILED: ' + value)
                    messagebox.showerror('Microphone test failed', value + '\n\nCheck Windows microphone access and choose a different input device.', parent=self)
                elif tag == 'model_error':
                    self.status.set('MODEL ERROR')
                    self.log('Model download failed: ' + value)
                    self.start_after_download = False
                    messagebox.showerror('Speech model download failed', value + '\n\nCheck internet access and retry. You can also use BROWSE to select an unpacked Vosk model.', parent=self)
                elif tag == 'model_ready':
                    self.model_var.set(value)
                    self.config_data['model_path'] = value
                    self._persist()
                    self.log('Offline English model installed successfully.')
                    if self.start_after_download:
                        self.start_after_download = False
                        self.log('Starting the microphone automatically…')
                        self._start()
                    else:
                        self.status.set('MUTED')
                        messagebox.showinfo('Model installed', 'Offline recognition is ready. Press START LISTENING.', parent=self)
                else:
                    self.log(value)
        except queue.Empty:
            pass
        if self.listener.thread is None or not self.listener.thread.is_alive():
            if hasattr(self,'engine_select'):self.engine_select.configure(state='readonly')
            if hasattr(self, 'recognition_select'):
                self.recognition_select.configure(state='readonly')
        if self.sequences.active() and (self.test_var.get() or self.listener.thread is None or not self.listener.thread.is_alive()):
            self.sequences.cancel()
        if self.holds.active() and (self.test_var.get() or self.listener.thread is None or not self.listener.thread.is_alive()):
            self.holds.stop_all()
        if self.active_engine=='hybrid' and getattr(self,'hybrid_chain_confirmation',None):
            _,_,deadline,_=self.hybrid_chain_confirmation
            if (time.monotonic()>deadline or self.listener.stop_event.is_set()
                    or (not self.test_var.get() and not is_star_citizen_focused())):
                self._hybrid_clear_confirm()
                self.log('HYBRID: sequence confirmation cleared; no keys sent.')
        if self.active_engine=='hybrid' and self.router.pending_confirm:
            if (time.monotonic()>self.router.confirm_until or self.listener.stop_event.is_set()
                    or (not self.test_var.get() and not is_star_citizen_focused())):
                self._hybrid_clear_confirm()
                self.log('HYBRID: shutdown confirmation cleared; no input.')
        if self.chain_pending and time.monotonic()>self.chain_pending[1]:
            self._clear_chain();self.log('CHAIN CONFIRMATION EXPIRED.')
        self.hold_status_var.set('HOLD ACTIVE: '+str(self.holds.active()) if self.holds.active() else 'No held key')
        self._publish_wake_gate()
        self.after(130, self._pump)

    def log(self, text):
        stamp = time.strftime('%H:%M:%S')
        self.logbox.configure(state='normal')
        self.logbox.insert('end', f'{stamp}  {text}\n')
        self.logbox.see('end')
        self.logbox.configure(state='disabled')
        if self.active_engine.startswith('whisper-'):
            try:
                import os
                from pathlib import Path
                p=Path(os.environ['FLIGHT_NEXUS_VOICE_SETTINGS']).parent/'whisper-preview.log'
                with p.open('a',encoding='utf-8') as f:f.write(f'{stamp}  {text}\n')
            except (OSError,KeyError):pass

    def _animate(self):
        self.orb.delete('all')
        active = self.status.get() == 'LISTENING'
        t = time.monotonic()
        color = CYAN if active else '#5c829d'
        for i in range(3):
            r = 17 + i * 8 + (math.sin(t * 2 + i) * (2 if active else 1))
            self.orb.create_oval(39-r, 39-r, 39+r, 39+r, outline=color, width=1)
        self.orb.create_oval(32, 32, 46, 46, fill=color, outline='')
        self.after(110, self._animate)

    def _close(self):
        self._stop_all_repeats(silent=True)
        self.listener.stop()
        self.destroy()


def _self_check() -> int:
    """Noninteractive built-EXE test: catches missing bundled Vosk DLLs."""
    report_file = Path(sys.executable).with_name('Serenity_Self_Check.txt')
    try:
        from vosk import Model, KaldiRecognizer  # noqa: F401
        import vosk
        import sounddevice  # noqa: F401
        # pygame-ce provides the pygame module and prebuilt Windows SDL binaries.
        # This check requires no connected physical joystick.
        import pygame
        pygame.joystick.init()
        try:
            pygame.joystick.get_count()
        finally:
            pygame.joystick.quit()
        vosk_dir = Path(vosk.__file__).resolve().parent
        if not (vosk_dir / 'libvosk.dll').is_file():
            raise FileNotFoundError(f'Vosk DLL missing: {vosk_dir / "libvosk.dll"}')
        from windows_keys import build_key_event_specs, parse_hotkey, validate_win32_input_layout
        validate_win32_input_layout()
        if not build_key_event_specs(parse_hotkey('Ctrl+Alt+G'), 'scancode', lambda vk: 0x1E):
            raise RuntimeError('Keyboard sender could not prepare scan-code events.')
        report_file.write_text(f'PASS: Vosk imported and DLL is present at {vosk_dir}\n'
                               'PASS: sounddevice imported\n'
                               'PASS: pygame-ce joystick detection engine imported and initialized\n'
                               'PASS: scan-code keyboard sender imported; full Win32 INPUT layout validated\n', encoding='utf-8')
        return 0
    except Exception:
        import traceback
        try:
            report_file.write_text('FAIL: Companion could not load the recognition engine.\n'
                                   + traceback.format_exc(), encoding='utf-8')
        except OSError:
            pass
        return 1


if __name__ == '__main__':
    if '--self-check' in sys.argv:
        sys.exit(_self_check())
    if sys.platform != 'win32':
        print('Serenity Companion is a Windows-only desktop program.')
        sys.exit(1)
    from serenity_modern_ui import install_ui
    install_ui(SerenityApp, sys.modules[__name__])
    SerenityApp().mainloop()

