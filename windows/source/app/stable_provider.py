"""Fixture-only authenticated stable-release provider. No URLs, network or launch.

Transport and trust identity are explicit constructor inputs. No production trust
root (and no private key) ships here. This stages a verified package; an external,
yet-to-be-built Windows handoff owns explicit user restart and rollback.
"""
from dataclasses import dataclass
from contextlib import contextmanager
import base64
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
import time
from typing import Callable, Iterable
import zipfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.exceptions import InvalidSignature
from public_update_notice import VerifiedRelease, version as installed_version_parts

MAX_MANIFEST = 16 * 1024
MAX_ARCHIVE = 2**31
MAX_UNPACKED = 4 * 2**30
MAX_FILES = 20000
MAX_TTL = 180 * 24 * 60 * 60
MAX_CLOCK_SKEW = 120
STABLE = re.compile(r"v(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})", re.ASCII)
HEX = re.compile(r"[0-9a-f]{64}", re.ASCII)
SLUG = re.compile(r"[a-zA-Z0-9_.-]{1,100}/[a-zA-Z0-9_.-]{1,100}", re.ASCII)
ASSET = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\.zip", re.ASCII)
RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]|CONIN\$|CONOUT\$)(?:\..*)?", re.I)
TOP_KEYS = {"schema","repository_id","repository","channel","platform","tag","sequence","issued_at","expires_at","artifact"}
ARTIFACT_KEYS = {"id","name","bytes","sha256","unpacked_bytes","files","entrypoint"}

class Rejected(RuntimeError): pass
class Cancelled(Rejected): pass

def strict_json(raw):
    def unique(rows):
        result={}
        for k,v in rows:
            if k in result: raise Rejected("Duplicate field")
            result[k]=v
        return result
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                          parse_constant=lambda _: (_ for _ in ()).throw(Rejected("Nonfinite JSON")))
    except (UnicodeError, ValueError, RecursionError) as e:
        raise Rejected("Invalid JSON") from e

def clean_integer(n,low,high):
    return type(n) is int and low <= n <= high

def semver(tag):
    m=STABLE.fullmatch(tag) if isinstance(tag,str) else None
    if m is None: raise Rejected("Expected a stable vMAJOR.MINOR.PATCH tag")
    return tuple(map(int,m.groups()))

def safe_parts(name):
    if not isinstance(name,str) or not name or len(name)>240 or "\\" in name or name.startswith("/") or name.endswith("//"):
        raise Rejected("Unsafe archive path")
    parts=name.rstrip("/").split("/")
    if any(not p or p in (".","..") or p.endswith((" ",".")) or
           any(ord(c)<32 or c in '<>:"|?*' for c in p) or RESERVED.fullmatch(p)
           for p in parts):
        raise Rejected("Unsafe archive path")
    return parts

@dataclass(frozen=True)
class RepositoryIdentity:
    id: int
    full_name: str
    def validate(self):
        if not clean_integer(self.id,1,2**63-1) or not isinstance(self.full_name,str) or not SLUG.fullmatch(self.full_name):
            raise Rejected("Invalid trusted repository identity")

@dataclass(frozen=True)
class ManifestEnvelope:
    repository_id: int
    repository: str
    tag: str
    draft: bool
    prerelease: bool
    manifest: bytes
    signature: bytes

@dataclass(frozen=True)
class AssetRequest:
    repository_id: int
    tag: str
    asset_id: int
    name: str
    bytes: int
    sha256: str

@dataclass(frozen=True)
class Authenticated:
    release: VerifiedRelease
    repository: RepositoryIdentity
    sequence: int
    issued_at: int
    expires_at: int
    asset_id: int
    name: str
    unpacked_bytes: int
    files: int
    entrypoint: str
    manifest_digest: str
    envelope: ManifestEnvelope
    @property
    def artifact_digest(self):
        record=(self.asset_id,self.name,self.release.sha256,self.release.bytes,
                self.unpacked_bytes,self.files,self.entrypoint)
        return hashlib.sha256(json.dumps(record,separators=(",",":")).encode()).hexdigest()
    @property
    def request(self):
        return AssetRequest(self.repository.id,self.release.tag,self.asset_id,self.name,self.release.bytes,self.release.sha256)

