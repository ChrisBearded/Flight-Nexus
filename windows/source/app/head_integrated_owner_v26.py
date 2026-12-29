"""Flight Nexus head tracker v20, fully embedded in its Head Tracker tab.

Standalone v20 source and working RC2/QA package remain unchanged. Only this
local development application uses the embedded presentation. Model weights are embedded in the isolated MediaPipe QA payload,
not fetched from the owner's OpenTrack installation.
"""
import json
import os
import math
import sys
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Thread

import dashboard as base
from recenter_bindings_v28 import RecenterBindingEditor
from camera_device_picker import (MAX_CAMERA_INDEX, camera_label, camera_from_label,
                                  load_camera_index, save_camera_index,
                                  find_available_cameras)

STAGE = Path(__file__).resolve().parent
TRACKER_DIR = STAGE / "head_custom_v26"
BASELINE = TRACKER_DIR / "baseline-v20.json"
SETTINGS = Path(os.environ.get("FLIGHT_NEXUS_DATA_DIR", str(STAGE.parent / "private-user-data"))) / "head-tracker" / "profile.json"
CAMERA_SELECTION = SETTINGS.parent / "camera_selection.json"
CONTROLS = ("yaw_gain", "pitch_gain", "smoothness", "center_deadzone",
            "head_sensitivity", "yaw_curve_strength", "pitch_curve_strength", "anti_jitter", "pitch_stability")
LIMITS = {"yaw_gain": (.5, 2.), "pitch_gain": (.5, 4.),
          "smoothness": (1., 10.), "center_deadzone": (.5, 12.),
          "head_sensitivity": (.5, 2.),
          "yaw_curve_strength": (0., 1.), "pitch_curve_strength": (0., 1.), "anti_jitter": (0., 10.), "pitch_stability": (0., 10.)}

def valid_profile(path):
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if doc.get("schema") != 1 or doc.get("roll_enabled") is not False:
        raise ValueError("Unexpected tracker profile or roll mode")
    vals = doc["settings"]
    for key in CONTROLS:
        value = float(vals.get(key, 0.) if key in ("anti_jitter", "pitch_stability") else vals[key])
        lo, hi = LIMITS[key]
        if not math.isfinite(value) or not lo <= value <= hi:
            raise ValueError("Invalid " + key)
    return {k: float(vals.get(k, 0.) if k in ("anti_jitter", "pitch_stability") else vals[k]) for k in CONTROLS}

def get_profile():
    if SETTINGS.is_file():
        try:
            return valid_profile(SETTINGS), "Saved local profile"
        except (ValueError, OSError, KeyError, TypeError):
            pass
    return valid_profile(BASELINE), "Captured v20 baseline"

def preview_type():
    if not (TRACKER_DIR / "tracking_core_v26.py").is_file():
        raise FileNotFoundError("Installed local owner v26 tracker source is missing")
    if str(TRACKER_DIR) not in sys.path:
        sys.path.insert(0, str(TRACKER_DIR))
    from tracking_core_v26 import Preview
    class EmbeddedPreview(Preview):
        def start(self):
            # User-approved workflow: Start Camera also activates FreeTrack.
            # Never start game output if the camera failed to open, and do not
            # undo a manual Game Output OFF while the camera remains running.
            if self.cam is not None:
                return
            super().start()
            if self.cam is not None and self.ft_writer is None:
                self.enable_game_output()  # Sends zero while center calibrates.
        def stop(self):
            super().stop()
            # Standalone uses a tall empty video label; keep the in-tab view compact.
            try:
                if self.video.winfo_exists():
                    self.video.configure(width=56, height=12)
            except tk.TclError:
                pass
    return EmbeddedPreview

class EmbeddedRoot(tk.Frame):
    """Tk master that keeps Preview's native Tk controls INSIDE the tab.

    The standalone Preview assumes top-level window settings. Those calls are
    intentionally inert here; its other Tk operations use this actual Frame.
    Preview.close() destroys only this embedded Frame, not the whole dashboard.
    """
    def title(self, *_):
        return None
    def geometry(self, *_):
        return None
    def minsize(self, *_):
        return None
    def protocol(self, *_):
        return None

