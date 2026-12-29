"""First-run provider downloads. Never runs without explicit setup approval."""
import hashlib, json, os, pathlib, shutil, subprocess, sys, tempfile, urllib.request, zipfile, traceback
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
SITE=ROOT/'runtime'/'Lib'/'site-packages'
STATE=ROOT/'provider-dependencies.json'
LOG=ROOT/'provider-setup.log'
SPEC=json.loads((ROOT/'app'/'provider-manifest.json').read_text(encoding='utf-8'))
def log(msg):
    with LOG.open('a',encoding='utf-8') as f: f.write(str(msg)+'\n')
def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def download(spec,dest):
    log('Downloading '+spec['url'])
    import ssl, certifi
    context=ssl.create_default_context(cafile=certifi.where())
    context.load_default_certs()
    log('TLS verification enabled; bundled CA store plus Windows trusted roots')
    with urllib.request.urlopen(spec['url'],timeout=60,context=context) as response,dest.open('xb') as out:
        shutil.copyfileobj(response,out,1024*1024)
    if sha(dest)!=spec['sha256']: raise RuntimeError('Provider download checksum mismatch')
def tesseract_ok(p):
    try:
        return all((p/n).is_file() and sha(p/n)==h for n,h in SPEC['tesseract']['files'].items())
    except OSError: return False
def find_tesseract():
    candidates=[]
    try: candidates.append(Path(json.loads(STATE.read_text())['tesseract']))
    except (OSError,ValueError,KeyError): pass
    for name in ('ProgramW6432','ProgramFiles','ProgramFiles(x86)'):
        if os.environ.get(name): candidates.append(Path(os.environ[name])/'Tesseract-OCR')
    for p in dict.fromkeys(candidates):
        if tesseract_ok(p): return p
    return None
def pygame_ok():
    return (SITE/'pygame'/'__init__.py').is_file() and (SITE/'pygame'/'SDL2.dll').is_file() and (SITE/'pygame_ce-2.5.8.dist-info'/'METADATA').is_file() and (ROOT/'pygame-provider-completed').is_file()
def install_pygame(tmp):
    wheel=tmp/'pygame.whl'
    download(SPEC['pygame'],wheel)
    staged=tmp/'wheel'
    staged.mkdir()
    with zipfile.ZipFile(wheel) as z:
        for info in z.infolist():
            parts=pathlib.PurePosixPath(info.filename).parts
            if not parts or parts[0] not in ('pygame','pygame_ce-2.5.8.dist-info') or any(p in ('..','.') or ':' in p or '\\' in p for p in parts): raise RuntimeError('Unexpected wheel path')
            dest=staged.joinpath(*parts)
            if info.is_dir(): dest.mkdir(parents=True,exist_ok=True); continue
            dest.parent.mkdir(parents=True,exist_ok=True)
            with z.open(info) as f,dest.open('xb') as out: shutil.copyfileobj(f,out)
    for name in ('pygame','pygame_ce-2.5.8.dist-info'):
        dst=SITE/name
        if dst.exists(): shutil.rmtree(dst)
        os.replace(staged/name,dst)
    # The user may replace the installed libraries later; do not overwrite on routine launches.
    (ROOT/'pygame-provider-completed').write_text(SPEC['pygame']['sha256'])
    log('Official Pygame wheel installed')
def install_tesseract(tmp):
    installer=tmp/'tesseract-setup.exe'
    download(SPEC['tesseract'],installer)
    ps=tmp/'install.ps1'
    ps.write_text("$ErrorActionPreference='Stop'\n$p=Start-Process -FilePath (Join-Path $PSScriptRoot 'tesseract-setup.exe') -Verb RunAs -Wait -PassThru\nexit $p.ExitCode\n",encoding='utf-8')
    log('Opening original Tesseract installer with user approval')
    p=subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','RemoteSigned','-File',str(ps)],creationflags=subprocess.CREATE_NO_WINDOW)
    if p.returncode!=0: raise RuntimeError('Tesseract installer exit '+str(p.returncode))
    found=find_tesseract()
    if found: return found
    import tkinter as tk
    from tkinter import filedialog
    r=tk.Tk();r.withdraw()
    folder=filedialog.askdirectory(title='Select the installed Tesseract-OCR folder (English and OSD data required)',parent=r)
    r.destroy()
    if folder and tesseract_ok(Path(folder)): return Path(folder)
    raise RuntimeError('Exact Tesseract 5.5.3 files not found. Install the pinned version with English and orientation data, then retry.')

