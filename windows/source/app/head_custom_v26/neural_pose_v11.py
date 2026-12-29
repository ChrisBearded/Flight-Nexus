"""Flight Nexus experimental model adapter. References local OpenTrack ONNX models read-only.

This is NOT OpenTrack itself or an identical port of its complete filtering/pipeline.
No camera access, stored frames, network services, or runtime OpenTrack dependency here.
"""
from collections import deque
from pathlib import Path
import math
import cv2
import numpy as np
import onnxruntime as ort

MODEL_DIR = Path(r"C:\Program Files (x86)\opentrack\modules\models")
LOCALIZER = MODEL_DIR / "head-localizer.onnx"
POSE = MODEL_DIR / "head-pose-0.2-small.onnx"


def quat_to_matrix(q_xyzw):
    q = np.asarray(q_xyzw, dtype=np.float64).reshape(4)
    if not np.isfinite(q).all() or np.linalg.norm(q) < 0.1:
        raise ValueError("Invalid model quaternion")
    x, y, z, w = q / np.linalg.norm(q)
    return np.array([
        [1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
        [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
        [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]
    ], dtype=np.float64)


def relative_euler_deg(q_xyzw, neutral_xyzw):
    current = quat_to_matrix(q_xyzw)
    neutral = quat_to_matrix(neutral_xyzw)
    delta = current @ neutral.T
    # Returns pitch/yaw/roll angles in degrees; orientation checked in-game.
    return np.array(cv2.RQDecomp3x3(delta)[0], dtype=np.float64)


def normalized_pose_input(patch, shape=(129, 129)):
    if patch.ndim != 2 or patch.size == 0:
        raise ValueError("Expected nonempty grayscale patch")
    resized = cv2.resize(patch, (shape[1],shape[0]), interpolation=cv2.INTER_AREA)
    bright = int(np.quantile(resized, 0.90))
    scale = (0.45 / max(5,bright)) if bright < 127 else (1. / 255.)
    return np.ascontiguousarray((resized.astype(np.float32)*scale-0.5)[None,None,:,:])


class NeuralPoseEstimator:
    """Independent Python wrapper of read-only OpenTrack model assets.

    Runs localizer and quaternion pose model; requires a stable centered
    12-sample window before allowing any movement output.
    """
    def __init__(self, model_dir=MODEL_DIR, samples=12):
        model_dir = Path(model_dir)
        for name in ("head-localizer.onnx","head-pose-0.2-small.onnx"):
            if not (model_dir/name).is_file():
                raise FileNotFoundError(f"Required locally installed NeuralNet model missing: {name}")
        options=ort.SessionOptions()
        options.intra_op_num_threads=2
        options.inter_op_num_threads=1
        self.localizer=ort.InferenceSession(str(model_dir/"head-localizer.onnx"),
                                              sess_options=options,providers=["CPUExecutionProvider"])
        self.pose=ort.InferenceSession(str(model_dir/"head-pose-0.2-small.onnx"),
                                         sess_options=options,providers=["CPUExecutionProvider"])
        self.samples = samples
        self.reset()

    def reset(self):
        self.calibration = deque(maxlen=self.samples)
        self.neutral = None
        self.roi = None
        self.valid_samples = 0
        self.last_error = ""

    @property
    def calibration_count(self):
        return len(self.calibration)

    def _infer(self, frame):
        gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
        height,width=gray.shape[:2]
        resized=cv2.resize(gray,(288,224),interpolation=cv2.INTER_AREA)
        box_input=np.ascontiguousarray((resized.astype(np.float32)/255. - .5)[None,None,:,:])
        outputs=self.localizer.run(["logit_box"],{"x":box_input})[0].reshape(-1)
        if not np.isfinite(outputs).all():
            return None
        confidence=1./(1.+np.exp(-np.clip(float(outputs[0]),-30,30)))
        if confidence < .55:
            return None
        x0=(float(outputs[1])+1.)*width/2.
        y0=(float(outputs[2])+1.)*height/2.
        x1=(float(outputs[3])+1.)*width/2.
        y1=(float(outputs[4])+1.)*height/2.
        if x1 <= x0 or y1 <= y0:
            return None
        boxw=x1-x0
        boxh=y1-y0
        side=int(max(boxw,boxh))
        if side<48 or side>max(width,height)*1.8:
            return None
        center=((x0+x1)*.5,(y0+y1)*.5)
        cropped=cv2.getRectSubPix(gray,(side,side),center)
        tensor=normalized_pose_input(cropped)
        quats=self.pose.run(["quat"],{"x":tensor})[0].reshape(4)
        if not np.isfinite(quats).all() or np.linalg.norm(quats) < .5:
            return None
        self.roi=(round(x0),round(y0),round(x1-x0),round(y1-y0))
        return quats / np.linalg.norm(quats)

    def update(self, frame, face=None, recenter=False):
        if recenter:
            self.reset()
        try:
            quat=self._infer(frame)
            if quat is None:
                self.last_error="Model could not confidently locate a head"
                return None
            if self.neutral is None:
                if self.calibration and np.dot(quat,self.calibration[0])<0:
                    quat = -quat
                self.calibration.append(quat)
                self.valid_samples += 1
                if len(self.calibration) < self.samples:
                    self.last_error="Calibrating center"
                    return None
                reference=np.mean(np.stack(self.calibration),axis=0)
                reference=reference/np.linalg.norm(reference)
                # Reject moving-head calibration; only lock after stable center.
                deviations=[2*np.rad2deg(np.arccos(np.clip(abs(np.dot(q,reference)),0,1)))
                             for q in self.calibration]
                if max(deviations)>5.5:
                    self.calibration.popleft()
                    self.last_error="Hold head still to calibrate center"
                    return None
                self.neutral=reference
            angles=relative_euler_deg(quat,self.neutral)
            if not np.isfinite(angles).all() or np.max(np.abs(angles))>90:
                self.last_error="Rejected implausible head angle"
                return None
            self.last_error=""
            return angles
        except (cv2.error,ValueError,RuntimeError,IndexError) as exc:
            self.last_error=str(exc)
            return None