class HeadPage:
    def __init__(self, app, parent):
        self.app = app
        self.parent = parent
        self.proc = None                  # Old Qt/OpenTrack engine is not spawned.
        self.waiting = False
        self.pending_start = False
        self.path = STAGE
        self.state = tk.StringVar(master=app.root, value="TRACKING OFF")
        self.info = tk.StringVar(master=app.root,
                value="Embedded MediaPipe v26 QA | Camera OFF | Game Output OFF")
        self.preview = None
        self.camera_index = load_camera_index(CAMERA_SELECTION)
        self.camera_var = tk.StringVar(master=app.root, value=camera_label(self.camera_index))
        self.camera_note = tk.StringVar(master=app.root,
            value="Choose a camera before starting; Find Cameras checks connected devices.")
        self._camera_scan_queue = SimpleQueue()
        self._camera_scanning = False
        self._camera_scan_job = None
        self._poll_job = None
        self._last_runtime_state = None
        self.recenter_editor = None

        shell = tk.Frame(parent, bg=base.PANEL, padx=8, pady=8)
        shell.pack(fill="both", expand=True)
        self.shell = shell
        top = tk.Frame(shell, bg=base.PANEL)
        top.pack(fill="x", pady=(0, 6))
        app.label(top, "FLIGHT NEXUS / LIVE HEAD TRACKING", 17, base.CYAN, True).pack(side="left")
        tk.Label(top, textvariable=self.state, bg=base.PANEL, fg=base.GREEN,
                 font=("Segoe UI", 11, "bold")).pack(side="right", padx=8)
        tk.Label(shell, textvariable=self.info, bg=base.PANEL, fg=base.TEXT,
                 justify="left", anchor="w", font=("Segoe UI", 10)).pack(fill="x", pady=(0, 6))

        actions = tk.Frame(shell, bg=base.PANEL)
        actions.pack(fill="x", pady=(0, 6))
        for text, method in (
                ("START CAMERA", self.start),
                ("STOP", self.stop),
                ("RECENTER", self.recenter)):
            button = app.button(actions, text, method)
            button.configure(font=("Segoe UI", 9, "bold"), padx=8, pady=7)
            button.pack(side="left", padx=(0, 5))
        # Fixed video host is outside the scrollbar, immediately below the
        # live Start/Stop/Recenter buttons. Resize with the page, never scroll away.
        self.video_host = tk.Frame(shell, bg=base.BG, height=250)
        self.video_host.pack(fill="x", pady=(0, 6))
        self.video_host.pack_propagate(False)

        area = tk.Frame(shell, bg=base.BG)
        area.pack(fill="both", expand=True)
        canvas = tk.Canvas(area, bg=base.BG, highlightthickness=0, borderwidth=0)
        bar = ttk.Scrollbar(area, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        self.canvas = canvas
        self.bar = bar
        surface = EmbeddedRoot(canvas, bg=base.BG)
        self.surface = surface
        self.embed_id = canvas.create_window((0, 0), window=surface, anchor="nw")
        surface.bind("<Configure>", self._on_content_configure)
        canvas.bind("<Configure>", self._on_canvas_configure)

        # Every nonessential control lives below the fixed camera.
        self.accordion_controls = {}
        self.camera_details = self._create_collapsible_section(surface, "CAMERA DEVICE")
        self.tuning_details = self._create_collapsible_section(surface, "TRACKING CURVES & SETTINGS")
        self.diagnostics_details = self._create_collapsible_section(surface, "TRACKING DIAGNOSTICS")
        camera_row = tk.Frame(self.camera_details, bg=base.PANEL)
        camera_row.pack(fill="x", pady=(0, 2))
        app.label(camera_row, "CAMERA DEVICE", 10, base.CYAN, True).pack(
            side="left", padx=(0, 10))
        self.camera_select = ttk.Combobox(
            camera_row, textvariable=self.camera_var, state="readonly", width=25,
            values=[camera_label(i) for i in range(MAX_CAMERA_INDEX + 1)])
        self.camera_select.pack(side="left", padx=(0, 9))
        self.camera_select.bind("<<ComboboxSelected>>", self._camera_selected)
        self.camera_scan_button = app.button(camera_row, "FIND CAMERAS", self.find_cameras)
        self.camera_scan_button.configure(font=("Segoe UI", 9), padx=8, pady=4)
        self.camera_scan_button.pack(side="left")
        tk.Label(self.camera_details, textvariable=self.camera_note, bg=base.PANEL,
                 fg=base.MUTED, anchor="w", font=("Segoe UI", 9)).pack(
                     fill="x", pady=(0, 5))

        # Instantiate the ACTUAL v20 preview on the embedded Frame, not Toplevel.
        # This reads model weights locally and creates only Tk widgets.
        Preview = preview_type()
        try:
            preview = Preview(surface, camera_index=self.camera_index,
                              duration=None, auto_start=False,
                              video_parent=self.video_host,
                              settings_parent=self.tuning_details,
                              diagnostics_parent=self.diagnostics_details)
            settings, source = get_profile()
            for name, value in settings.items():
                getattr(preview, name).set(value)
            # The surrounding Flight Nexus tab already has a heading.
            # Remove two duplicated standalone title lines and a huge empty placeholder.
            for widget in surface.winfo_children():
                if isinstance(widget, tk.Label):
                    heading = str(widget.cget("text"))
                    if "FLIGHT NEXUS" in heading or "MediaPipe Face Landmarker" in heading:
                        widget.pack_forget()
            # Retain the actual in-tab camera picture, without the old enormous
            # empty placeholder when stopped. The command-line window is
            # separately eliminated by the GUI-only launcher (pythonw.exe).
            preview.video.pack_configure(fill="both", expand=True, padx=4, pady=3)
            preview.video.configure(width=56, height=12)
            # Remove redundant Game Output buttons from the embedded v20
            # controls. The automatic camera-to-output logic and shutdown
            # remain intact, and the game-output status text stays visible.
            # The fixed header already has Start, Stop, and Recenter; remove
            # the duplicated native buttons from the diagnostics accordion.
            for group in self.diagnostics_details.winfo_children():
                if isinstance(group, tk.Frame):
                    for widget in group.winfo_children():
                        if isinstance(widget, tk.Button) and widget.cget("text") in (
                                "Start camera", "Recenter", "STOP CAMERA",
                                "GAME OUTPUT ON", "GAME OUTPUT OFF"):
                            widget.destroy()
            self.preview = preview
            # Save follows the last curve graph, rather than heading the section.
            save_row = tk.Frame(self.tuning_details, bg=base.PANEL)
            save_row.pack(fill="x", padx=14, pady=(2, 10))
            save_button = app.button(save_row, "SAVE SETTINGS", self.save)
            save_button.configure(font=("Segoe UI", 9, "bold"), padx=10, pady=7)
            save_button.pack(side="left")
            app.label(save_row, "Changes stay local. Save to keep sliders and curves after restart.",
                      9, base.MUTED, wraplength=530, justify="left").pack(side="left", padx=10)
            # Place the optional control editor at the END of the scrollable
            # Head Tracker area, after preview, sliders, and live curve graphs.
            self._create_collapsible_recenter_controls(surface)
            self.info.set(source + " | Camera view ready | Camera OFF | Game Output OFF")
        except Exception:
            surface.destroy()
            raise
        self._poll_job = app.root.after(350, self.refresh)

    def _create_collapsible_section(self, surface, title):
        outer = tk.Frame(surface, bg=base.BG)
        outer.pack(fill="x", padx=14, pady=(8, 4))
        details = tk.Frame(outer, bg=base.PANEL)
        button = self.app.button(
            outer, title + "  [+]",
            lambda name=title: self.toggle_section(name))
        button.configure(font=("Segoe UI", 10, "bold"), padx=12, pady=8, anchor="w")
        button.pack(fill="x")
        self.accordion_controls[title] = (button, details)
        return details

    def toggle_section(self, title):
        button, details = self.accordion_controls[title]
        if details.winfo_manager():
            details.pack_forget()
            button.configure(text=title + "  [+]")
        else:
            details.pack(fill="x")
            button.configure(text=title + "  [-]")
            # Scroll ONLY the lower control area. The live preview stays fixed.
            self.app.root.after_idle(
                lambda: self._scroll_controls_into_view(details))

    def _scroll_controls_into_view(self, target):
        try:
            if not self.canvas.winfo_exists() or not target.winfo_manager():
                return
            self.app.root.update_idletasks()
            content_height = max(self.surface.winfo_reqheight(),1)
            view_height = max(self.canvas.winfo_height(),1)
            # Tk canvas yview expects top offset normalized by entire content.
            top = target.winfo_rooty() - self.surface.winfo_rooty()
            position = max(0., min(1., (top - 15) / max(content_height-view_height,1)))
            self.canvas.yview_moveto(position)
        except tk.TclError:
            pass

    def _create_collapsible_recenter_controls(self, surface):
        section = tk.Frame(surface, bg=base.BG)
        section.pack(fill="x", padx=14, pady=(10, 14))
        self.recenter_section = section
        self.recenter_details = tk.Frame(section, bg=base.BG)
        # Always visible, one compact row; details remain collapsed by default.
        self.recenter_toggle = self.app.button(
            section, "RECENTER BUTTON CONFIGURATION  [+]",
            self.toggle_recenter_controls)
        self.recenter_toggle.configure(
            font=("Segoe UI", 10, "bold"), padx=12, pady=8, anchor="w")
        self.recenter_toggle.pack(fill="x")
        self.recenter_editor = RecenterBindingEditor(
            self.app.root, on_save=self._on_recenter_binding_saved)
        self.recenter_editor.make_panel(
            self.recenter_details, panel=base.PANEL, text=base.TEXT,
            muted=base.MUTED, accent=base.CYAN, button=self.app.button)
        self.recenter_expanded = False

    def toggle_recenter_controls(self):
        self.recenter_expanded = not self.recenter_expanded
        if self.recenter_expanded:
            self.recenter_editor.refresh()
            self.recenter_details.pack(fill="x")
            self.recenter_toggle.configure(text="RECENTER BUTTON CONFIGURATION  [-]")
            # Make the expanded bottom panel visible without a second window.
            self.app.root.after_idle(lambda: (
                self.canvas.yview_moveto(1.0)
                if self.canvas.winfo_exists() and self.recenter_expanded else None))
        else:
            self.recenter_editor._stop()  # Cancel a pending key-capture operation.
            self.recenter_details.pack_forget()
            self.recenter_toggle.configure(text="RECENTER BUTTON CONFIGURATION  [+]")

    def _on_recenter_binding_saved(self):
        if self.preview is not None:
            self.preview.reload_recenter_bindings()

    def _on_content_configure(self, _):
        if self.canvas.winfo_exists():
            self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self.canvas.itemconfigure(self.embed_id, width=max(300, event.width-2))

    def _camera_selected(self, _event=None):
        try:
            requested = camera_from_label(self.camera_var.get())
        except ValueError:
            self.camera_var.set(camera_label(self.camera_index))
            return
        if self.running or self._camera_scanning:
            self.camera_var.set(camera_label(self.camera_index))
            self.camera_note.set("Stop tracking and finish camera search before switching.")
            return
        if requested == self.camera_index:
            return
        try:
            save_camera_index(CAMERA_SELECTION, requested)
        except (OSError, ValueError) as exc:
            self.camera_var.set(camera_label(self.camera_index))
            self.camera_note.set("Camera selection not saved: " + str(exc))
            return
        self.camera_index = requested
        if self.preview is not None:
            self.preview.camera_index = requested
        self.camera_note.set(f"Camera {requested} selected and saved. Press START CAMERA to use it.")

    def find_cameras(self):
        if self.running:
            self.camera_note.set("Press STOP before searching for cameras.")
            return
        if self._camera_scanning:
            return
        self._camera_scanning = True
        self.camera_scan_button.configure(state="disabled")
        self.camera_note.set("Searching for available webcams (no tracking started)...")
        Thread(target=self._camera_scan_worker, name="flight-nexus-camera-search",
               daemon=True).start()
        self._camera_scan_job = self.app.root.after(120, self._poll_camera_scan)

    def _camera_scan_worker(self):
        try:
            self._camera_scan_queue.put((find_available_cameras(), None))
        except Exception as exc:
            self._camera_scan_queue.put(([], str(exc)))

    def _poll_camera_scan(self):
        self._camera_scan_job = None
        if not self.shell.winfo_exists():
            return
        try:
            detected, error = self._camera_scan_queue.get_nowait()
        except Empty:
            self._camera_scan_job = self.app.root.after(120, self._poll_camera_scan)
            return
        self._camera_scanning = False
        self.camera_scan_button.configure(state="normal")
        if error:
            self.camera_note.set("Camera search unavailable: " + error)
        elif detected:
            names = ", ".join(str(i) for i in detected)
            self.camera_note.set(
                f"Available camera numbers: {names}. Select one above, then START CAMERA.")
        else:
            self.camera_note.set(
                "No free cameras found. Check the connection or close other camera apps.")

    @property
    def running(self):
        return bool(self.preview is not None and self.preview.cam is not None)

    def refresh(self):
        self._poll_job = None
        try:
            if not self.parent.winfo_exists():
                return
            active = self.running
            output = bool(active and self.preview.ft_writer is not None)
            state = (active, output)
            if state != self._last_runtime_state:
                self._last_runtime_state = state
                self.state.set("TRACKING ACTIVE" if active else "TRACKING OFF")
                self.info.set(
                    ("Camera ON  |  Game Output " + ("ON" if output else "OFF") +
                     "  |  All controls embedded in Head Tracker")
                    if active else
                    "Camera preview ready  |  Camera OFF  |  Game Output OFF")
            self._poll_job = self.app.root.after(350, self.refresh)
        except tk.TclError:
            pass

    def view(self):
        # Stay on the same tab. No Toplevel, pop-up, or separate application.
        self.canvas.yview_moveto(0.0)
        return self.preview

    def settings(self):
        # The setup guide opens the tuning section without scrolling the camera.
        button, details = self.accordion_controls["TRACKING CURVES & SETTINGS"]
        if not details.winfo_manager():
            self.toggle_section("TRACKING CURVES & SETTINGS")
        self.app.root.after_idle(lambda: self._scroll_controls_into_view(details))
        return self.preview

    def start(self):
        try:
            if self.running:
                return
            if self._camera_scanning:
                self.camera_note.set("Wait for camera search to finish before starting.")
                return
            self.preview.start()
            if self.preview.cam is None:
                raise RuntimeError(self.preview.status.get())
            self.state.set("TRACKING ACTIVE")
            self.app.sound.play("start")
        except Exception as exc:
            self.state.set("TRACKER ERROR")
            self.info.set(str(exc))
            messagebox.showerror("Head Tracker", str(exc), parent=self.app.root)

    def stop(self):
        was_running = bool(self.running)
        if self.preview is not None:
            self.preview.stop()       # Releases webcam + FreeTrack writer.
        self.state.set("TRACKING OFF")
        self.info.set("Camera OFF | Game Output OFF")
        if was_running:
            self.app.sound.play("stop")

    def recenter(self):
        if self.running:
            self.preview.recenter()

    def send(self, command):
        if command == "center":
            self.recenter()
        elif command == "stop":
            self.stop()

    def game_on(self):
        if not self.running:
            self.info.set("Start camera first; game output remains OFF.")
            return
        self.preview.enable_game_output()

    def game_off(self):
        if self.preview is not None:
            self.preview.disable_game_output()

    def save(self):
        if self.preview is None:
            return
        try:
            data = {"schema": 1, "roll_enabled": False,
                    "settings": {k: float(getattr(self.preview, k).get())
                                 for k in CONTROLS}}
            SETTINGS.parent.mkdir(parents=True, exist_ok=True)
            temp = SETTINGS.with_suffix(".tmp")
            temp.write_text(json.dumps(data, indent=2), encoding="utf-8")
            valid_profile(temp)
            temp.replace(SETTINGS)
            self.info.set("Head tracking settings saved locally.")
        except Exception as exc:
            messagebox.showerror("Settings not saved", str(exc), parent=self.app.root)

    def restore_baseline(self):
        try:
            values = valid_profile(BASELINE)
            for k, value in values.items():
                getattr(self.preview, k).set(value)
            self.info.set("Approved v20 baseline restored to in-tab controls. Save to persist.")
        except Exception as exc:
            messagebox.showerror("Restore failed", str(exc), parent=self.app.root)

    def close(self):
        if self.recenter_editor is not None:
            self.recenter_editor.close()
        if self._camera_scan_job is not None:
            try: self.app.root.after_cancel(self._camera_scan_job)
            except tk.TclError: pass
            self._camera_scan_job = None
        if self._poll_job is not None:
            try: self.app.root.after_cancel(self._poll_job)
            except tk.TclError: pass
            self._poll_job = None
        if self.preview is not None:
            self.preview.close()
            self.preview = None