class StableProvider:
    def __init__(self, *, identity: RepositoryIdentity, public_key: Ed25519PublicKey,
                 installed: Callable[[],str], fetch_manifest: Callable[[],ManifestEnvelope|None],
                 stream_archive: Callable[[AssetRequest,Callable[[],bool]],Iterable[bytes]],
                 staging_root: Path, clock=time.time, cancelled=lambda:False):
        identity.validate()
        if not isinstance(public_key,Ed25519PublicKey):raise Rejected("Expected trusted Ed25519 public key")
        self.identity,self.public_key=identity,public_key
        self.installed,self.fetch_manifest,self.stream_archive=installed,fetch_manifest,stream_archive
        self.root=Path(staging_root)
        self.clock,self.cancelled=clock,cancelled
        self.auth=None
        self.state_path=self.root/"verified-highwater.json"

    def authenticate(self, e):
        if not isinstance(e,ManifestEnvelope) or e.repository_id != self.identity.id or e.repository != self.identity.full_name:
            raise Rejected("Unexpected release repository")
        if e.draft is not False or e.prerelease is not False:raise Rejected("Unstable GitHub release")
        semver(e.tag)
        if type(e.manifest) is not bytes or not 0<len(e.manifest)<=MAX_MANIFEST or type(e.signature) is not bytes or len(e.signature)!=64:
            raise Rejected("Invalid manifest or signature envelope")
        try:self.public_key.verify(e.signature,e.manifest)
        except InvalidSignature as ex:raise Rejected("Manifest signature rejected") from ex
        d=strict_json(e.manifest)
        if not isinstance(d,dict) or set(d)!=TOP_KEYS or not clean_integer(d["schema"],1,1):
            raise Rejected("Unsupported manifest schema")
        if (not clean_integer(d["repository_id"],1,2**63-1) or d["repository_id"]!=self.identity.id
            or d["repository"]!=self.identity.full_name or d["tag"]!=e.tag or
            d["channel"]!="stable" or d["platform"]!="windows-x64"):
            raise Rejected("Signed release identity mismatch")
        semver(d["tag"])
        if not clean_integer(d["sequence"],1,2**63-1):raise Rejected("Invalid sequence")
        issued,expires=d["issued_at"],d["expires_at"]
        now=int(self.clock())
        if (not clean_integer(issued,1,2**63-1) or not clean_integer(expires,1,2**63-1)
            or not 0<expires-issued<=MAX_TTL or issued>now+MAX_CLOCK_SKEW or now>=expires):
            raise Rejected("Manifest not currently valid")
        a=d["artifact"]
        if (not isinstance(a,dict) or set(a)!=ARTIFACT_KEYS or
            not clean_integer(a["id"],1,2**63-1) or not isinstance(a["name"],str) or not ASSET.fullmatch(a["name"])
            or not clean_integer(a["bytes"],1,MAX_ARCHIVE) or not isinstance(a["sha256"],str) or not HEX.fullmatch(a["sha256"])
            or not clean_integer(a["unpacked_bytes"],1,MAX_UNPACKED) or not clean_integer(a["files"],1,MAX_FILES)):
            raise Rejected("Invalid signed artifact metadata")
        parts=safe_parts(a["entrypoint"])
        if len(parts)!=1 or not parts[0].lower().endswith(".exe"):raise Rejected("Invalid Windows entrypoint")
        release=VerifiedRelease(d["tag"],a["sha256"],a["bytes"],d["channel"],d["platform"]).validate()
        return Authenticated(release,self.identity,d["sequence"],issued,expires,a["id"],a["name"],
                             a["unpacked_bytes"],a["files"],a["entrypoint"],
                             hashlib.sha256(e.manifest).hexdigest(),e)

    def _highwater(self):
        if not self.state_path.exists():return None
        if self.state_path.is_symlink() or not self.state_path.is_file() or self.state_path.stat().st_size>4096:
            raise Rejected("Invalid anti-replay state")
        d=strict_json(self.state_path.read_bytes())
        if (not isinstance(d,dict) or set(d)!={"repository_id","repository","sequence","tag","manifest_digest","artifact_digest","issued_at"} or
            d["repository_id"]!=self.identity.id or d["repository"]!=self.identity.full_name or
            not clean_integer(d["sequence"],1,2**63-1) or not isinstance(d["manifest_digest"],str)
            or not HEX.fullmatch(d["manifest_digest"]) or not isinstance(d["artifact_digest"],str)
            or not HEX.fullmatch(d["artifact_digest"]) or not clean_integer(d["issued_at"],1,2**63-1)):
            raise Rejected("Invalid anti-replay state")
        semver(d["tag"])
        return d

    def _accept(self,a,commit=False):
        old=self._highwater()
        if old:
            if a.sequence<old["sequence"] or semver(a.release.tag)<semver(old["tag"]):
                raise Rejected("Release replay or downgrade rejected")
            if a.sequence==old["sequence"] and a.manifest_digest!=old["manifest_digest"]:
                raise Rejected("Conflicting signed release sequence")
            if a.issued_at<old["issued_at"]:
                raise Rejected("Manifest freshness regressed")
            if a.release.tag==old["tag"] and a.artifact_digest!=old["artifact_digest"]:
                raise Rejected("Signed release artifact is not immutable")
        current=installed_version_parts(self.installed())
        target=(semver(a.release.tag),True)
        if target<current:raise Rejected("Release would downgrade installed version")
        if commit and (not old or a.manifest_digest!=old["manifest_digest"]):
            self._ensure_root()
            raw=json.dumps({"repository_id":self.identity.id,"repository":self.identity.full_name,
                            "sequence":a.sequence,"tag":a.release.tag,"manifest_digest":a.manifest_digest,
                            "artifact_digest":a.artifact_digest,"issued_at":a.issued_at},
                           sort_keys=True,separators=(",",":")).encode("utf-8")
            fd, path=tempfile.mkstemp(prefix=".highwater-",dir=self.root)
            try:
                with os.fdopen(fd,"wb") as f:
                    f.write(raw);f.flush();os.fsync(f.fileno())
                os.replace(path,self.state_path)
            finally:
                if os.path.exists(path):os.unlink(path)
        return target>current

    def _ensure_root(self):
        self.root.mkdir(parents=True,exist_ok=True)
        if self.root.is_symlink() or not self.root.is_dir():raise Rejected("Unsafe staging root")
        # Windows junctions/reparse points also fail closed.
        if getattr(self.root.lstat(),"st_file_attributes",0)&0x400:raise Rejected("Unsafe staging root")

    @contextmanager
    def _lock(self):
        """Serialize high-water updates and final rename across app processes."""
        self._ensure_root()
        path=self.root/"verified-highwater.lock"
        if path.is_symlink() or (path.exists() and getattr(path.lstat(),"st_file_attributes",0)&0x400):
            raise Rejected("Invalid anti-replay lock")
        with path.open("a+b") as f:
            f.seek(0,os.SEEK_END)
            if f.tell()==0:f.write(b"0");f.flush()
            f.seek(0)
            if os.name=="nt":
                import msvcrt
                try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
                except OSError as e:raise Rejected("Another update check is active") from e
                try:yield
                finally:
                    f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:
                import fcntl
                try:fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
                except OSError as e:raise Rejected("Another update check is active") from e
                try:yield
                finally:fcntl.flock(f.fileno(),fcntl.LOCK_UN)

    def check(self):
        envelope=self.fetch_manifest()
        if envelope is None:return None
        a=self.authenticate(envelope)
        with self._lock():
            newer=self._accept(a,commit=True)
            self.auth=a
        return a.release if newer else None

    def _cancel(self):
        if self.cancelled():raise Cancelled("Preparation cancelled")

    def stage(self,release):
        if self.auth is None or type(release) is not VerifiedRelease or release!=self.auth.release:
            raise Rejected("Release does not match the consented manifest")
        # Validate signature, freshness and anti-replay again immediately before
        # acquiring bytes. This never substitutes a newly published version.
        a=self.authenticate(self.auth.envelope)
        with self._lock():
            if not self._accept(a):raise Rejected("Release already installed")
        self._cancel()
        self._ensure_root()
        if shutil.disk_usage(self.root).free<a.release.bytes+a.unpacked_bytes+64*1024*1024:
            raise Rejected("Insufficient staging space")
        final=self.root/("ready-"+a.release.tag+"-"+a.release.sha256[:16])
        if final.exists() or final.is_symlink():raise Rejected("Release already staged or staging path occupied")
        with tempfile.TemporaryDirectory(prefix=".incoming-",dir=self.root) as temp:
            temp=Path(temp)
            archive=temp/"release.zip"
            h=hashlib.sha256();size=0
            with archive.open("xb") as f:
                for chunk in self.stream_archive(a.request,self.cancelled):
                    self._cancel()
                    if type(chunk) is not bytes or not chunk:raise Rejected("Invalid download chunk")
                    size+=len(chunk)
                    if size>a.release.bytes:raise Rejected("Archive size mismatch")
                    f.write(chunk);h.update(chunk)
                f.flush();os.fsync(f.fileno())
            self._cancel()
            if size!=a.release.bytes or h.hexdigest()!=a.release.sha256:
                raise Rejected("Archive size or hash mismatch")
            payload=temp/"payload";payload.mkdir()
            extracted=self._extract(archive,payload,a)
            self._cancel()
            # Recheck expiry/installation/high-water following long download.
            a=self.authenticate(a.envelope)
            receipt={"schema":1,"state":"staged-not-installed","manifest_b64":base64.b64encode(a.envelope.manifest).decode("ascii"),
                     "signature_b64":base64.b64encode(a.envelope.signature).decode("ascii"),
                     "files":extracted}
            with (temp/"READY.json").open("x",encoding="utf-8") as f:
                json.dump(receipt,f,sort_keys=True,separators=(",",":"));f.flush();os.fsync(f.fileno())
            self._cancel()
            # Same-volume rename commits a complete directory. Never overwrite
            # an existing staged package or any active application file.
            with self._lock():
                if not self._accept(a):raise Rejected("Release already installed")
                if final.exists() or final.is_symlink():raise Rejected("Staging path occupied")
                os.rename(temp,final)
        return True

    def _extract(self,archive,payload,a):
        total=0;seen={};files={};file_keys=set();paths=[]
        try:
            with zipfile.ZipFile(archive,"r") as z:
                infos=z.infolist()
                if len(infos)>MAX_FILES*2:raise Rejected("Too many archive members")
                for i in infos:
                    self._cancel()
                    if i.orig_filename!=i.filename or "\0" in i.orig_filename:raise Rejected("Invalid archive name")
                    parts=safe_parts(i.filename)
                    key="/".join(parts).casefold()
                    if key in seen:raise Rejected("Duplicate archive path")
                    seen[key]=parts
                    # Reject symlinks, sockets, devices, encrypted members, DOS reparse points.
                    mode=stat.S_IFMT(i.external_attr>>16)
                    if (mode not in (0,stat.S_IFREG,stat.S_IFDIR) or i.external_attr&0x400
                        or i.flag_bits&1 or (i.is_dir() and mode==stat.S_IFREG)
                        or (not i.is_dir() and mode==stat.S_IFDIR)):
                        raise Rejected("Unsupported archive member")
                    if i.is_dir():
                        if i.file_size:raise Rejected("Invalid directory member")
                    else:
                        file_keys.add(key);total+=i.file_size
                        if total>a.unpacked_bytes:raise Rejected("Expanded size exceeds signed limit")
                    paths.append((i,parts,key))
                if total!=a.unpacked_bytes or len(file_keys)!=a.files:
                    raise Rejected("Archive expansion does not match manifest")
                # Protect against case aliases of implicit directories or file-as-directory conflicts.
                names={}
                for _,parts,key in paths:
                    for n in range(1,len(parts)+1):
                        prefix="/".join(parts[:n]);folded=prefix.casefold()
                        if folded in names and names[folded]!=prefix:raise Rejected("Ambiguous case alias")
                        names[folded]=prefix
                        if n<len(parts) and folded in file_keys:raise Rejected("File used as directory")
                for i,parts,key in paths:
                    self._cancel()
                    path=payload.joinpath(*parts)
                    if i.is_dir():path.mkdir(parents=True,exist_ok=True);continue
                    path.parent.mkdir(parents=True,exist_ok=True)
                    h=hashlib.sha256();size=0
                    with z.open(i,"r") as source,path.open("xb") as dest:
                        while True:
                            self._cancel()
                            block=source.read(1024*1024)
                            if not block:break
                            size+=len(block)
                            if size>i.file_size:raise Rejected("Expanded member size mismatch")
                            dest.write(block);h.update(block)
                        dest.flush();os.fsync(dest.fileno())
                    if size!=i.file_size:raise Rejected("Expanded member size mismatch")
                    files["/".join(parts)]={"bytes":size,"sha256":h.hexdigest()}
        except (zipfile.BadZipFile,NotImplementedError,RuntimeError) as ex:
            if isinstance(ex,Rejected):raise
            raise Rejected("Invalid archive") from ex
        if a.entrypoint not in files:raise Rejected("Signed entrypoint absent")
        return files
