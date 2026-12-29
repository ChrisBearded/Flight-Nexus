"""Flight Nexus v20 independent axis strength, isolated from RC2.

Uses isolated local MediaPipe Face Landmarker, not OpenTrack's neural weights.

Frames never leave process memory. No recording, networking, game hooks, or drivers.
Local Flight Nexus continuous tracker with in-tab camera preview, released with Stop or close.
"""
import argparse
import math
import sys
import time
import tkinter as tk
from tkinter import ttk

import cv2
import numpy as np
from PIL import Image, ImageTk
from face_overlay_v26 import draw_face_lock_overlay

from mediapipe_pose_adapter import MediaPipePoseEstimator
from pitch_continuity_v13 import PitchContinuity
from pitch_hold_v17 import PitchHoldV17
from center_deadzone_v14 import CenterDeadzone
from freetrack_output_v2 import FreeTrackWriter
from response_v9 import OutputHold
from joystick_response_v15 import ProportionalHeadResponse
from yaw_curve_v18 import YawCurveV18, curved_yaw
from curve_preview_v27 import CurvePreview
from side_stability_v16 import PoseJumpGuard, SideYawDamper
from outer_stability import OuterStability
from pitch_stability import PitchStability
from stable_angles_v9 import StableAxesV9
from game_orientation_v8 import game_orientation
from accela_filter_qa import AccelaQA
from joystick_reader import devices as joystick_devices, buttons as joystick_buttons, physical_button_pressed
from recenter_bindings_v28 import KeyReader, read_keyboard, read_joystick, format_keyboard
import json
import os
from pathlib import Path

BG = "#101722"
SURFACE = "#1d2938"
TEXT = "#eef3fb"
MUTED = "#a7b8ca"
GOOD = "#66daa4"
WARN = "#f4c56a"
BAD = "#fa8585"


