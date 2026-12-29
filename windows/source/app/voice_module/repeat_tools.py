"""Voice-activated, per-command keyboard repeat worker; no game/controller modifications."""
from __future__ import annotations
import threading

class RepeatController:
    """Executes one command at a time per id; caller supplies the safe send function.

    Each interval begins AFTER the previous hold/release completes, preventing
    overlapping key-down events. Stop is immediate unless a hold is underway;
    each hold's own sender is responsible for guaranteed key release.
    """
    def __init__(self, on_end=None):
        self._lock = threading.Lock()
        self._jobs = {}
        self._on_end = on_end

    def start(self, command_id: str, interval: float, send) -> bool:
        if not (0.5 <= interval <= 120.0):
            raise ValueError('Invalid repeat interval')
        event = threading.Event()
        with self._lock:
            if command_id in self._jobs and not self._jobs[command_id].is_set():
                return False
            self._jobs[command_id] = event
        def worker():
            try:
                while not event.is_set():
                    if not send(command_id):
                        break
                    if event.wait(interval):
                        break
            finally:
                with self._lock:
                    if self._jobs.get(command_id) is event:
                        self._jobs.pop(command_id, None)
                if self._on_end:
                    self._on_end(command_id)
        threading.Thread(target=worker, name='serenity-repeat-'+command_id[:22], daemon=True).start()
        return True

    def stop(self, command_id: str) -> bool:
        with self._lock:
            event = self._jobs.get(command_id)
        if event:
            event.set()
        return event is not None

    def stop_all(self) -> list[str]:
        with self._lock:
            jobs = list(self._jobs.items())
        for _, event in jobs:
            event.set()
        return [cmd for cmd, _ in jobs]

    def active(self) -> list[str]:
        with self._lock:
            return [cmd for cmd, event in self._jobs.items() if not event.is_set()]
