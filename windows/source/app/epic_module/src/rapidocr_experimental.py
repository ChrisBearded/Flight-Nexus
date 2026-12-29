"""Optional primary OCR engine for the separately-built 1.4.3 experiment.

If RapidOCR is missing or cannot read an image, the unchanged Tesseract
routine in engine_auto / engine_ironclad takes over automatically. This module
never modifies game files or sends keyboard input.
"""
from __future__ import annotations
import re

_MODEL = None
_UNAVAILABLE = False
_RE = re.compile(r"\s*(\d{1,4}(?:[.,]\d{1,3})?)\s*(Gm|Mm|km)\s*", re.I)


def _parse_strict(text: str):
    match = _RE.fullmatch(str(text).strip(' |:;[]()<>~'))
    if match is None:
        return None
    km = float(match.group(1).replace(',', '.')) * {
        'gm': 1_000_000, 'mm': 1_000, 'km': 1
    }[match.group(2).lower()]
    return (km, match.group(0).strip()) if 0 < km < 100_000_000 else None


def read(image, parser=None):
    """Read a HUD crop. Requires exactly one unambiguous distance candidate."""
    global _MODEL, _UNAVAILABLE
    if _UNAVAILABLE:
        return None
    try:
        if _MODEL is None:
            from rapidocr import RapidOCR
            # The HUD crop already isolates a single distance line. Bypass the
            # costly text-detector and orientation classifier; recognize directly.
            # Keep only two inference threads to leave Star Citizen CPU headroom.
            _MODEL = RapidOCR(params={
                'Global.use_det': False,
                'Global.use_cls': False,
                'EngineConfig.onnxruntime.intra_op_num_threads': 2,
                'EngineConfig.onnxruntime.inter_op_num_threads': 1,
            })
        import numpy as np
        from PIL import ImageOps

        # Upscale the small numeric HUD line for the neural recognition model.
        view = ImageOps.autocontrast(image.convert('RGB'))
        view = view.resize((max(1, view.width * 4), max(1, view.height * 4)))
        result = _MODEL(np.asarray(view))
        lines = getattr(result, 'txts', None)
        scores = getattr(result, 'scores', None)
        if lines is None and isinstance(result, (list, tuple)) and result:
            records = result[0]
            if records:
                lines = [record[1] for record in records if len(record)>1 and isinstance(record[1],str)]
        if not lines:
            return None
        accepted = []
        for idx,line in enumerate(lines):
            # Do not treat uncertain hallucinations as verified distance data.
            if scores is not None and idx < len(scores) and scores[idx] is not None:
                if float(scores[idx]) < 0.5:
                    continue
            candidate = parser(str(line)) if parser else _parse_strict(str(line))
            if candidate is not None and 0 < candidate[0] < 100_000_000:
                accepted.append(candidate)
        # Do not choose arbitrarily among multiple unrelated HUD waypoints.
        return accepted[0] if len(accepted) == 1 else None
    except (ImportError, OSError):
        _UNAVAILABLE = True
        return None
    except Exception:
        # Experimental OCR must never crash the engine. The regular
        # Tesseract path remains available for all scan modes.
        return None
