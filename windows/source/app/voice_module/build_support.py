"""Build helper: restore Windows Vosk DLLs and audit the portable distribution.

PyInstaller may freeze Python modules without creating the `vosk` folder that
Vosk's import-time `os.add_dll_directory()` requires.  Rather than modifying
system DLL paths, copy the package's DLLs into the *frozen* `vosk` directory.
"""
from __future__ import annotations
import argparse
import importlib.util
import shutil
from pathlib import Path


def get_vosk_package_dir() -> Path:
    spec = importlib.util.find_spec('vosk')
    if spec is None or spec.origin is None:
        raise RuntimeError('Vosk is not installed in the build environment.')
    folder = Path(spec.origin).resolve().parent
    if not folder.is_dir():
        raise RuntimeError(f'Vosk package folder was not found: {folder}')
    return folder


def dll_files(folder: Path) -> list[Path]:
    found = sorted(x for x in folder.rglob('*.dll') if x.is_file())
    if not any(x.name.lower() == 'libvosk.dll' for x in found):
        raise RuntimeError(f'libvosk.dll was not found in Vosk package folder: {folder}')
    return found


def restore_and_verify(vosk_dir: Path, dist: Path) -> list[Path]:
    """Restore original DLL directory structure, then verify all Windows DLLs exist."""
    dlls = dll_files(vosk_dir)
    internal = dist / '_internal'
    if not internal.is_dir():
        raise RuntimeError(f'Invalid PyInstaller output; _internal not found: {internal}')
    out_dir = internal / 'vosk'
    out_dir.mkdir(parents=True, exist_ok=True)
    copied = []
    for src in dlls:
        dest = out_dir / src.relative_to(vosk_dir)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        if not dest.is_file() or dest.stat().st_size != src.stat().st_size:
            raise RuntimeError(f'Vosk DLL copy verification failed: {dest}')
        copied.append(dest)
    if not (out_dir / 'libvosk.dll').is_file():
        raise RuntimeError('Expected _internal/vosk/libvosk.dll in portable distribution.')
    return copied


def verify(dist: Path) -> bool:
    exe = dist / 'Serenity_Companion.exe'
    dll = dist / '_internal' / 'vosk' / 'libvosk.dll'
    if not exe.is_file():
        raise RuntimeError(f'EXE missing: {exe}')
    if not dll.is_file() or dll.stat().st_size == 0:
        raise RuntimeError(f'Bundled Vosk DLL missing or empty: {dll}')
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description='Validate bundled Vosk Windows native libraries')
    parser.add_argument('--dist', default='Build/dist/Serenity_Companion')
    args = parser.parse_args()
    dist = Path(args.dist).resolve()
    package = get_vosk_package_dir()
    print(f'Vosk installed at: {package}')
    copied = restore_and_verify(package, dist)
    verify(dist)
    for file in copied:
        print(f'Bundled DLL: {file} ({file.stat().st_size:,} bytes)')
    print('OK: Vosk libraries placed in the required _internal\vosk folder.')


if __name__ == '__main__':
    main()
