"""Camera-preview-only face lock overlay for Flight Nexus v26.

The game-facing estimator and the webcam frame analysis are unchanged. Draw
on the displayed frame only, after the pose computation has completed.
"""
import cv2
import numpy as np

ORANGE_BGR=(0, 155, 255)

def draw_face_lock_overlay(frame, roi, locked, vertical_offset=0.0):
    """Return frame with bright orange ROI border only while face has a pose.

    ROI is (x, y, width, height) in original camera pixel coordinates.
    Out-of-frame, invalid and lost-detection ROIs safely leave pixels alone.
    """
    if not locked or roi is None:
        return frame
    if not isinstance(frame, np.ndarray) or frame.ndim != 3 or frame.shape[2] != 3:
        return frame
    try:
        x, y, width, height = (float(v) for v in roi)
    except (TypeError, ValueError):
        return frame
    if not np.isfinite((x,y,width,height)).all() or width <= 1 or height <= 1:
        return frame
    # Offset is only applied to preview pixels; no face/model/game calculations change.
    try:
        shift=float(vertical_offset)
    except (ValueError,TypeError):
        shift=0.0
    if not np.isfinite(shift):
        shift=0.0
    y += max(-2.0,min(2.0,shift))*height
    h,w=frame.shape[:2]
    x1=max(0,min(w-1,int(round(x))))
    y1=max(0,min(h-1,int(round(y))))
    x2=max(0,min(w-1,int(round(x+width))))
    y2=max(0,min(h-1,int(round(y+height))))
    if x2 <= x1 or y2 <= y1:
        return frame
    cv2.rectangle(frame,(x1,y1),(x2,y2),ORANGE_BGR,3,cv2.LINE_AA)
    label="FACE LOCK - TRACKING"
    tx=max(2,min(x1,w-215))
    ty=(y1-10) if y1 >= 35 else min(h-8,y2+24)
    cv2.putText(frame,label,(tx,ty),cv2.FONT_HERSHEY_SIMPLEX,.6,
                ORANGE_BGR,2,cv2.LINE_AA)
    return frame