def native_ok():
    return all((ROOT/prefix/n).is_file() for spec in SPEC['native_audio'].values() for prefix in spec['prefixes'] for n in spec['files']) and (ROOT/'native-audio-provider-completed').is_file()
def install_native_audio(tmp):
    for name,spec in SPEC['native_audio'].items():
        wheel=tmp/(name+'.whl')
        download(spec,wheel)
        with zipfile.ZipFile(wheel) as z:
            for n,expected in spec['files'].items():
                data=z.read(n)
                if hashlib.sha256(data).hexdigest()!=expected: raise RuntimeError('Audio native file mismatch: '+n)
                for prefix in spec['prefixes']:
                    dest=ROOT/prefix/n
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    staged=dest.with_name(dest.name+'.partial')
                    staged.write_bytes(data)
                    os.replace(staged,dest)
        log('Installed pinned native files from '+name+' (Windows x64 only)')
    (ROOT/'native-audio-provider-completed').write_text('verified')

def opencv_ok():
    spec=SPEC['opencv']
    try:
        return ((ROOT/'opencv-provider-completed').read_text()==spec['sha256']
                and (SITE/'cv2'/'cv2.pyd').is_file()
                and (SITE/'cv2'/'opencv_videoio_ffmpeg510_64.dll').is_file()
                and (SITE/'opencv_contrib_python-5.1.0.95.dist-info'/'METADATA').is_file()
                and not (SITE/'opencv_python_headless-5.0.0.93.dist-info').exists()
                and not (SITE/'cv2'/'opencv_videoio_ffmpeg500_64.dll').exists())
    except OSError:return False

def install_opencv(tmp):
    spec=SPEC['opencv']
    wheel=tmp/'opencv.whl'
    download(spec,wheel)
    if wheel.stat().st_size!=spec['size']:raise RuntimeError('OpenCV wheel size mismatch')
    stage=tmp/'cvstage';stage.mkdir()
    allowed=set(spec['directories']);expected=spec['files'];seen=set()
    with zipfile.ZipFile(wheel) as z:
        for info in z.infolist():
            n=info.filename;parts=pathlib.PurePosixPath(n).parts
            if not parts or parts[0] not in allowed or any(p in ('..','.') or ':' in p or '\\' in p for p in parts):
                raise RuntimeError('Unexpected OpenCV wheel path')
            if info.is_dir():continue
            if n in seen or n not in expected:raise RuntimeError('Unexpected or duplicate OpenCV file')
            seen.add(n)
            dest=stage.joinpath(*parts);dest.parent.mkdir(parents=True,exist_ok=True)
            with z.open(info) as src,dest.open('xb') as dst:shutil.copyfileobj(src,dst)
            if sha(dest)!=expected[n]:raise RuntimeError('OpenCV wheel file checksum mismatch: '+n)
    if seen!=set(expected):raise RuntimeError('Incomplete OpenCV wheel')
    # Do not overwrite an existing independently installed or user-modified package.
    if any((SITE/n).exists() for n in allowed) or (SITE/'opencv_python_headless-5.0.0.93.dist-info').exists():
        raise RuntimeError('Unexpected existing OpenCV package; use a fresh application cache')
    installed=[]
    marker=ROOT/'opencv-provider-completed'
    try:
        for n in sorted(allowed):
            dst=SITE/n;os.replace(stage/n,dst);installed.append(dst)
        marker.write_text(spec['sha256'])
    except Exception:
        marker.unlink(missing_ok=True)
        for dst in installed:shutil.rmtree(dst)
        raise
    log('Official pinned OpenCV Contrib wheel installed, including publisher FFmpeg binary')

