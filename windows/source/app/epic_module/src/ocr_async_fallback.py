"""Best-effort, nonblocking Tesseract fallback for the fixed Ironclad HUD.

RapidOCR gets first priority. This worker never delays a time-sensitive scan.
Old OCR results are dropped rather than passed off as fresh distances.
"""
from __future__ import annotations
import re
import threading
import time
from PIL import Image, ImageOps
import pytesseract

_lock = threading.Lock()
_busy = False
_last_submit = -1000.0
_completed = None

def _recognize(image):
    base = ImageOps.grayscale(image).resize(
        (image.width * 8, image.height * 8), Image.Resampling.BICUBIC)
    opts = '--psm 7 -c tessedit_char_whitelist=0123456789.,GMkm'
    for cutoff in (180, 210, None):
        view = base.point(lambda p: 255 if p >= cutoff else 0) if cutoff else base
        try:
            raw = pytesseract.image_to_string(view, config=opts, timeout=0.8).strip()
        except (RuntimeError, OSError):
            continue
        raw = raw.replace(',', '.').replace(' ', '').replace('\n', '')
        match = re.search(r'(\d+(?:\.\d+)?)(Gm|Mm|km)', raw, re.I)
        if match:
            value = float(match.group(1)) * {'gm': 1_000_000, 'mm': 1_000, 'km': 1}[match.group(2).lower()]
            if 0 < value < 100_000_000:
                return value, raw
    return None

def _worker(image, captured_at):
    global _completed, _busy
    try:
        result = _recognize(image)
    except Exception:
        result = None
    with _lock:
        _completed = (captured_at, result)
        _busy = False

def read(image, *, tracking=False):
    """Return only fresh completed fallback readings; never wait for OCR."""
    global _completed, _busy, _last_submit
    now = time.monotonic()
    with _lock:
        completed = _completed
        _completed = None
        # Limit heavy fallback work while searching. Confirmed travel gets more
        # opportunities, but never multiple simultaneous subprocess chains.
        minimum_gap = 0.8 if tracking else 2.8
        if not _busy and now - _last_submit >= minimum_gap:
            _busy = True
            _last_submit = now
            threading.Thread(target=_worker, args=(image.copy(), now),
                             name='serenity-tesseract-fallback',
                             daemon=True).start()
    if completed is None:
        return None
    captured_at, result = completed
    max_age = 0.8 if tracking else 2.0
    return result if result is not None and now - captured_at <= max_age else None
