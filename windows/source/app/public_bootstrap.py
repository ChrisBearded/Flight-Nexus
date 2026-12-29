"""Public launcher handoff candidate; no installation or subprocess at import."""
from contextlib import contextmanager
from pathlib import Path
import hashlib
import os
import secrets
import time

from apply_fixture import (FixtureApply, Confirmed, checked, exists, persist,
                           read_small, safe_dir)
from stable_provider import Rejected, HEX, semver, strict_json, StableProvider
from public_update_provider import REPOSITORY, pinned_key, state_path

# The installer creates this dedicated root/marker; no fallback to legacy paths.
LAYOUT = "FlightNexusPublic"
MARKER = ".public-layout-v1"
MARKER_TEXT = b"Flight Nexus public layout v1"
TOKEN = "consented-update.json"

def public_root(local_appdata):
    return Path(local_appdata) / LAYOUT

def bind_consent(binding, release):
    """To be invoked after stage() succeeds, only from the Update Now flow."""
    auth = binding.provider.auth
    if auth is None or auth.release != release:
        raise Rejected("Release changed after consent")
    stage = binding.root
    safe_dir(stage)
    with binding.provider._lock():
        checked(stage / ("ready-" + release.tag + "-" + release.sha256[:16]), directory=True)
        if not binding.provider._accept(auth):
            raise Rejected("Staged release is not newer")
        persist(stage / TOKEN, {"tag": release.tag, "manifest_sha256": auth.manifest_digest,
                                "archive_sha256": release.sha256})

def take_consent(stage):
    """One-shot consumption. An interrupted attempt demands new consent."""
    token = stage / TOKEN
    if not exists(token):
        return None
    obj = strict_json(read_small(token, 1024))
    if not isinstance(obj, dict) or set(obj) != {"tag","manifest_sha256","archive_sha256"}:
        raise Rejected("Invalid pending consent")
    semver(obj["tag"])
    if any(not isinstance(obj[k],str) or not HEX.fullmatch(obj[k])
           for k in ("manifest_sha256","archive_sha256")):
        raise Rejected("Invalid pending consent")
    token.unlink()
    return Confirmed(**obj)

class PublicTransaction(FixtureApply):
    """Adapt fixture mechanics to explicit, disjoint public-only layout.

    Constructor is side-effect free, requires a preprovisioned layout. No owner
    data lookup. Uses fixture's bounded profile copier until production
    migration/ACL/durability review is finished.
    """
    def __init__(self, local_appdata, provider, *, interrupted=lambda:False,
                 _test=False):
        self.root = safe_dir(public_root(local_appdata))
        if read_small(self.root / MARKER,100) != MARKER_TEXT:
            raise Rejected("Public layout missing")
        if provider.root != state_path(local_appdata):
            raise Rejected("Public staging root mismatch")
        if not _test and provider.identity != REPOSITORY:
            raise Rejected("Public repository mismatch")
        self.provider = provider
        self.versions = safe_dir(self.root / "versions")
        self.profile = self.root / "profile"
        self.pointer = self.root / "active.json"
        self.txn = self.root / ".pending"
        self.interrupted = interrupted
        self._lease_depth = 0

    @contextmanager
    def application_lease(self):
        # Only one supervisor thread uses this transaction object.
        if self._lease_depth:
            yield
            return
        with super().application_lease():
            self._lease_depth += 1
            try: yield
            finally: self._lease_depth -= 1

def make_transaction(local_appdata):
    # No network calls: apply reads only staged, signed bytes.
    root = public_root(local_appdata)
    current = lambda: strict_json(read_small(root / "active.json",1000))["tag"]
    provider = StableProvider(identity=REPOSITORY, public_key=pinned_key(),
                               installed=current, fetch_manifest=lambda:None,
                               stream_archive=lambda *_:(), staging_root=state_path(local_appdata))
    return PublicTransaction(local_appdata, provider)

def valid_health(path, nonce, tag, pid):
    try:
        obj = strict_json(read_small(path,2048))
        return (isinstance(obj, dict) and type(obj.get("schema")) is int and type(obj.get("pid")) is int
                and obj.get("healthy") is True and obj == {"schema":1,"nonce":nonce,"tag":tag,"pid":pid,"healthy":True})
    except (OSError, Rejected):
        return False

def publish_health(marker, nonce, compiled_tag, local_appdata):
    """Call only after actual public UI initialization and startup checks."""
    p = Path(marker)
    if not p.is_absolute() or not isinstance(nonce,str) or len(nonce)!=64 or any(c not in "0123456789abcdef" for c in nonce):
        raise Rejected("Invalid health request")
    semver(compiled_tag)
    root = safe_dir(public_root(local_appdata))
    if p.parent != root or read_small(root / MARKER,100) != MARKER_TEXT:
        raise Rejected("Untrusted health marker directory")
    if p.name != ("health-" + nonce + ".json") or exists(p):
        raise Rejected("Invalid health marker")
    persist(p, {"schema":1,"nonce":nonce,"tag":compiled_tag,"pid":os.getpid(),"healthy":True})

def normal_open(tx, *, confirm_install, launch_trial, launch_active,
                deadline=60, clock=time.monotonic, pause=time.sleep):
    """Supervisor integration: run on normal user reopen, never restart.

    Injected launchers own child processes; trial must launch the exact
    independently verified entrypoint, not arbitrary command text. The process
    object exposes pid, poll(), wait(). Hold lease until owned child exits.
    """
    with tx.application_lease():
        tx._recover()
        with tx.provider._lock():
            pending = take_consent(tx.provider.root)
        if pending is None or not confirm_install(pending):
            proc = launch_active(tx.versions / tx.active(), tx.profile)
            return proc.wait()
        child = None
        marker = None
        def health(entry, profile):
            nonlocal child, marker
            nonce = secrets.token_hex(32)
            marker = tx.root / ("health-"+nonce+".json")
            child = launch_trial(entry, profile, marker, nonce, pending.tag)
            expires = clock() + deadline
            while child.poll() is None and clock() < expires:
                if valid_health(marker, nonce, pending.tag, child.pid):
                    return True
                pause(.1)
            # A trial with unknown health may still be running; never swap
            # its data or binary until it exits naturally.
            child.wait()
            return False
        try:
            tx.apply(pending, health)
        except (Rejected, OSError):
            if child is not None:
                child.wait()
            # If rollback itself failed, do not launch arbitrary/inconsistent data.
            if exists(tx.txn): raise
            proc = launch_active(tx.versions / tx.active(), tx.profile)
            return proc.wait()
        finally:
            if marker is not None and exists(marker):
                checked(marker)
                marker.unlink()
        return child.wait()

def publish_health_from_environment(compiled_tag):
    """Call after real successful app initialization, not from import."""
    name = os.environ.pop("FD_PUBLIC_HEALTH_MARKER", None)
    nonce = os.environ.pop("FD_PUBLIC_HEALTH_NONCE", None)
    if name is None and nonce is None:
        return False
    if name is None or nonce is None:
        raise Rejected("Incomplete supervised health request")
    publish_health(name, nonce, compiled_tag, os.environ["LOCALAPPDATA"])
    return True
