"""Fast, OCR-independent controls for Epic Arrival.

Does not alter HUD recognition, ETA calibration, music seek, or trigger logic.
GUI and hotkey commands are drained on a separate 20ms thread. Tk UI updates
continue to be marshalled through event_callback's queue.
"""
from __future__ import annotations
import time
import threading
from queue import SimpleQueue, Empty


class FastControls:
    def __init__(self, *, hotkey, gui_commands, library, player, overlay,
                 event_callback, logger, music_enabled, music_volume,
                 stop_event=None, fade_out_ms=800):
        self.hotkey = hotkey
        self.gui_commands = gui_commands
        self.library = library
        self.player = player
        self.overlay = overlay
        self.event_callback = event_callback
        self.log = logger
        self.music_enabled = bool(music_enabled)
        self.music_volume = float(music_volume)
        self.stop_event = stop_event
        self.fade_out_ms = fade_out_ms
        self.lock = threading.RLock()
        self.reset_requests = SimpleQueue()
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name="epic-arrival-immediate-controls",
            daemon=True)

    def start(self):
        self._thread.start()

    def close(self):
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=1.0)

    def _emit(self, event):
        if self.event_callback:
            self.event_callback(event)

    def _commands(self):
        commands = self.hotkey.drain() if self.hotkey is not None else []
        if self.gui_commands is not None:
            for _ in range(64):
                try:
                    commands.append(self.gui_commands.get_nowait())
                except Empty:
                    break
        return commands

    def _run(self):
        self.log("FAST CONTROLS: F9 / F10 / popups run independently of OCR.",
                 flush=True)
        while not self._stop.is_set() and (
                self.stop_event is None or not self.stop_event.is_set()):
            try:
                for action in self._commands():
                    self._dispatch(action)
            except Exception as exc:
                # F9/F10 failures must not terminate HUD scanning.
                self.log(f"FAST CONTROLS ERROR: {type(exc).__name__}: {exc}",
                         flush=True)
            self._stop.wait(0.02)

    def _fade_out(self):
        try:
            if self.player is not None and not self.music_enabled:
                self.player.music.fadeout(self.fade_out_ms)
        except Exception as exc:
            self.log(f"FAST CONTROLS FADE ERROR: {exc}", flush=True)

    def _dispatch(self, action):
        with self.lock:
            if (isinstance(action, tuple) and len(action) == 2
                    and action[0] == "music_volume"):
                self.music_volume = max(0.0, min(1.0, float(action[1])))
                if self.player is not None:
                    self.player.music.set_volume(self.music_volume)
                return
            if action == "toggle":
                self.music_enabled = not self.music_enabled
                needs_fade = (not self.music_enabled and
                              self.player is not None and
                              self.player.music.get_busy())
                self.log(">>> F9: automatic soundtrack",
                         "ON (next jump)" if self.music_enabled else "OFF",
                         flush=True)
                self._emit({"type": "music",
                            "enabled": self.music_enabled})
                if self.overlay:
                    self.overlay.show_music_status(self.music_enabled)
                # Pygame's fadeout() can block up to 800ms. Execute it
                # separately AFTER acknowledging the key and popup.
                if needs_fade:
                    threading.Thread(target=self._fade_out,
                                     name="epic-arrival-music-fade",
                                     daemon=True).start()
                return
            if isinstance(action, str) and action.startswith("select_song:"):
                requested = action[len("select_song:"):]
                self.library.rescan()
                if requested in [t.name for t in self.library.tracks]:
                    self.library.selected_name = requested
                    self.library.save()
                    self.log(">>> GUI: selected track", requested,
                             "(next jump)", flush=True)
                    if self.overlay:
                        self.overlay.show_track(self.library)
                    self._emit({"type": "song", "name": requested})
                else:
                    self.log(">>> GUI: selected MP3 not found:",
                             requested, flush=True)
                return
            if action == "next_song":
                song = self.library.next_song()
                self._emit({"type": "song",
                            "name": song.name if song else ""})
                if song is not None:
                    impact, delay = self.library.params()
                    self.log(f">>> F10: NEXT TRACK selected {song.name} "
                             f"(cue {impact:.1f}s, extra delay {delay:+.1f}s). "
                             "Used on the next jump "
                             "(current jump stays locked).", flush=True)
                else:
                    self.log(">>> F10: no MP3s found in this folder.",
                             flush=True)
                if self.overlay:
                    self.overlay.show_track(self.library)
                return
            if action == "toggle_overlay":
                if self.overlay:
                    new_value = self.overlay.toggle()
                    self._emit({"type": "overlay",
                                "enabled": new_value})
                    self.log(">>> Alt+F10: track popup",
                             "ON" if new_value else "OFF", flush=True)
                return
            if action == "reset_tracking":
                self.reset_requests.put("reset_tracking")
                return
            if action == "earlier" or action == "later":
                delay = self.library.tune(1 if action == "later" else -1)
                if delay is None:
                    self.log(">>> TIMING: no MP3 selected.", flush=True)
                else:
                    self._emit({"type": "tuning", "delay": delay})
                    self.log(f">>> TIMING SAVED: {self.library.selected_name} "
                             f"extra delay {delay:+.1f}s (NEXT jump)",
                             flush=True)
                return
            self.log(f"FAST CONTROLS: ignored unknown command {action!r}",
                     flush=True)
