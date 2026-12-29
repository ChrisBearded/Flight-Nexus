"""Local camera selection and on-demand enumeration for embedded Flight Nexus.

No capture hardware opens during imports, UI initialization or option selection.
Enumeration is explicitly requested and may be run on a background thread.
Camera indices follow OpenCV DirectShow ordering; friendly names aren't assumed.
"""
from __future__ import annotations
import json
import re
import sys
from pathlib import Path

MAX_CAMERA_INDEX = 5

def camera_label(index: int) -> str:
    return f"Camera {index} (default)" if index == 0 else f"Camera {index}"

def camera_from_label(label: str) -> int:
    match = re.fullmatch(r"Camera ([0-5])(?: \(default\))?", label)
    if not match:
        raise ValueError("Choose a camera from the list")
    return int(match.group(1))

def load_camera_index(path: Path) -> int:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        index = data["camera_index"]
        if data.get("schema") == 1 and type(index) is int and 0 <= index <= MAX_CAMERA_INDEX:
            return index
    except (FileNotFoundError, OSError, ValueError, KeyError, TypeError):
        pass
    return 0

def save_camera_index(path: Path, index: int) -> None:
    if type(index) is not int or not 0 <= index <= MAX_CAMERA_INDEX:
        raise ValueError("Camera index must be 0–5")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps({"schema": 1, "camera_index": index}, indent=2)+"\n",
                       encoding="utf-8")
        tmp.replace(path)
    finally:
        if tmp.exists():
            tmp.unlink()

def find_available_cameras(open_camera=None) -> list[int]:
    """Probe DirectShow camera indices 0–5; immediately release each handle.

    Device mapping is not guessed from PnP friendly names. The UI must refuse
    discovery while tracking is active because the webcam may be exclusive.
    """
    if open_camera is None:
        import cv2
        api = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        open_camera = lambda i: cv2.VideoCapture(i, api)
    found = []
    for index in range(MAX_CAMERA_INDEX + 1):
        capture = None
        try:
            capture = open_camera(index)
            if capture is not None and capture.isOpened():
                okay, _ = capture.read()
                if okay:
                    found.append(index)
        except Exception:
            continue
        finally:
            if capture is not None:
                try:
                    capture.release()
                except Exception:
                    pass
    return found
