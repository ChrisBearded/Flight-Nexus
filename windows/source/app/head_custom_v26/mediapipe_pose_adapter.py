"""Experimental local markerless head-pose backend for Flight Nexus.

This is a QA-only candidate: no camera is opened and no game output is
created by construction. Not authorized for tester distribution. Public model
assets require exact license/notice review before release.
"""
from __future__ import annotations
import math
from pathlib import Path

import numpy as np

def rotation_degrees(matrix):
    """Convert orthonormal 3x3 head relative rotation into pitch/yaw/roll."""
    r = np.asarray(matrix, dtype=np.float64)
    if r.shape != (3,3) or not np.isfinite(r).all():
        raise ValueError("Invalid 3x3 rotation")
    # Canonical axis-angle convention: Y yaw, X pitch, Z roll.
    yaw = math.degrees(math.atan2(float(r[0,2]), float(r[2,2])))
    pitch = math.degrees(math.atan2(float(-r[1,2]),
                       math.hypot(float(r[0,2]),float(r[2,2]))))
    roll = math.degrees(math.atan2(float(r[1,0]),float(r[1,1])))
    return pitch, yaw, roll

class MediaPipePoseEstimator:
    """Prototype adapter exposing the same estimator interface as v26."""

    def __init__(self, model_path):
        from head_privacy import require, valid_model, model_path as expected_model
        require()
        if Path(model_path).resolve()!=expected_model().resolve() or not valid_model(Path(model_path)):
            raise RuntimeError('Verified local model required')
        import mediapipe as mp
        self.model_path=Path(model_path).resolve()
        if not self.model_path.is_file():
            raise FileNotFoundError("Locally provisioned Face Landmarker missing")
        self.mp=mp
        options=mp.tasks.vision.FaceLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(self.model_path)),
            running_mode=mp.tasks.vision.RunningMode.VIDEO,
            num_faces=1,
            output_facial_transformation_matrixes=True,
            min_face_detection_confidence=.5,
            min_face_presence_confidence=.5,
            min_tracking_confidence=.5,
        )
        self.landmarker=mp.tasks.vision.FaceLandmarker.create_from_options(options)
        self.frame_id=0
        self.zero_orientation=None
        self.roi=None
        self.last_error=None
        self.t_ms=0
    def reset(self):
        self.zero_orientation=None
        self.roi=None
        self.last_error=None
    def update(self, frame_bgr, *, timestamp_ms=None):
        import cv2
        if frame_bgr is None or len(frame_bgr.shape)!=3 or frame_bgr.shape[2]!=3:
            raise ValueError("Expected 3-channel BGR frame")
        h,w=frame_bgr.shape[:2]
        rgb=cv2.cvtColor(frame_bgr,cv2.COLOR_BGR2RGB)
        image=self.mp.Image(image_format=self.mp.ImageFormat.SRGB,data=rgb)
        if timestamp_ms is None:
            import time
            timestamp_ms=int(time.monotonic()*1000)
        # MediaPipe requires strictly increasing timestamps for VIDEO mode.
        self.t_ms=max(self.t_ms+1,int(timestamp_ms))
        result=self.landmarker.detect_for_video(image,self.t_ms)
        landmarks=result.face_landmarks
        matrices=result.facial_transformation_matrixes
        if not landmarks or not matrices:
            self.roi=None
            self.last_error="No face detected"
            return None
        arr=np.asarray(matrices[0],dtype=np.float64)
        if arr.shape!=(4,4) or not np.isfinite(arr).all():
            self.roi=None
            self.last_error="Invalid face transform"
            return None
        orientation=arr[:3,:3]
        # Isolate pure rotation from any numeric scale introduced by the model.
        u,_,vh=np.linalg.svd(orientation)
        rot=u@vh
        if np.linalg.det(rot)<0:
            u[:,-1]*=-1
            rot=u@vh
        if self.zero_orientation is None:
            self.zero_orientation=rot.copy()
        relative=rot@self.zero_orientation.T
        pose=rotation_degrees(relative)
        xs=[lm.x for lm in landmarks[0]]
        ys=[lm.y for lm in landmarks[0]]
        left=max(0,int(min(xs)*w))
        top=max(0,int(min(ys)*h))
        right=min(w,int(max(xs)*w))
        bottom=min(h,int(max(ys)*h))
        self.roi=(left,top,max(0,right-left),max(0,bottom-top))
        self.last_error=None
        return pose
    def close(self):
        self.landmarker.close()
    def __enter__(self):
        return self
    def __exit__(self,*exc):
        self.close()