def shapely_ok():
    spec=SPEC['shapely']
    try:
        return ((ROOT/'shapely-provider-completed').read_text()==spec['sha256']
                and all((SITE/n).is_file() for n in spec['files'] if n.endswith(('.dll','.pyd')))
                and (SITE/'shapely-2.2.0.dist-info'/'METADATA').is_file())
    except OSError:return False

def install_shapely(tmp):
    spec=SPEC['shapely']
    wheel=tmp/'shapely.whl'
    download(spec,wheel)
    if wheel.stat().st_size!=spec['size']:raise RuntimeError('Shapely wheel size mismatch')
    stage=tmp/'shstage';stage.mkdir()
    allowed=set(spec['directories']);expected=spec['files'];seen=set()
    with zipfile.ZipFile(wheel) as z:
        for info in z.infolist():
            n=info.filename;parts=pathlib.PurePosixPath(n).parts
            if not parts or parts[0] not in allowed or any(p in ('..','.') or ':' in p or '\\' in p for p in parts):
                raise RuntimeError('Unexpected Shapely wheel path')
            if info.is_dir():continue
            if n in seen or n not in expected:raise RuntimeError('Unexpected or duplicate Shapely file')
            seen.add(n)
            dest=stage.joinpath(*parts);dest.parent.mkdir(parents=True,exist_ok=True)
            with z.open(info) as src,dest.open('xb') as dst:shutil.copyfileobj(src,dst)
            if sha(dest)!=expected[n]:raise RuntimeError('Shapely wheel file checksum mismatch: '+n)
    if seen!=set(expected):raise RuntimeError('Incomplete Shapely wheel')
    # Do not overwrite an existing independently installed or user-modified package.
    if any((SITE/n).exists() for n in allowed):
        raise RuntimeError('Unexpected existing Shapely package; use a fresh application cache')
    installed=[]
    marker=ROOT/'shapely-provider-completed'
    try:
        for n in sorted(allowed):
            dst=SITE/n;os.replace(stage/n,dst);installed.append(dst)
        marker.write_text(spec['sha256'])
    except Exception:
        marker.unlink(missing_ok=True)
        for dst in installed:shutil.rmtree(dst)
        raise
    log('Official pinned Shapely wheel installed, including GEOS')

def numpy_ok():
    spec=SPEC['numpy']
    try:
        return ((ROOT/'numpy-provider-completed').read_text()==spec['sha256']
                and all((SITE/n).is_file() for n in spec['files'] if n.endswith(('.dll','.pyd')))
                and (SITE/'numpy-2.5.4.dist-info'/'METADATA').is_file())
    except OSError:return False

def install_numpy(tmp):
    spec=SPEC['numpy']
    wheel=tmp/'numpy.whl'
    download(spec,wheel)
    if wheel.stat().st_size!=spec['size']:raise RuntimeError('NumPy wheel size mismatch')
    stage=tmp/'npstage';stage.mkdir()
    allowed=set(spec['directories']);expected=spec['files'];seen=set()
    with zipfile.ZipFile(wheel) as z:
        for info in z.infolist():
            n=info.filename;parts=pathlib.PurePosixPath(n).parts
            if not parts or parts[0] not in allowed or any(p in ('..','.') or ':' in p or '\\' in p for p in parts):
                raise RuntimeError('Unexpected NumPy wheel path')
            if info.is_dir():continue
            if n in seen or n not in expected:raise RuntimeError('Unexpected or duplicate NumPy file')
            seen.add(n)
            dest=stage.joinpath(*parts);dest.parent.mkdir(parents=True,exist_ok=True)
            with z.open(info) as src,dest.open('xb') as dst:shutil.copyfileobj(src,dst)
            if sha(dest)!=expected[n]:raise RuntimeError('NumPy wheel file checksum mismatch: '+n)
    if seen!=set(expected):raise RuntimeError('Incomplete NumPy wheel')
    # Do not overwrite an existing independently installed or user-modified package.
    if any((SITE/n).exists() for n in allowed):
        raise RuntimeError('Unexpected existing NumPy package; use a fresh application cache')
    installed=[]
    marker=ROOT/'numpy-provider-completed'
    try:
        for n in sorted(allowed):
            dst=SITE/n;os.replace(stage/n,dst);installed.append(dst)
        marker.write_text(spec['sha256'])
    except Exception:
        marker.unlink(missing_ok=True)
        for dst in installed:shutil.rmtree(dst)
        raise
    log('Official pinned NumPy wheel installed, including OpenBLAS')


