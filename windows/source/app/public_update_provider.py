"""Production-shaped Windows public updater initializer; opt in only in public launcher.

Does not install anything, load private credentials, or call the network at import.
"""
import base64
import hashlib
import os
from pathlib import Path
import threading
from tkinter import messagebox

from cryptography.hazmat.primitives.serialization import load_der_public_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from github_transport import create_provider
from stable_provider import RepositoryIdentity, Rejected
from public_update_notice import version
from public_update_card import attach_update_notice

REPOSITORY = RepositoryIdentity(1517315364, "ChrisBearded/Flight-Nexus")
SPKI_B64 = "MCowBQYDK2VwAyEAOqyX7SDJ7vEMK4TNIKSLSKv3veM0/HGf7F6AVsuWMyw="
SPKI_SHA256 = "bea182f334e2f57c72a17bf993c7803d5ac1e459511f1768b4518c4b04074b46"

def pinned_key():
    der = base64.b64decode(SPKI_B64, validate=True)
    if hashlib.sha256(der).hexdigest() != SPKI_SHA256:
        raise Rejected("Public update trust root integrity mismatch")
    key = load_der_public_key(der)
    if not isinstance(key, Ed25519PublicKey):
        raise Rejected("Unexpected public update key")
    return key

def state_path(local_appdata):
    """No user setting, current directory or installed profile selects this root."""
    p = Path(local_appdata)
    if not p.is_absolute() or p.anchor.startswith("\\\\") or ".." in p.parts:
        raise Rejected("Expected a local absolute Windows user-state path")
    if not p.is_dir():
        raise Rejected("Windows local user-state directory unavailable")
    return p / "FlightNexusPublicUpdates" / "stable-windows-x64"

def check_path(root):
    # Reject existing symlinks, junctions and non-directory ancestors. This is
    # defense in depth, not a substitute for native handle-based ACL validation.
    for p in (root, *root.parents):
        try: st = p.lstat()
        except FileNotFoundError: continue
        if p.is_symlink() or getattr(st,"st_file_attributes",0)&0x400 or not p.is_dir():
            raise Rejected("Unsafe public update state path")

class PublicBinding:
    def __init__(self, *, installed_version, local_appdata, connect=None,
                 identity=REPOSITORY, key=None):
        # Capture the running build's version, never editable profile metadata.
        version(installed_version)
        self.installed_version = installed_version
        self.root = state_path(local_appdata)
        check_path(self.root)
        self.stop = threading.Event()
        self.provider = create_provider(identity=identity, public_key=pinned_key() if key is None else key,
                                        installed=self.current, staging_root=self.root,
                                        connect=connect, cancelled=self.stop.is_set)
    def current(self):
        return self.installed_version
    def check(self):
        check_path(self.root)
        return self.provider.check()
    def stage(self, release):
        check_path(self.root)
        prepared = self.provider.stage(release)
        if prepared:
            from public_bootstrap import bind_consent
            bind_consent(self, release)
        return prepared

def install_public_update_notice(app, palette, *, running_build_version):
    """Call once from the public-only launcher after constructing SetupNexus."""
    # The production launcher must provide its actual built version, and must
    # not set an untrusted environment override for it.
    binding = PublicBinding(installed_version=running_build_version,
                            local_appdata=os.environ["LOCALAPPDATA"])
    def consent(release):
        return messagebox.askyesno("Prepare Flight Nexus update",
            f"Download and verify Flight Nexus {release.tag} ({release.bytes / (1024*1024):.1f} MiB)?"
            "\n\nFlight Nexus stays open. Installation requires separate confirmation.",
            parent=app.root)
    controller = attach_update_notice(app, palette, current=binding.current,
                                      check=binding.check, consent=consent, stage=binding.stage)
    app.root.bind("<Destroy>", lambda e: binding.stop.set() if e.widget is app.root else None, add="+")
    return controller

