"""Isolated, provider-neutral public update notice; no network or installer here."""
from dataclasses import dataclass
import re
import threading
import queue

_VERSION = re.compile(r"^(?:v)?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z.-]+))?$", re.ASCII)
_SHA = re.compile(r"^[a-f0-9]{64}$", re.ASCII)

def version(value):
    m = _VERSION.fullmatch(value)
    if not m:
        raise ValueError("Invalid version")
    return tuple(int(m.group(i)) for i in (1, 2, 3)), m.group(4) is None

@dataclass(frozen=True)
class VerifiedRelease:
    """Construct only after an independently authenticated manifest is verified.

    The provider owns the trust policy, download and staging. These metadata
    checks are defense in depth, not cryptographic authentication.
    """
    tag: str
    sha256: str
    bytes: int
    channel: str = "stable"
    platform: str = "windows-x64"

    def validate(self):
        if not version(self.tag)[1] or self.channel != "stable" or self.platform != "windows-x64":
            raise ValueError("Only stable Windows releases are eligible")
        if not _SHA.fullmatch(self.sha256) or type(self.bytes) is not int or not 0 < self.bytes <= 2**31:
            raise ValueError("Invalid release artifact metadata")
        return self

class UpdateController:
    """All UI callbacks happen on the UI thread; one background task at a time.

    check() returns VerifiedRelease or None; current() returns installed version;
    consent(release) asks the user on the UI thread; stage(release) verifies and
    stages files out-of-process, returning ONLY after safely staging. It MUST NOT
    replace running files, stop anything, launch an installer or restart.
    """
    def __init__(self, scheduler, current, check, consent, stage, render,
                 interval=15*60*1000, poll_interval=100, worker=None):
        self.scheduler, self.current, self.check = scheduler, current, check
        self.consent, self.stage, self.render = consent, stage, render
        self.interval, self.poll_interval = interval, poll_interval
        self.worker = worker or self._thread
        self.results = queue.Queue()
        self.release = None
        self.state = "hidden"
        self.stopped = False
        self.busy = None
        self._poll_id = self._check_id = None

    @staticmethod
    def _thread(fn):
        threading.Thread(target=fn, daemon=True, name="public-update-notice").start()

    def _display(self, state, message=""):
        self.state = state
        self.render(self.release, state, message)

    def start(self):
        if self.stopped or self._poll_id is not None:
            return
        self._poll_id = self.scheduler.after(self.poll_interval, self._poll)
        self._check_id = self.scheduler.after(2000, self._check_tick)

    def stop(self):
        self.stopped = True
        for ident in (self._poll_id, self._check_id):
            if ident is not None:
                try:
                    self.scheduler.after_cancel(ident)
                except Exception:
                    pass
        self._poll_id = self._check_id = None

    def _run(self, kind, fn):
        if self.stopped or self.busy is not None:
            return False
        self.busy = kind
        def work():
            try:
                value = fn()
                self.results.put((kind, True, value))
            except Exception:
                # Do not display provider exception text/URLs/credentials.
                self.results.put((kind, False, None))
        self.worker(work)
        return True

    def _check_tick(self):
        self._check_id = None
        if self.stopped:
            return
        self._run("check", self.check)
        self._check_id = self.scheduler.after(self.interval, self._check_tick)

    def _poll(self):
        self._poll_id = None
        if self.stopped:
            return
        try:
            while True:
                kind, ok, value = self.results.get_nowait()
                self.busy = None
                if kind == "check":
                    if ok and value is not None:
                        try:
                            value.validate()
                            if version(value.tag) > version(self.current()):
                                if self.release is None or version(value.tag) > version(self.release.tag):
                                    self.release = value
                                    self._display("available")
                                # Same version refresh leaves deferred/staged/error state visible.
                        except (TypeError, ValueError, AttributeError, OSError):
                            pass
                elif kind == "stage":
                    if self.release is not None:
                        self._display("staged" if ok and value is True else "error",
                                      "Ready for a manual restart." if ok and value is True else
                                      "Could not prepare update. Try again.")
        except queue.Empty:
            pass
        try:
            if self.release is not None and version(self.current()) >= version(self.release.tag):
                self.release = None
                self._display("hidden")
        except (TypeError, ValueError, OSError):
            pass
        self._poll_id = self.scheduler.after(self.poll_interval, self._poll)

    def later(self):
        if self.release is not None and self.state in ("available", "deferred", "error"):
            self._display("deferred", "Update remains available.")

    def update_now(self):
        if self.stopped or self.release is None or self.busy is not None or self.state not in ("available", "deferred", "error"):
            return False
        release = self.release
        if self.consent(release) is not True:
            return False
        # Modal consent may process timers, including a release check. Never
        # prepare a different or no-longer-current release on stale consent.
        if self.stopped or self.release != release or self.busy is not None:
            return False
        if not self._run("stage", lambda: self.stage(release)):
            return False
        self._display("staging", "Preparing update...")
        return True