def voice_providers_ok():
    try:
        marker=ROOT/'voice-providers-completed'
        return marker.read_text()==json.dumps({k:v['sha256'] for k,v in SPEC['voice_providers'].items()},sort_keys=True) and all((ROOT/'sherpa_deps'/dest).is_file() and sha(ROOT/'sherpa_deps'/dest)==entry['sha256'] for spec in SPEC['voice_providers'].values() for dest,entry in spec['files'].items())
    except OSError:return False

def install_voice_providers(tmp):
    staged=tmp/'speech-deps';staged.mkdir()
    for name,spec in SPEC['voice_providers'].items():
        wheel=tmp/(name+'.whl')
        download(spec,wheel)
        if wheel.stat().st_size!=spec['size']:raise RuntimeError('Speech wheel size mismatch')
        with zipfile.ZipFile(wheel) as z:
            for dest,entry in spec['files'].items():
                parts=pathlib.PurePosixPath(dest).parts
                if not parts or any(p in ('..','.') or ':' in p or '\\' in p for p in parts) or dest.startswith('/'):raise RuntimeError('Invalid speech destination')
                data=z.read(entry['member'])
                if hashlib.sha256(data).hexdigest()!=entry['sha256']:raise RuntimeError('Speech file checksum mismatch: '+dest)
                target=staged.joinpath(*parts);target.parent.mkdir(parents=True,exist_ok=True)
                with target.open('xb') as f:f.write(data)
        log('Verified direct publisher speech package: '+name)
    dst=ROOT/'sherpa_deps'
    if dst.exists():raise RuntimeError('Unexpected existing speech dependencies; use a fresh application cache')
    os.replace(staged,dst)
    (ROOT/'voice-providers-completed').write_text(json.dumps({k:v['sha256'] for k,v in SPEC['voice_providers'].items()},sort_keys=True))
    if not voice_providers_ok():raise RuntimeError('Installed speech dependency verification failed')

def main():
    check='--check' in sys.argv
    p=find_tesseract()
    if check:
        log('Check: pygame='+str(pygame_ok())+' native_audio='+str(native_ok())+' tesseract='+str(p))
        if not (pygame_ok() and native_ok() and opencv_ok() and shapely_ok() and numpy_ok() and voice_providers_ok() and p): return 2
    else:
        if '--install' not in sys.argv: return 2
        with tempfile.TemporaryDirectory(prefix='provider-',dir=ROOT) as d:
            tmp=Path(d)
            if not pygame_ok(): install_pygame(tmp)
            if not numpy_ok(): install_numpy(tmp)
            if not opencv_ok(): install_opencv(tmp)
            if not shapely_ok(): install_shapely(tmp)
            if not native_ok(): install_native_audio(tmp)
            if not voice_providers_ok(): install_voice_providers(tmp)
            if p is None: p=install_tesseract(tmp)
    STATE.write_text(json.dumps({'tesseract':str(p)},indent=2),encoding='utf-8')
    log('Provider dependencies ready: '+str(p))
    return 0
if __name__=='__main__':
    try: sys.exit(main())
    except Exception: log(traceback.format_exc()); sys.exit(1)
