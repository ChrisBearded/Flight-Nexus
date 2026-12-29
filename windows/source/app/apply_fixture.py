"""Isolated Windows apply/rollback exercise. Never launches real executables."""
from __future__ import annotations

import base64
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import struct
import tempfile
import uuid

from stable_provider import (Cancelled, HEX, ManifestEnvelope, MAX_FILES, Rejected,
                             StableProvider, safe_parts, semver, strict_json)

FIXTURE = ".synthetic-apply-fixture"
MAX_PROFILE = 8 * 1024 * 1024
MAX_RECEIPT = MAX_FILES * 500 + 65536


def checked(path: Path, *, directory=False):
    info = path.lstat()
    test = stat.S_ISDIR if directory else stat.S_ISREG
    if not test(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise Rejected("Unexpected filesystem object")
    return info


def safe_dir(path: Path):
    if not path.is_absolute() or ".." in path.parts:
        raise Rejected("Expected absolute fixture path")
    for node in (*reversed(path.parents), path):
        checked(node, directory=True)
    return path


def exists(path: Path):
    return os.path.lexists(path)


def read_small(path: Path, limit: int):
    checked(path)
    with path.open("rb") as f:
        raw = f.read(limit + 1)
    if len(raw) > limit:
        raise Rejected("Oversized local metadata")
    return raw


def persist(path: Path, obj):
    fd, name = tempfile.mkstemp(prefix=".atomic-", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8"))
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def profile_copy(source: Path, dest: Path):
    checked(source, directory=True)
    dest.mkdir()
    size = count = 0
    for parent, dirs, files in os.walk(source, followlinks=False):
        parent = Path(parent)
        target = dest / parent.relative_to(source)
        for name in dirs:
            checked(parent / name, directory=True)
            (target / name).mkdir()
            count += 1
            if count > 1000:
                raise Rejected("Fixture profile too large")
        for name in files:
            n = checked(parent / name).st_size
            count += 1
            if count > 1000 or size + n > MAX_PROFILE:
                raise Rejected("Fixture profile too large")
            with (parent / name).open("rb") as src:
                raw = src.read(n + 1)
            if len(raw) != n:
                raise Rejected("Fixture profile changed")
            with (target / name).open("xb") as out:
                out.write(raw)
                out.flush()
                os.fsync(out.fileno())
            size += n


def check_pe(path: Path):
    """Structural fixture check only; not an Authenticode verifier."""
    info = checked(path)
    with path.open("rb") as f:
        head = f.read(64)
        if len(head) != 64 or head[:2] != b"MZ":
            raise Rejected("Entrypoint is not a PE")
        off = struct.unpack_from("<I", head, 60)[0]
        if not 64 <= off <= min(info.st_size - 26, 1024 * 1024):
            raise Rejected("Invalid PE offset")
        f.seek(off)
        header = f.read(26)
    if len(header) != 26 or header[:6] != b"PE\0\0\x64\x86" or header[24:26] != b"\x0b\x02":
        raise Rejected("Entrypoint is not Windows x64 PE32+")


@dataclass(frozen=True)
class Confirmed:
    """A trusted launcher delivers this only after explicit Update now."""
    tag: str
    manifest_sha256: str
    archive_sha256: str


class FixtureApply:
    def __init__(self, root: Path, provider: StableProvider, *, interrupted=lambda: False):
        self.root = safe_dir(Path(root))
        if self.root.name != "isolated-apply-fixture" or read_small(self.root / FIXTURE, 100) != b"synthetic only":
            raise Rejected("Not a bound synthetic fixture")
        self.provider = provider
        if provider.root != self.root / "staging":
            raise Rejected("Staging must be inside the synthetic fixture")
        self.versions = safe_dir(self.root / "versions")
        self.profile = self.root / "profile"
        self.pointer = self.root / "active.json"
        self.txn = self.root / ".pending"
        self.interrupted = interrupted

    @staticmethod
    def initialize(root: Path, tag: str):
        """Creates a new synthetic test root only; cannot attach to an installation."""
        semver(tag)
        root = Path(root)
        safe_dir(root.parent)
        if root.name != "isolated-apply-fixture":
            raise Rejected("Incorrect test root")
        root.mkdir()
        (root / FIXTURE).write_bytes(b"synthetic only")
        (root / "versions").mkdir()
        (root / "versions" / tag).mkdir()
        (root / "profile").mkdir()
        (root / "staging").mkdir()
        persist(root / "active.json", {"tag": tag})

    def active(self):
        state = strict_json(read_small(self.pointer, 1000))
        if not isinstance(state, dict) or set(state) != {"tag"}:
            raise Rejected("Invalid active pointer")
        semver(state["tag"])
        checked(self.versions / state["tag"], directory=True)
        return state["tag"]

    @contextmanager
    def application_lease(self):
        """Launcher and updater use the same exclusive nonblocking lease."""
        lock = self.root / "app-use.lock"
        if exists(lock):
            checked(lock)
        with lock.open("a+b") as file:
            file.seek(0, os.SEEK_END)
            if file.tell() == 0:
                file.write(b"0")
                file.flush()
            file.seek(0)
            if os.name == "nt":
                import msvcrt
                try:
                    msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError as exc:
                    raise Rejected("Application or apply transaction is active") from exc
                try:
                    yield
                finally:
                    file.seek(0)
                    msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                try:
                    fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError as exc:
                    raise Rejected("Application or apply transaction is active") from exc
                try:
                    yield
                finally:
                    fcntl.flock(file.fileno(), fcntl.LOCK_UN)

    def _stop(self):
        if self.interrupted():
            raise Cancelled("Apply cancelled before activation")

    def _receipt(self, consent):
        if type(consent) is not Confirmed:
            raise Cancelled("Explicit update confirmation required")
        semver(consent.tag)
        for digest in (consent.manifest_sha256, consent.archive_sha256):
            if not isinstance(digest, str) or not HEX.fullmatch(digest):
                raise Rejected("Invalid consent digest")
        ready = safe_dir(self.provider.root / ("ready-" + consent.tag + "-" + consent.archive_sha256[:16]))
        receipt = strict_json(read_small(ready / "READY.json", MAX_RECEIPT))
        if (not isinstance(receipt, dict)
                or set(receipt) != {"schema", "state", "manifest_b64", "signature_b64", "files"}
                or type(receipt["schema"]) is not int or receipt["schema"] != 1
                or receipt["state"] != "staged-not-installed"
                or not isinstance(receipt["files"], dict) or len(receipt["files"]) > MAX_FILES):
            raise Rejected("Invalid staging receipt")
        try:
            manifest = base64.b64decode(receipt["manifest_b64"], validate=True)
            signature = base64.b64decode(receipt["signature_b64"], validate=True)
        except (ValueError, TypeError) as exc:
            raise Rejected("Invalid staged envelope encoding") from exc
        for name, meta in receipt["files"].items():
            if "/".join(safe_parts(name)) != name or not isinstance(meta, dict) or set(meta) != {"bytes", "sha256"}:
                raise Rejected("Invalid staged file metadata")
            if (type(meta["bytes"]) is not int or meta["bytes"] < 0
                    or not isinstance(meta["sha256"], str) or not HEX.fullmatch(meta["sha256"])):
                raise Rejected("Invalid staged file metadata")
        identity = self.provider.identity
        a = self.provider.authenticate(ManifestEnvelope(identity.id, identity.full_name,
                                                        consent.tag, False, False,
                                                        manifest, signature))
        if a.manifest_digest != consent.manifest_sha256 or a.release.sha256 != consent.archive_sha256:
            raise Rejected("Staged release differs from confirmed release")
        return a, receipt["files"], ready / "release.zip"

    def _copy_archive(self, source, archive, release):
        if checked(source).st_size != release.bytes:
            raise Rejected("Staged archive size mismatch")
        self._stop()
        h = hashlib.sha256()
        n = 0
        with source.open("rb") as src, archive.open("xb") as out:
            while block := src.read(1024 * 1024):
                self._stop()
                n += len(block)
                if n > release.bytes:
                    raise Rejected("Staged archive size mismatch")
                h.update(block)
                out.write(block)
            out.flush()
            os.fsync(out.fileno())
        if n != release.bytes or h.hexdigest() != release.sha256:
            raise Rejected("Staged archive hash mismatch")

    def _recover(self):
        if not exists(self.txn):
            return False
        safe_dir(self.txn)
        intent = strict_json(read_small(self.txn / "intent.json", 1000))
        if not isinstance(intent, dict) or set(intent) != {"old", "new"}:
            raise Rejected("Invalid rollback intent")
        old, new = intent["old"], intent["new"]
        if semver(new) <= semver(old) or self.active() not in (old, new):
            raise Rejected("Unexpected rollback state")
        backup = safe_dir(self.txn / "profile-backup")
        # Retain the original backup until the pointer and profile are restored.
        # A second invocation can finish if power is lost between the renames.
        with tempfile.TemporaryDirectory(prefix=".restore-", dir=self.root) as work:
            work = Path(work)
            profile_copy(backup, work / "restored")
            if exists(self.profile):
                checked(self.profile, directory=True)
                os.rename(self.profile, work / "discard")
            os.rename(work / "restored", self.profile)
            persist(self.pointer, {"tag": old})
        self._end_transaction("rollback")
        return True

    def _end_transaction(self, outcome):
        # Renaming intent out of the pending location is the commit point.
        done = self.root / ("." + outcome + "-" + uuid.uuid4().hex)
        os.rename(self.txn, done)
        shutil.rmtree(done, ignore_errors=True)

    def recover(self):
        with self.application_lease():
            return self._recover()

    def apply(self, consent: Confirmed, health):
        """Return installed tag, or raise; only a supplied synthetic health callback runs."""
        with self.application_lease(), self.provider._lock():
            if self._recover():
                raise Rejected("Interrupted update rolled back; consent again")
            self._stop()
            try:
                a, expected, source = self._receipt(consent)
            except FileNotFoundError as exc:
                raise Rejected("Staged release is missing") from exc
            old, new = self.active(), a.release.tag
            if semver(new) <= semver(old) or not self.provider._accept(a):
                raise Rejected("Update would replay or downgrade current version")
            existing = self.versions / new
            if exists(existing):
                raise Rejected("Candidate version occupied; quarantine review required")
            if shutil.disk_usage(self.root).free < a.release.bytes + a.unpacked_bytes + MAX_PROFILE * 3:
                raise Rejected("Insufficient fixture disk space")
            with tempfile.TemporaryDirectory(prefix=".prepare-", dir=self.root) as work:
                work = Path(work)
                archive, payload = work / "verified.zip", work / "payload"
                self._copy_archive(source, archive, a.release)
                payload.mkdir()
                self._stop()
                extractor = StableProvider(identity=self.provider.identity, public_key=self.provider.public_key,
                                           installed=self.active, fetch_manifest=lambda: None,
                                           stream_archive=lambda *_: (), staging_root=self.provider.root,
                                           clock=self.provider.clock,
                                           cancelled=lambda: self.interrupted() or self.provider.cancelled())
                extracted = extractor._extract(archive, payload, a)
                if extracted != expected:
                    raise Rejected("Receipt hashes do not match independently extracted archive")
                entry = payload.joinpath(*safe_parts(a.entrypoint))
                check_pe(entry)
                staged_intent = work / "intent"
                staged_intent.mkdir()
                profile_copy(self.profile, staged_intent / "profile-backup")
                persist(staged_intent / "intent.json", {"old": old, "new": new})
                self._stop()
                a = self.provider.authenticate(a.envelope)
                if not self.provider._accept(a) or self.active() != old:
                    raise Rejected("Update state changed before activation")
                self.provider._accept(a, commit=True)
                os.rename(payload, existing)
                os.rename(staged_intent, self.txn)
                try:
                    persist(self.pointer, {"tag": new})
                    if health(existing / a.entrypoint, self.profile) is not True:
                        raise Rejected("Candidate health check failed")
                except BaseException:
                    self._recover()
                    raise
                self._end_transaction("committed")
                return new
