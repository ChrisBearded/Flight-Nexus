"""Local affirmative consent and optional model provisioning."""
import json, os, tempfile, hashlib, urllib.request, ssl
from datetime import datetime, timezone
from pathlib import Path
VERSION="2026-11-27.1"
URL="https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
SHA="64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"
SIZE=3758596
MODEL_DIR=Path(__file__).resolve().parent/"head_custom_v26"/"provider-models"
TERMS="https://developers.google.com/edge/mediapipe/legal/tos"
PRIVACY="https://policies.google.com/privacy"
def root():
    return Path(os.environ["FLIGHT_NEXUS_DATA_DIR"])/"head-tracker"
def decision():
    try:
        d=json.loads((root()/"mediapipe-consent.json").read_text(encoding="utf-8"))
        if d.get("version")==VERSION and type(d.get("agreed")) is bool:
            return d["agreed"]
    except (OSError,ValueError,TypeError,AttributeError,KeyError):pass
    return None
def record(agreed):
    if type(agreed) is not bool:raise ValueError("Explicit decision required")
    p=root();p.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=p,prefix=".consent-")
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump({"version":VERSION,"agreed":agreed,"timestamp":datetime.now(timezone.utc).isoformat()},f)
            f.flush();os.fsync(f.fileno())
        os.replace(tmp,p/"mediapipe-consent.json")
    finally:
        Path(tmp).unlink(missing_ok=True)
def require():
    if decision() is not True:raise PermissionError("Head Tracker needs your MediaPipe consent.")
def valid_model(p):
    try:return p.is_file() and p.stat().st_size==SIZE and hashlib.sha256(p.read_bytes()).hexdigest()==SHA
    except OSError:return False
def model_path():
    require()
    return MODEL_DIR/"face_landmarker.task"
def provision():
    p=model_path()
    if valid_model(p):return p
    p.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=p.parent,prefix=".model-")
    try:
        with os.fdopen(fd,"wb") as f:
            ca=Path(__file__).resolve().parent.parent/'runtime'/'Lib'/'site-packages'/'certifi'/'cacert.pem'
            if not ca.is_file():raise RuntimeError('Bundled TLS certificate store missing. Repair Flight Nexus.')
            context=ssl.create_default_context(cafile=str(ca))
            with urllib.request.urlopen(URL,timeout=20,context=context) as r:
                if r.geturl()!=URL:raise RuntimeError("Unexpected model download redirect")
                data=r.read(SIZE+1)
            if len(data)!=SIZE or hashlib.sha256(data).hexdigest()!=SHA:raise RuntimeError("Model checksum mismatch")
            require()
            f.write(data);f.flush();os.fsync(f.fileno())
        require()
        os.replace(tmp,p)
        return p
    finally:Path(tmp).unlink(missing_ok=True)
def dialog(parent):
    import tkinter as tk
    from tkinter import ttk
    import webbrowser
    w=tk.Toplevel(parent);w.title("Head Tracker - Privacy Notice")
    w.transient(parent);w.geometry("580x560");w.minsize(440,420)
    result=[None]
    text=Path(__file__).with_name("MEDIAPIPE_PRIVACY_NOTICE.txt").read_text(encoding="utf-8")
    frame=ttk.Frame(w,padding=14);frame.pack(fill="both",expand=True)
    body=tk.Text(frame,wrap="word",font=("Segoe UI",10),padx=8,pady=8)
    bar=ttk.Scrollbar(frame,command=body.yview);body.configure(yscrollcommand=bar.set)
    bar.pack(side="right",fill="y");body.pack(fill="both",expand=True)
    body.insert("1.0",text);body.configure(state="disabled")
    for title,url in (("Google MediaPipe terms",TERMS),("Google Privacy Policy",PRIVACY)):
        ttk.Button(frame,text=title,command=lambda u=url:webbrowser.open(u)).pack(anchor="w",pady=2)
    def done(value):
        result[0]=value;w.destroy()
    buttons=ttk.Frame(frame);buttons.pack(fill="x",pady=(8,0))
    ttk.Button(buttons,text="Agree and enable Head Tracker",command=lambda:done(True)).pack(side="left")
    ttk.Button(buttons,text="Not now",command=lambda:done(False)).pack(side="right")
    w.protocol("WM_DELETE_WINDOW",lambda:done(None))
    w.bind("<Escape>",lambda e:done(None))
    w.grab_set();parent.wait_window(w)
    return result[0]
