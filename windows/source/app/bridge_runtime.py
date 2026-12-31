"""Stable, per-user CPython identity for the Flight Deck network listener.

Only the bundled interpreter core is copied. Release-specific application
dependencies remain in the verified release; no firewall rules are changed.
"""
from pathlib import Path
import hashlib
import os
import shutil
import stat
import tempfile

_SKIP = {"site-packages", "__pycache__", "test", "tests", "ensurepip", "idlelib", "turtledemo"}

def _plain(path, directory=False):
    st = path.lstat()
    if getattr(st, "st_file_attributes", 0) & 0x400 or stat.S_ISLNK(st.st_mode):
        raise ValueError("Flight Deck runtime contains a link; repair the installation.")
    if not (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode)):
        raise ValueError("Unexpected Flight Deck runtime file.")
    return st

def _sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def _inventory(root):
    _plain(root, True)
    files = {}
    def walk(folder):
        _plain(folder, True)
        for p in sorted(folder.iterdir(), key=lambda x: x.name.casefold()):
            if p.name.casefold() in _SKIP or p.suffix.lower() in (".pyc", ".pyo"):
                continue
            st = p.lstat()
            if getattr(st, "st_file_attributes", 0) & 0x400 or stat.S_ISLNK(st.st_mode):
                raise ValueError("Flight Deck runtime contains a link; repair the installation.")
            if stat.S_ISDIR(st.st_mode):
                walk(p)
            else:
                _plain(p)
                rel = p.relative_to(root).as_posix()
                if rel.casefold() in files:
                    raise ValueError("Duplicate Flight Deck runtime path.")
                files[rel.casefold()] = (rel, st.st_size, _sha(p))
    for p in root.iterdir():
        if p.name in ("Lib", "DLLs"):
            walk(p)
        elif p.is_file() and (
            p.name.lower() == "python.exe"
            or p.suffix.lower() == ".dll"
            or (p.name.lower().startswith("python") and p.suffix.lower() in (".zip", "._pth"))
        ):
            _plain(p)
            files[p.name.casefold()] = (p.name, p.stat().st_size, _sha(p))
    if "python.exe" not in files or not any(n.startswith("python3") and n.endswith(".dll") for n in files):
        raise ValueError("Bundled Flight Deck Python runtime is incomplete.")
    if not (root / "Lib").is_dir() or not (root / "DLLs").is_dir():
        raise ValueError("Bundled Flight Deck Python libraries are incomplete.")
    return tuple(sorted(files.values(), key=lambda x: x[0].casefold()))

def _fingerprint(entries):
    h = hashlib.sha256()
    for name, size, digest in entries:
        h.update(f"{name.casefold()}\0{size}\0{digest}\n".encode("utf-8"))
    return h.hexdigest()

def _verify(root, expected):
    # The stable interpreter must contain exactly the verified core. In particular,
    # reject injected bytecode and site-packages, including in nested directories.
    expected_files = {n.casefold(): (n, size, digest) for n, size, digest in expected}
    expected_dirs = {"lib", "dlls"}
    for name, _, _ in expected:
        expected_dirs.update(p.as_posix().casefold() for p in Path(name).parents if p != Path("."))
    seen = set()
    def walk(folder):
        _plain(folder, True)
        for p in folder.iterdir():
            rel = p.relative_to(root).as_posix()
            key = rel.casefold()
            st = p.lstat()
            if getattr(st, "st_file_attributes", 0) & 0x400 or stat.S_ISLNK(st.st_mode):
                raise ValueError("Flight Deck stable runtime failed verification (link).")
            if stat.S_ISDIR(st.st_mode):
                if key not in expected_dirs:
                    raise ValueError("Flight Deck stable runtime failed verification (directory).")
                walk(p)
            else:
                _plain(p)
                record = expected_files.get(key)
                if not record or record != (rel, st.st_size, _sha(p)):
                    raise ValueError("Flight Deck stable runtime failed verification (file).")
                if key in seen:
                    raise ValueError("Flight Deck stable runtime failed verification (duplicate).")
                seen.add(key)
    walk(root)
    if seen != set(expected_files):
        raise ValueError("Flight Deck stable runtime failed verification (missing file).")

def prepare_bridge_runtime(source_exe, base=None):
    source = Path(source_exe).absolute().parent
    entries = _inventory(source)
    identity = _fingerprint(entries)
    if base is None:
        local = os.environ.get("LOCALAPPDATA")
        if not local:
            raise ValueError("Windows local app data is unavailable.")
        base = Path(local) / "FlightNexusBridgeRuntime"
    base = Path(base).absolute()
    if not base.parent.is_dir():
        raise ValueError("Flight Deck runtime storage is unavailable.")
    _plain(base.parent, True)
    base.mkdir(exist_ok=True)
    _plain(base, True)
    target = base / ("cpython-" + identity[:24])
    if target.exists():
        _plain(target, True)
        _verify(target, entries)
        return target / "python.exe"
    # Stage only within the per-user directory; never overwrite an existing runtime.
    with tempfile.TemporaryDirectory(prefix=".stage-", dir=base) as tmp:
        staged = Path(tmp) / "runtime"
        staged.mkdir()
        (staged / 'Lib').mkdir()
        (staged / 'DLLs').mkdir()
        for name, _, _ in entries:
            dst = staged / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / name, dst)
        _verify(staged, entries)
        try:
            staged.rename(target)
        except OSError:
            if not target.is_dir():
                raise
            _plain(target, True)
            _verify(target, entries)
    return target / "python.exe"