class Preview:
    def __init__(self, root, camera_index=0, duration=180, auto_start=True,
                 video_parent=None, settings_parent=None, diagnostics_parent=None):
        self.root = root
        self.video_parent = video_parent if video_parent is not None else root
        self.settings_parent = settings_parent if settings_parent is not None else root
        self.diagnostics_parent = diagnostics_parent if diagnostics_parent is not None else root
        self.embedded_fixed_video = video_parent is not None
        self.preview_max_width = 740 if self.embedded_fixed_video else 880
        self.preview_max_height = 235 if self.embedded_fixed_video else 385
        self.camera_index = camera_index
        self.duration = duration
        self.cam = None
        self.detector = None
        self.photo = None
        self.center = None
        self.filtered = np.zeros(6, dtype=np.float64)
        self.stable_pose = None
        self.started = 0.0
        self.frame_count = 0
        self.lock_count = 0
        self.last_frame_at = None
        self.fps = 0.0
        self.need_recenter = False
        self.last_target = None
        self.mapper = ProportionalHeadResponse()
        self.center_zone = CenterDeadzone(width_degrees=4.0)
        self.center_locks = (True, True)
        self.output_hold = OutputHold(hold_s=2.5, return_rate=12.)
        self.pose_jump_guard = PoseJumpGuard(threshold=(9.0,4.0), corroboration=(5.0,3.0), max_rate=(150.0,95.0))
        self.side_yaw_damper = SideYawDamper()
        self.outer_stability = OuterStability()
        self.pitch_stability_filter = PitchStability()
        self.yaw_curve = YawCurveV18()
        self.pitch_continuity = PitchContinuity()
        self.pitch_hold = PitchHoldV17()
        self.miss_streak = 0
        self.miss_total = 0
        self.max_miss_streak = 0
        self.stabilizer = StableAxesV9()
        self.pitch_gain = tk.DoubleVar(value=1.0)
        # Isolated integration QA: legacy filters remain selectable and unchanged.
        self.accela_mode = tk.StringVar(value="Accela")
        self.accela_preset = tk.StringVar(value="Balanced")
        self.accela_smoothing = tk.DoubleVar(value=1.3)
        self.accela_yaw_gain = tk.DoubleVar(value=1.7)
        self.accela_pitch_gain = tk.DoubleVar(value=2.0)
        self.face_box_offset_y = tk.DoubleVar(value=0.45)
        self.accela_filter = AccelaQA(rotation_smoothing=1.3)
        self.accela_qa_path = (Path(os.environ.get("FLIGHT_NEXUS_DATA_DIR",
                              str(Path(__file__).resolve().parents[2] / "private-user-data")))
                              / "head-tracker" / "accela_qa_settings.json")
        self._load_accela_qa_settings()
        for value in (self.accela_mode, self.accela_smoothing,
                      self.accela_yaw_gain, self.accela_pitch_gain, self.face_box_offset_y):
            value.trace_add("write", self._save_accela_qa_settings)
        self.yaw_gain = tk.DoubleVar(value=1.0)
        self.smoothness = tk.DoubleVar(value=7.0)
        self.anti_jitter = tk.DoubleVar(value=0.0)
        self.pitch_stability = tk.DoubleVar(value=0.0)
        self.center_deadzone = tk.DoubleVar(value=4.0)
        self.head_sensitivity = tk.DoubleVar(value=1.0)
        self.yaw_curve_strength = tk.DoubleVar(value=0.4)
        self.pitch_curve_strength = tk.DoubleVar(value=0.35)
        self.pitch_readout = ''
        self.pose_estimator = MediaPipePoseEstimator(__import__('head_privacy').model_path())
        self.ft_writer = None
        self.last_face_update_at = 0.0
        self.available_sticks = joystick_devices()
        self.binding_path = Path(os.environ.get('FLIGHT_NEXUS_DATA_DIR',str(Path(__file__).resolve().parents[2] / 'private-user-data'))) / 'head-tracker' / 'recenter_binding.json'
        self.recenter_binding = None
        self.recenter_button_number = None
        if self.binding_path.exists():
            try:
                candidate = json.loads(self.binding_path.read_text(encoding='utf-8'))
                device = int(candidate['winmm_device_id'])
                button = int(candidate['physical_button_number'])
                if 1 <= button <= 32 and any(i == device and button <= count
                                              for i, _, count in self.available_sticks):
                    self.recenter_binding = device
                    self.recenter_button_number = button
            except (OSError, ValueError, KeyError, TypeError):
                pass
        self.bind_until = 0.0
        self.last_button_masks = {}
        self.polling_job = None
        self.keyboard_reader = KeyReader()
        self.keyboard_recenter_binding = read_keyboard()
        self.last_keyboard_active = self.keyboard_reader.active(self.keyboard_recenter_binding)
        self.root.title("Flight Nexus | Independent Axis Strength v20")
        self.root.configure(bg=BG)
        self.root.geometry("1060x970")
        self.root.minsize(850, 820)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        tk.Label(root, text="FLIGHT NEXUS  /  LIVE FACE TRACKING", bg=BG,
                 fg=TEXT, font=("Segoe UI Semibold", 16)).pack(pady=(16, 3))
        tk.Label(root, text="MediaPipe Face Landmarker (isolated QA backend)  •  Center calibration  •  Output OFF by default",
                 bg=BG, fg=MUTED, font=("Segoe UI", 10)).pack(pady=(0, 12))

        self.video = tk.Label(self.video_parent, text="Camera is off",
                              bg="#0a111a", fg=MUTED, font=("Segoe UI", 15),
                              width=60 if self.embedded_fixed_video else 90,
                              height=12 if self.embedded_fixed_video else 25)
        self.video.pack(padx=14 if not self.embedded_fixed_video else 6,
                        fill="both", expand=not self.embedded_fixed_video)

        panel = tk.Frame(self.diagnostics_parent, bg=SURFACE, padx=14, pady=10)
        panel.pack(fill="x", padx=14, pady=(10, 8))
        self.status = tk.StringVar(value="Camera is off.")
        self.status_label = tk.Label(panel, textvariable=self.status, bg=SURFACE, fg=WARN,
                                     anchor="w", font=("Segoe UI Semibold", 11))
        self.status_label.pack(fill="x")
        self.fps_var = tk.StringVar(value="Frame rate: —   |   Face lock: —")
        tk.Label(panel, textvariable=self.fps_var, bg=SURFACE, fg=MUTED,
                 anchor="w", font=("Segoe UI", 10)).pack(fill="x", pady=(3, 7))
        self.axis_vars = []
        bar_frame = tk.Frame(panel, bg=SURFACE)
        bar_frame.pack(fill="x")
        for i, label in enumerate(("YAW  •  left / right", "PITCH  •  up / down", "ROLL  •  OFF")):
            row = tk.Frame(bar_frame, bg=SURFACE)
            row.pack(fill="x", pady=3)
            tk.Label(row, text=label, width=22, anchor="w", bg=SURFACE, fg=TEXT,
                     font=("Segoe UI", 11)).pack(side="left")
            v = tk.StringVar(value="—")
            self.axis_vars.append(v)
            tk.Label(row, textvariable=v, width=11, anchor="e", bg=SURFACE, fg=GOOD,
                     font=("Consolas", 12, "bold")).pack(side="left", padx=9)
            canvas = tk.Canvas(row, height=13, bg="#111a25", bd=0, highlightthickness=0)
            canvas.pack(side="left", fill="x", expand=True, padx=(10, 0))
            # Bar is redrawn with size-aware dimensions.
            canvas.bind("<Configure>", lambda event, axis=i, c=canvas: self.paint_bar(c, self.last_target[axis] if self.last_target is not None else 0))
            setattr(self, "bar_" + str(i), canvas)
        # Separate opt-in alternative to the legacy multi-stage motion path.
        accela_controls = tk.Frame(self.settings_parent, bg=SURFACE, padx=10, pady=5)
        accela_controls.pack(fill="x", padx=14, pady=(3,6))
        tk.Label(accela_controls, text="TRACKING FILTER (Accela / Legacy)",
                 bg=SURFACE, fg=GOOD, font=("Segoe UI Semibold", 10)).pack(anchor="w")
        choose = tk.Frame(accela_controls, bg=SURFACE)
        choose.pack(fill="x")
        tk.Label(choose,text="Engine",bg=SURFACE,fg=TEXT).pack(side="left")
        tk.OptionMenu(choose, self.accela_mode, "Accela", "Legacy",
                      command=self._accela_mode_changed).pack(side="left",padx=(5,17))
        tk.Label(choose,text="Preset",bg=SURFACE,fg=TEXT).pack(side="left")
        tk.OptionMenu(choose, self.accela_preset, "Responsive", "Balanced", "Smooth",
                      command=self._accela_preset_changed).pack(side="left",padx=5)
        tk.Label(choose,text="Presets: 1.1 / 1.3 / 1.8; live slider overrides",
                 bg=SURFACE,fg=MUTED).pack(side="left",padx=(8,0))
        slider = tk.Frame(accela_controls,bg=SURFACE)
        slider.pack(fill="x")
        tk.Label(slider,text="Accela smoothing",bg=SURFACE,fg=TEXT).pack(side="left")
        tk.Scale(slider,from_=0.8,to=2.3,resolution=0.1,orient="horizontal",
                 variable=self.accela_smoothing,length=190,bg=SURFACE,fg=TEXT,
                 highlightthickness=0,troughcolor="#111a25").pack(side="left",padx=(5,16))
        tk.Label(slider,text="Yaw gain",bg=SURFACE,fg=TEXT).pack(side="left")
        tk.Scale(slider,from_=0.8,to=3.0,resolution=0.1,orient="horizontal",
                 variable=self.accela_yaw_gain,length=140,bg=SURFACE,fg=TEXT,
                 highlightthickness=0,troughcolor="#111a25").pack(side="left",padx=(5,14))
        tk.Label(slider,text="Pitch gain",bg=SURFACE,fg=TEXT).pack(side="left")
        tk.Scale(slider,from_=0.8,to=3.0,resolution=0.1,orient="horizontal",
                 variable=self.accela_pitch_gain,length=140,bg=SURFACE,fg=TEXT,
                 highlightthickness=0,troughcolor="#111a25").pack(side="left",padx=5)
        tk.Label(accela_controls,text="Accela bypasses old smoothing/curves; legacy controls below remain intact.",
                 bg=SURFACE,fg=MUTED,font=("Segoe UI",9)).pack(anchor="w")
        # Preview-only offset corrects camera/display alignment without moving tracked pose.
        align_row = tk.Frame(self.settings_parent,bg=SURFACE,padx=12,pady=4)
        align_row.pack(fill="x",padx=14,pady=(0,5))
        tk.Label(align_row,text="FACE BOX ALIGNMENT (preview only)",
                 bg=SURFACE,fg=TEXT).pack(side="left")
        tk.Scale(align_row,from_=-2.0,to=2.0,resolution=.05,
                 variable=self.face_box_offset_y,orient="horizontal",
                 label="Vertical (face-height units)",length=220,
                 bg=SURFACE,fg=TEXT,highlightthickness=0,
                 troughcolor="#111a25").pack(side="left",padx=12)
        tk.Button(align_row,text="Reset box position",
                  command=lambda:self.face_box_offset_y.set(0.0),
                  bg="#31455c",fg="#ffffff").pack(side="left")
        strength_row = tk.Frame(self.settings_parent, bg=SURFACE)
        strength_row.pack(fill="x", padx=14, pady=(4, 5))
        tk.Label(strength_row, text="LEFT / RIGHT STRENGTH", bg=SURFACE, fg=TEXT,
                 font=("Segoe UI", 9)).pack(side="left", padx=(10, 4))
        tk.Scale(strength_row, from_=0.5, to=2.0, resolution=0.1, orient="horizontal",
                 variable=self.yaw_gain, length=180, bg=SURFACE, fg=TEXT,
                 highlightthickness=0, showvalue=True, troughcolor="#111a25",
                 font=("Segoe UI", 8)).pack(side="left", padx=(0, 17))
        tk.Label(strength_row, text="UP / DOWN STRENGTH", bg=SURFACE, fg=TEXT,
                 font=("Segoe UI", 9)).pack(side="left", padx=(0, 4))
        tk.Scale(strength_row, from_=0.5, to=4.0, resolution=0.1, orient="horizontal",
                 variable=self.pitch_gain, length=180, bg=SURFACE, fg=TEXT,
                 highlightthickness=0, showvalue=True, troughcolor="#111a25",
                 font=("Segoe UI", 8)).pack(side="left", padx=(0, 12))
        tk.Label(strength_row, text="1.0 = v19 strength", bg=SURFACE, fg=MUTED,
                 font=("Segoe UI", 9)).pack(side="left", padx=(4, 8))
        tune = tk.Frame(self.settings_parent, bg=SURFACE)
        tune.pack(fill="x", padx=14, pady=(4, 5))
        tk.Label(tune, text="SMOOTHNESS", bg=SURFACE, fg=TEXT,
                 font=("Segoe UI", 9)).pack(side="left")
        tk.Scale(tune, from_=1.0, to=10.0, resolution=1.0, orient="horizontal",
                 variable=self.smoothness, length=185, bg=SURFACE, fg=TEXT,
                 highlightthickness=0, troughcolor="#111a25",
                 font=("Segoe UI", 8)).pack(side="left", padx=(5, 8))
        tk.Label(tune, text="Higher = steadier", bg=SURFACE, fg=MUTED,
                 font=("Segoe UI", 9)).pack(side="left", padx=(0, 8))
        jitter = tk.Frame(self.settings_parent, bg=SURFACE)
        jitter.pack(fill="x", padx=14, pady=(0, 6))
        tk.Label(jitter, text="ANTI-JITTER / CORNER STABILITY", bg=SURFACE, fg=TEXT,
                 font=("Segoe UI", 9)).pack(anchor="w")
        tk.Scale(jitter, from_=0., to=10., resolution=1., orient="horizontal",
                 variable=self.anti_jitter, length=185, bg=SURFACE, fg=TEXT,
                 highlightthickness=0, troughcolor="#111a25",
                 font=("Segoe UI", 8)).pack(fill="x")
        tk.Label(jitter, text="0 = original tracking | 4 = suggested | higher = steadier corners and recovery",
                 bg=SURFACE, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w")
        pitch_tune = tk.Frame(self.settings_parent, bg=SURFACE)
        pitch_tune.pack(fill="x", padx=14, pady=(0, 6))
        tk.Label(pitch_tune, text="PITCH STABILITY", bg=SURFACE, fg=TEXT,
                 font=("Segoe UI", 9)).pack(anchor="w")
        tk.Scale(pitch_tune, from_=0., to=10., resolution=1., orient="horizontal",
                 variable=self.pitch_stability, length=185, bg=SURFACE, fg=TEXT,
                 highlightthickness=0, troughcolor="#111a25", font=("Segoe UI", 8)).pack(fill="x")
        tk.Label(pitch_tune, text="0 = original | 5 = suggested | reduces vertical bounce at tilted angles",
                 bg=SURFACE, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w")
        center_tune = tk.Frame(self.settings_parent, bg=SURFACE)
        center_tune.pack(fill="x", padx=14, pady=(0, 6))
        tk.Label(center_tune, text="CENTER DEADZONE (°)", bg=SURFACE, fg=TEXT,
                 font=("Segoe UI", 9)).pack(side="left", padx=(10, 7))
        tk.Scale(center_tune, from_=0.5, to=12.0, resolution=0.5, orient="horizontal",
                 variable=self.center_deadzone, length=250, bg=SURFACE, fg=TEXT,
                 highlightthickness=0, troughcolor="#111a25",
                 font=("Segoe UI", 9)).pack(side="left", padx=(0, 12))
        self.center_state = tk.StringVar(value="CENTER LOCK: YAW ZERO | PITCH ZERO")
        tk.Label(center_tune, textvariable=self.center_state, bg=SURFACE, fg=GOOD,
                 font=("Segoe UI Semibold", 9)).pack(side="left", padx=(4, 8))
        response_tune = tk.Frame(self.settings_parent, bg=SURFACE)
        response_tune.pack(fill="x", padx=14, pady=(0, 6))
        tk.Label(response_tune, text="OVERALL SENSITIVITY (BOTH)",
                 bg=SURFACE, fg=TEXT, font=("Segoe UI", 9)).pack(side="left", padx=(10, 8))
        tk.Scale(response_tune, from_=0.5, to=2.0, resolution=0.1,
                 orient="horizontal", variable=self.head_sensitivity,
                 length=230, bg=SURFACE, fg=TEXT, highlightthickness=0,
                 troughcolor="#111a25", font=("Segoe UI", 9)).pack(side="left")
        tk.Label(response_tune,
                 text="Farther from center = farther view angle (not continuous spin)",
                 bg=SURFACE, fg=MUTED, font=("Segoe UI", 9)).pack(side="left", padx=(12, 8))
        yaw_tune = tk.Frame(self.settings_parent, bg=SURFACE)
        yaw_tune.pack(fill="x", padx=14, pady=(0, 6))
        tk.Label(yaw_tune, text="LEFT / RIGHT CURVE",
                 bg=SURFACE, fg=TEXT, font=("Segoe UI", 9)).pack(side="left", padx=(10, 9))
        tk.Scale(yaw_tune, from_=0.0, to=1.0, resolution=0.05,
                 orient="horizontal", variable=self.yaw_curve_strength,
                 length=290, bg=SURFACE, fg=TEXT, highlightthickness=0,
                 troughcolor="#111a25", font=("Segoe UI", 9)).pack(side="left")
        tk.Label(yaw_tune, text="0 = Original v17  •  0.4 = Gentle ease  •  1 = Strong cinematic curve",
                 bg=SURFACE, fg=MUTED, font=("Segoe UI", 9)).pack(side="left", padx=(14, 8))
        pitch_tune = tk.Frame(self.settings_parent, bg=SURFACE)
        pitch_tune.pack(fill="x", padx=14, pady=(0, 6))
        tk.Label(pitch_tune, text="UP / DOWN CURVE",
                 bg=SURFACE, fg=TEXT, font=("Segoe UI", 9)).pack(side="left", padx=(10, 9))
        tk.Scale(pitch_tune, from_=0.0, to=1.0, resolution=0.05,
                 orient="horizontal", variable=self.pitch_curve_strength,
                 length=290, bg=SURFACE, fg=TEXT, highlightthickness=0,
                 troughcolor="#111a25", font=("Segoe UI", 9)).pack(side="left")
        tk.Label(pitch_tune,
                 text="0 = v17 pitch  •  0.35 = Gentle curve  •  1 = Strong S-curve",
                 bg=SURFACE, fg=MUTED, font=("Segoe UI", 9)).pack(side="left", padx=(14, 8))
        # v28 local QA: view-only live curve response alongside existing MediaPipe controls.
        CurvePreview(self.settings_parent, self.yaw_curve_strength, self.pitch_curve_strength,
                     bg=SURFACE, fg=TEXT).pack(fill="x", padx=14, pady=(0, 8))
        controls = tk.Frame(self.diagnostics_parent, bg=BG)
        controls.pack(fill="x", padx=14, pady=(0, 7))
        tk.Button(controls, text="Start camera", command=self.start, bg="#316b56", fg="#ffffff",
                  activebackground="#397e65", relief="flat", font=("Segoe UI Semibold", 11),
                  padx=16, pady=9).pack(side="left", padx=(0, 10))
        tk.Button(controls, text="Recenter", command=self.recenter, bg="#31455c", fg="#ffffff",
                  activebackground="#415e7d", relief="flat", font=("Segoe UI Semibold", 11),
                  padx=16, pady=9).pack(side="left", padx=(0, 10))
        tk.Button(controls, text="GAME OUTPUT ON", command=self.enable_game_output, bg="#275e7b", fg="#ffffff",
                  activebackground="#317b9e", relief="flat", font=("Segoe UI Semibold", 9),
                  padx=9, pady=9).pack(side="left", padx=(0, 8))
        tk.Button(controls, text="GAME OUTPUT OFF", command=self.disable_game_output, bg="#513c5b", fg="#ffffff",
                  activebackground="#65496f", relief="flat", font=("Segoe UI Semibold", 9),
                  padx=9, pady=9).pack(side="left", padx=(0, 8))
        tk.Button(controls, text="STOP CAMERA", command=self.stop, bg="#a83b46", fg="#ffffff",
                  activebackground="#c34651", relief="flat", font=("Segoe UI Semibold", 11),
                  padx=16, pady=9).pack(side="right")
        self.game_output_status = tk.StringVar(value="GAME OUTPUT: OFF  |  V20 independent yaw / pitch strength and curves; roll OFF")
        tk.Label(self.diagnostics_parent, textvariable=self.game_output_status, fg=WARN, bg=BG,
                 font=("Segoe UI Semibold", 10)).pack(fill="x", padx=15, pady=(0, 8))
        self.binding_status = tk.StringVar(value=(
            "Stick Recenter: device %d / button %d" % (self.recenter_binding, self.recenter_button_number)
            if self.recenter_binding is not None else "Stick Recenter: not bound; click Bind stick Recenter"))
        tk.Label(self.diagnostics_parent, textvariable=self.binding_status, bg=BG, fg=MUTED,
                 font=("Segoe UI", 9), anchor="w").pack(fill="x", padx=14, pady=(0, 5))
        if self.available_sticks:
            self.last_button_masks = {idx: (joystick_buttons(idx) or 0)
                                      for idx, _, _ in self.available_sticks}
        # Poll while tracking even without a joystick so keyboard hotkeys work in-game.
        self.reload_recenter_bindings()
        self.polling_job = root.after(30, self.poll_recenter_button)
        if auto_start:
            root.after(350, self.start)

    def _load_accela_qa_settings(self):
        if not self.accela_qa_path.exists():
            return
        try:
            vals=json.loads(self.accela_qa_path.read_text(encoding="utf-8"))
            if vals.get("schema") != 1: return
            mode=vals.get("mode")
            if mode in ("Accela","Legacy"): self.accela_mode.set(mode)
            for key, prop, lo, hi in (
                ("smoothing",self.accela_smoothing,.8,2.3),
                ("yaw_gain",self.accela_yaw_gain,.8,3.0),
                ("pitch_gain",self.accela_pitch_gain,.8,3.0),
                ("face_box_offset_y",self.face_box_offset_y,-2.0,2.0)):
                v=float(vals.get(key,prop.get()))
                if math.isfinite(v) and lo <= v <= hi: prop.set(v)
        except (ValueError,OSError,TypeError):
            pass

    def _save_accela_qa_settings(self,*_):
        try:
            vals={"schema":1,"mode":self.accela_mode.get(),
                  "smoothing":float(self.accela_smoothing.get()),
                  "yaw_gain":float(self.accela_yaw_gain.get()),
                  "pitch_gain":float(self.accela_pitch_gain.get()),
                  "face_box_offset_y":float(self.face_box_offset_y.get())}
            self.accela_qa_path.parent.mkdir(parents=True,exist_ok=True)
            temp=self.accela_qa_path.with_suffix(".tmp")
            temp.write_text(json.dumps(vals,indent=2),encoding="utf-8")
            temp.replace(self.accela_qa_path)
        except (OSError,ValueError,tk.TclError):
            pass

    def _accela_mode_changed(self, *_):
        self.accela_filter.reset()
        if self.cam is not None:
            self.recenter()

    def _accela_preset_changed(self, name):
        selected={"Responsive":1.1,"Balanced":1.3,"Smooth":1.8}
        self.accela_smoothing.set(selected[name])

    def enable_game_output(self):
        if self.ft_writer is not None:
            return
        if self.cam is None:
            self.game_output_status.set("GAME OUTPUT: OFF  |  Start camera first")
            return
        try:
            writer = FreeTrackWriter()
            writer.start()
            self.ft_writer = writer
            self.output_hold.reset()
            writer.send(0.0,0.0,0.0)  # Never pass old roll or calibration data.
            self.last_face_update_at = time.monotonic()
            self.game_output_status.set("GAME OUTPUT: ON  |  Yaw + pitch only; roll locked at zero")
            print("GAMETRACK_OUTPUT_ENABLED_LOCAL", flush=True)
        except Exception as exc:
            self.ft_writer = None
            self.game_output_status.set("GAME OUTPUT: FAILED  |  " + str(exc))
            print("GAMETRACK_OUTPUT_ENABLE_FAILED " + str(exc), flush=True)

    def disable_game_output(self):
        writer = self.ft_writer
        self.ft_writer = None
        if writer is not None:
            try:
                writer.close()
            except OSError:
                pass
            print("GAMETRACK_OUTPUT_DISABLED", flush=True)
        self.game_output_status.set("GAME OUTPUT: OFF  |  No pose sent to game")

    def deliver_pose(self, vals):
        if self.ft_writer is None:
            return
        try:
            safe_vals = (0.0 if self.center_locks[0] else float(vals[0]),
                         0.0 if self.center_locks[1] else float(vals[1]), 0.0)
            if self.accela_mode.get() == "Accela":
                # Match the proven isolated webcam/game QA: send filtered pose
                # directly, avoiding a second velocity/curve filter.
                target = safe_vals
                now = time.monotonic()
                self.output_hold.last = target
                self.output_hold.last_valid = now
                self.output_hold.last_update = now
            else:
                target = self.output_hold.update(safe_vals)
            # Do not ease toward zero indefinitely: send literal zeros.
            target = (0.0 if self.center_locks[0] else target[0],
                      0.0 if self.center_locks[1] else target[1], 0.0)
            if self.output_hold.last is not None:
                self.output_hold.last = target
            self.ft_writer.send(*target)
            self.last_face_update_at = time.monotonic()
        except Exception as exc:
            self.disable_game_output()
            self.game_output_status.set("GAME OUTPUT ERROR: " + str(exc))

    def _start_pose_trace(self):
        try:
            root=Path(os.environ['FLIGHT_NEXUS_DATA_DIR'])/'head-tracker'
            marker=root/'pose-debug.enabled'
            if not marker.is_file():return
            marker.unlink()
            self._pose_trace=(root/'pose-debug.csv',time.monotonic(),[])
        except OSError:pass

    def _trace_pose(self, now, yaw, pitch, adjusted, stable, mapped):
        # One small batch write every 20 samples; bounded to 45 seconds.
        path,start,rows=self._pose_trace
        elapsed=now-start
        rows.append((elapsed,yaw,pitch,float(adjusted[0]),float(adjusted[1]),
                     float(stable[0]),float(stable[1]),float(mapped[0]),float(mapped[1])))
        if len(rows)>=20 or elapsed>=45:
            try:
                first=not path.exists()
                with path.open('a',encoding='utf-8') as f:
                    if first:f.write('t,raw_yaw,raw_pitch,filtered_yaw,filtered_pitch,stable_yaw,stable_pitch,mapped_yaw,mapped_pitch\n')
                    for row in rows:f.write(','.join(f'{x:.4f}' for x in row)+'\n')
                rows.clear()
            except OSError:self._pose_trace=None;return
        if elapsed>=45:self._pose_trace=None

    def paint_bar(self, canvas, value):
        canvas.delete("all")
        w = max(canvas.winfo_width(), 40)
        h = max(canvas.winfo_height(), 12)
        center = w / 2
        canvas.create_line(center, 0, center, h, fill="#8291a3", width=1)
        val = float(np.clip(value, -75, 75))
        x = center + (val / 75.0) * (w / 2 - 4)
        canvas.create_rectangle(min(center, x), 2, max(center, x), h-2, fill=GOOD, outline="")

    def recenter(self):
        # Immediate neutral output; do not carry previous nonzero view through calibration.
        self.center = None
        self.need_recenter = False
        self.pose_estimator.reset()
        self.mapper.recenter()
        self.stabilizer.reset()
        self.accela_filter.reset()
        self.output_hold.reset()
        self.pitch_continuity.reset()
        self.pitch_hold.reset()
        self.pose_jump_guard.reset()
        self.outer_stability.reset()
        self.pitch_stability_filter.reset()
        self.side_yaw_damper.reset()
        self.yaw_curve.reset()
        self.center_zone.reset()
        self.center_locks = (True, True)
        self.center_state.set('CENTER LOCK: YAW ZERO | PITCH ZERO')
        self.last_target = (0., 0., 0.)
        if self.ft_writer is not None:
            try:
                self.ft_writer.send(0., 0., 0.)
            except Exception as exc:
                self.disable_game_output()
                self.status.set("Recenter output error: " + str(exc))
                return
        for i, val in enumerate(self.last_target):
            self.axis_vars[i].set(f"{val:+.1f}°")
            self.paint_bar(getattr(self, "bar_" + str(i)), val)
        self.status.set("CENTER ZEROED. Stay still for 12 frames to calibrate.")
        self.status_label.configure(fg=WARN)

    def reload_recenter_bindings(self):
        """Apply updated settings immediately, preserving currently-held button state."""
        saved = read_joystick()
        self.available_sticks = joystick_devices()
        if saved and any(i == saved["winmm_device_id"] and saved["physical_button_number"] <= count
                         for i, _, count in self.available_sticks):
            self.recenter_binding = saved["winmm_device_id"]
            self.recenter_button_number = saved["physical_button_number"]
        else:
            self.recenter_binding = None
            self.recenter_button_number = None
        self.last_button_masks = {idx: joystick_buttons(idx) or 0
                                  for idx, _, _ in self.available_sticks}
        self.keyboard_recenter_binding = read_keyboard()
        self.last_keyboard_active = self.keyboard_reader.active(self.keyboard_recenter_binding)
        joy_text = ("device %d / button %d" % (self.recenter_binding,
                     self.recenter_button_number) if self.recenter_binding is not None else "none")
        key_text = (format_keyboard(self.keyboard_recenter_binding)
                    if self.keyboard_recenter_binding else "none")
        self.binding_status.set("Recenter: joystick " + joy_text + " | keyboard " + key_text)

    def begin_recenter_binding(self):
        """Capture a real joystick button press without guessing an input device."""
        self.available_sticks = joystick_devices()
        if not self.available_sticks:
            self.binding_status.set("No joystick reported; reconnect it and try Bind again.")
            return
        self.last_button_masks = {idx: (joystick_buttons(idx) or 0)
                                  for idx, _, _ in self.available_sticks}
        self.bind_until = time.monotonic() + 12.0
        self.binding_status.set("Press the desired joystick Recenter button now (12 seconds).")
        if self.polling_job is None:
            self.polling_job = self.root.after(50, self.poll_recenter_button)

    def poll_recenter_button(self):
        self.polling_job = None
        if self.bind_until and time.monotonic() >= self.bind_until:
            self.bind_until = 0.0
            self.binding_status.set("Binding timed out; click Bind stick Recenter to retry.")
        for device, name, count in self.available_sticks:
            mask = joystick_buttons(device)
            if mask is None:
                continue
            previous = self.last_button_masks.get(device, mask)
            newly_pressed = mask & ~previous
            self.last_button_masks[device] = mask
            if self.bind_until and newly_pressed:
                for number in range(1, min(int(count), 32) + 1):
                    if newly_pressed & (1 << (number - 1)):
                        try:
                            self.binding_path.parent.mkdir(parents=True, exist_ok=True)
                            pending = self.binding_path.with_suffix(".tmp")
                            pending.write_text(json.dumps({
                                "schema": 1, "winmm_device_id": device,
                                "physical_button_number": number, "device_name": name
                            }, indent=2), encoding="utf-8")
                            pending.replace(self.binding_path)
                        except OSError as exc:
                            self.binding_status.set("Could not save Recenter binding: " + str(exc))
                            self.bind_until = 0.0
                            break
                        self.recenter_binding = device
                        self.recenter_button_number = number
                        self.bind_until = 0.0
                        self.binding_status.set(
                            "Stick Recenter bound: device %d / button %d" % (device, number))
                        break
            elif (not self.bind_until and self.recenter_binding == device
                  and self.recenter_button_number is not None
                  and newly_pressed & (1 << (self.recenter_button_number - 1))
                  and self.cam is not None):
                self.recenter()
                self.binding_status.set(
                    "Stick Recenter triggered: device %d / button %d" %
                    (device, self.recenter_button_number))
                print("JOYSTICK_RECENTER_TRIGGERED device=%d button=%d" %
                      (device, self.recenter_button_number), flush=True)
        key_active = self.keyboard_reader.active(self.keyboard_recenter_binding)
        if (key_active and not self.last_keyboard_active and self.cam is not None
                and not self.bind_until):
            self.recenter()
            self.binding_status.set("Keyboard Recenter triggered: " +
                                    format_keyboard(self.keyboard_recenter_binding))
        self.last_keyboard_active = key_active
        if self.root.winfo_exists():
            self.polling_job = self.root.after(30, self.poll_recenter_button)

    def start(self):
        from head_privacy import require
        require()
        if self.cam is not None:
            return
        try:
            self.cam = cv2.VideoCapture(self.camera_index, cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY)
            if not self.cam.isOpened():
                self.cam.release()
                self.cam = None
                raise RuntimeError("Camera did not open. It may be in use by another app.")
            self.started = time.monotonic()
            self.frame_count = self.lock_count = 0
            self.last_frame_at = None
            self.center = None
            self.filtered[:] = 0
            self.pose_estimator.reset()
            self.mapper.recenter()
            self.stabilizer.reset()
            self.accela_filter.reset()
            self.output_hold.reset()
            self.pitch_continuity.reset()
            self.pitch_hold.reset()
            self.pose_jump_guard.reset()
            self.outer_stability.reset()
            self.pitch_stability_filter.reset()
            self.side_yaw_damper.reset()
            self.yaw_curve.reset()
            self.center_zone.reset()
            self.center_locks = (True, True)
            self.center_state.set('CENTER LOCK: YAW ZERO | PITCH ZERO')
            self.miss_streak = self.miss_total = self.max_miss_streak = 0
            self.pitch_readout = ''
            self.need_recenter = False
            self.status.set("Camera live. Look straight ahead to set center.")
            self.status_label.configure(fg=GOOD)
            self.root.after(10, self.update)
        except Exception as exc:
            self.stop()
            self.status.set("Camera unavailable: " + str(exc))
            self.status_label.configure(fg=BAD)

    def update(self):
        if self.cam is None:
            return
        # Continuous sessions: no elapsed-time timeout. Only explicit Stop,
        # a camera read failure, or application close ends this stream.
        ok, frame = self.cam.read()
        if not ok:
            self.stop()
            self.status.set("Camera stopped: unable to read a frame.")
            self.status_label.configure(fg=BAD)
            return
        self.frame_count += 1
        h, w = frame.shape[:2]
        pose = self.pose_estimator.update(frame)
        if True:  # Network pose model controls acquisition; no extra YuNet detector.
            preview_face_roi = tuple(int(round(z)) for z in (self.pose_estimator.roi or (0,0,0,0)))
            if pose is not None:
                self.lock_count += 1
                self.miss_streak = 0
                if self.center is None or self.need_recenter:
                    self.center = True
                    self.mapper.recenter()
                    self.stabilizer.reset()
                    self.accela_filter.reset()
                    self.output_hold.reset()
                    self.pitch_continuity.reset()
                    self.pitch_hold.reset()
                    self.pose_jump_guard.reset()
                    self.outer_stability.reset()
                    self.pitch_stability_filter.reset()
                    self.side_yaw_damper.reset()
                    self.yaw_curve.reset()
                    self.center_zone.reset()
                    self.center_locks = (True, True)
                    self.need_recenter = False
                    print('HEAD_CENTER_CALIBRATED (rotation-matrix relative pose)', flush=True)
                # PoseEstimator returns pitch,yaw,roll. First stabilize RAW angles
                # to prevent the game's sensitivity curves from magnifying noise.
                now_pose = time.monotonic()
                raw_axes = np.array([pose[1], pose[0], pose[2]], dtype=float)
                measured_pitch = float(raw_axes[1])
                measured_yaw = float(raw_axes[0])
                if self.accela_mode.get() == "Accela":
                    # Accela is ALTERNATIVE pipeline; don't stack legacy filters.
                    self.accela_filter.rotation_smoothing = float(self.accela_smoothing.get())
                    f = self.accela_filter.update(
                        (0.,0.,0.,measured_yaw,measured_pitch,0.), now_pose)
                    y,p,_=game_orientation(float(f[3]),float(f[4]),0.)
                    vals=np.array((float(np.clip(y*self.accela_yaw_gain.get(),-135.,135.)),
                                   float(np.clip(p*self.accela_pitch_gain.get(),-85.,85.)),
                                   0.), dtype=float)
                    self.center_locks=(False,False)
                    self.center_state.set("CENTER: ACCELA FILTER")
                    adjusted=np.array((f[3],f[4]),dtype=float)
                    stable_axes=np.array((f[3],f[4],0.),dtype=float)
                    self.pitch_readout=(f"Raw yaw {measured_yaw:+.1f} | pitch {measured_pitch:+.1f}° | "
                                        f"Accela {f[3]:+.1f}/{f[4]:+.1f}° | "
                                        f"game {vals[0]:+.1f}/{vals[1]:+.1f}°")
                else:
                    adjusted = self.outer_stability.update(raw_axes[:2], now_pose, self.anti_jitter.get())
                    adjusted[1] = self.pitch_stability_filter.update(adjusted[0], adjusted[1], now_pose, self.pitch_stability.get())
                    protected = self.pose_jump_guard.update(adjusted,now_pose)
                    raw_axes[:2] = protected
                    stable_axes = self.stabilizer.update(
                        raw_axes, now_pose, smoothness=float(self.smoothness.get()))
                    stable_axes[0] = self.side_yaw_damper.update(float(stable_axes[0]), now_pose)
                    (yaw_safe, pitch_safe), self.center_locks = self.center_zone.update(
                        float(stable_axes[0]), float(stable_axes[1]),
                        float(self.center_deadzone.get()))
                    pitch = pitch_safe * float(self.pitch_gain.get())
                    vals = np.array(self.mapper.update(
                        yaw_safe, pitch, 0.0,
                        sensitivity=float(self.head_sensitivity.get()),
                        deadzone=float(self.center_deadzone.get())))
                    # One exact-zero center gate for both axes; no old spline acceleration.
                    for i in range(2):
                        if self.center_locks[i]:
                            vals[i] = 0.0
                    vals = np.array(game_orientation(*vals))
                    # Yaw gets its v18 S-curve and easing; pitch gets a separate S-curve.
                    yaw_strength = float(self.yaw_gain.get())
                    vals[0] = self.yaw_curve.update(
                        float(vals[0])*yaw_strength, now_pose,
                        strength=float(self.yaw_curve_strength.get()),
                        max_degrees=min(178.5,105.0*float(self.head_sensitivity.get())*yaw_strength),
                        center_locked=bool(self.center_locks[0]))
                    # Bound game-facing yaw so high sensitivity cannot wrap the view.
                    vals[0] = float(np.clip(vals[0], -170.0, 170.0))
                    if self.center_locks[1]:
                        self.pitch_continuity.reset()
                        vals[1] = self.pitch_hold.update(0.0, now_pose, centered=True)
                    else:
                        # Curve pitch before v17's proven time filter + held-angle stabilizer.
                        mapped_pitch = curved_yaw(
                            float(vals[1]),
                            strength=float(self.pitch_curve_strength.get()),
                            max_degrees=min(105.0, 62.0 * float(self.head_sensitivity.get()) * float(self.pitch_gain.get())))
                        continuous_pitch = self.pitch_continuity.update(mapped_pitch, now_pose)
                        vals[1] = self.pitch_hold.update(continuous_pitch, now_pose)
                    vals[2] = 0.0  # ROLL disabled at every output stage
                    self.center_state.set(
                        "CENTER LOCK: YAW " + ("ZERO" if self.center_locks[0] else "ACTIVE")
                        + " | PITCH " + ("ZERO" if self.center_locks[1] else "ACTIVE"))
                    self.pitch_readout = (f"Raw yaw {measured_yaw:+.1f} | raw pitch {measured_pitch:+.1f} | protected {raw_axes[1]:+.1f}°  "
                                          f"stable {stable_axes[1]:+.1f}°  "
                                          f"game {vals[1]:+.1f}°")
                self.deliver_pose(vals)
                # Owner-local, opt-in bounded numeric trace. Never saves images.
                if getattr(self,'_pose_trace',None) is not None:
                    self._trace_pose(now_pose,measured_yaw,measured_pitch,adjusted,stable_axes,vals)
                elif not getattr(self,'_pose_trace_checked',False):
                    self._pose_trace_checked=True
                    self._start_pose_trace()
                self.last_target = vals
                for i, val in enumerate(vals):
                    self.axis_vars[i].set(f"{val:+.1f}°")
                    self.paint_bar(getattr(self, "bar_" + str(i)), val)
                self.status.set("Face detected. Move slowly and watch the numbers.")
                self.status_label.configure(fg=GOOD)
            else:
                self.outer_stability.note_missing()
                self.miss_total += 1
                self.miss_streak += 1
                self.max_miss_streak = max(self.max_miss_streak,self.miss_streak)
                self.status.set("MediaPipe: " + (self.pose_estimator.last_error or "Awaiting centered calibration"))
                self.status_label.configure(fg=WARN)
        else:
            self.status.set("Face lost. Face the webcam to reacquire.")
            self.status_label.configure(fg=WARN)
        now = time.monotonic()
        # During short landmark/PnP gaps hold a stable view. After 0.75s,
        # gradually recenter rather than snapping to neutral in one frame.
        if self.ft_writer is not None and now - self.last_face_update_at > 0.12:
            try:
                lost_pose = self.output_hold.update(None, now)
                safe_lost = (0.0 if self.center_locks[0] else lost_pose[0],
                             0.0 if self.center_locks[1] else lost_pose[1], 0.0)
                if self.output_hold.last is not None:
                    self.output_hold.last = safe_lost
                self.ft_writer.send(*safe_lost)
            except Exception:
                self.disable_game_output()
        if self.last_frame_at is not None:
            instant = 1.0 / max(now-self.last_frame_at, 0.001)
            self.fps = 0.9*self.fps + 0.1*instant if self.fps else instant
        self.last_frame_at = now
        self.fps_var.set(f"Frame rate: {self.fps:.1f} fps | Held jump frames: {self.pose_jump_guard.spikes_held} | Anti-jitter holds: {self.outer_stability.held} | Pitch stability holds: {self.pitch_stability_filter.held} | Pitch holds: {self.pitch_hold.held_frames} | Tracking gaps: {self.miss_total}/{self.frame_count} (max streak {self.max_miss_streak}) | {self.pitch_readout} | Continuous until Stop")
        # Private preview: never process or render camera pixels into the UI.
        # Pose calculation and FreeTrack output above continue unchanged.
        if getattr(self, 'privacy_hidden', False):
            self.root.after(16,self.update)
            return
        # Restore a local in-app live preview. No webcam frames are recorded.
        # Tracking/core math and the unlimited session remain unchanged.
        target_w, target_h = min(w, self.preview_max_width), min(h, self.preview_max_height)
        scale = min(target_w/w, target_h/h, 1.0)
        scaled_w, scaled_h = max(1, int(w*scale)), max(1, int(h*scale))
        # Overlay belongs only on the UI picture, after pose estimation and
        # FreeTrack output. Never draw on frames used by the tracker model.
        display_frame = frame.copy()
        draw_face_lock_overlay(display_frame, preview_face_roi, pose is not None,
                               vertical_offset=self.face_box_offset_y.get())
        rgb = cv2.cvtColor(cv2.resize(display_frame, (scaled_w, scaled_h)), cv2.COLOR_BGR2RGB)
        self.photo = ImageTk.PhotoImage(Image.fromarray(rgb))
        self.video.config(image=self.photo, text="", width=scaled_w, height=scaled_h)
        self.root.after(16, self.update)

    def stop(self):
        self.disable_game_output()
        if self.cam is not None:
            self.cam.release()
            self.cam = None
        self.video.config(image="", text="Camera is off",
                          width=60 if self.embedded_fixed_video else 90,
                          height=12 if self.embedded_fixed_video else 25)
        self.photo = None
        self.status.set("Camera stopped and released.")
        self.status_label.configure(fg=WARN)

    def close(self):
        if self.polling_job is not None:
            self.root.after_cancel(self.polling_job)
            self.polling_job = None
        self.stop()
        self.pose_estimator.close()
        self.root.destroy()


def main():
    p = argparse.ArgumentParser(description="Flight Nexus local visual face-tracking preview")
    p.add_argument("--camera", type=int, default=0)
    p.add_argument("--seconds", type=int, default=180)
    p.add_argument("--no-autostart", action="store_true")
    args = p.parse_args()
    if not 10 <= args.seconds <= 600:
        p.error("--seconds must be 10..600")
    root = tk.Tk()
    Preview(root, args.camera, args.seconds, not args.no_autostart)
    root.mainloop()


if __name__ == "__main__":
    main()
