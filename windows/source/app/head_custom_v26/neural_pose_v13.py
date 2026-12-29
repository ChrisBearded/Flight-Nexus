"""Experimental local ONNX ROI tracker v13: no OpenTrack runtime hooks.

Localizer runs on acquisition and reacquisition; pose model predicts following ROI.
Based on reference concepts in open-source OpenTrack model adapters, not a bit-exact port.
"""
import numpy as np
import cv2
from neural_pose_v11 import NeuralPoseEstimator, normalized_pose_input

def rect_iou(a,b):
    if a is None or b is None: return 0.
    x0=max(a[0],b[0]); y0=max(a[1],b[1])
    x1=min(a[0]+a[2],b[0]+b[2]); y1=min(a[1]+a[3],b[1]+b[3])
    inter=max(0.,x1-x0)*max(0.,y1-y0)
    den=a[2]*a[3]+b[2]*b[3]-inter
    return inter/den if den>0 else 0.

def decode_model_box(raw,w,h):
    raw=np.asarray(raw,dtype=float).reshape(5)
    if not np.isfinite(raw).all(): return None
    confidence=float(1./(1.+np.exp(-np.clip(raw[0],-30,30))))
    r=((raw[1]+1)*.5*w,(raw[2]+1)*.5*h,
       (raw[3]-raw[1])*.5*w,(raw[4]-raw[2])*.5*h)
    if confidence<.5 or not valid_roi(r,w,h): return None
    return r

def valid_roi(r,w,h):
    if r is None or not np.isfinite(r).all(): return False
    x,y,rw,rh=r
    return rw>=32 and rh>=32 and rw<2*w and rh<2*h and (
      -0.3*w < x+rw*.5 < 1.3*w and -0.3*h < y+rh*.5 < 1.3*h)

class NeuralPoseEstimatorV13(NeuralPoseEstimator):
    """Stable crop/tracked box with a cautious localizer-based reacquisition."""
    def reset(self):
        super().reset()
        self.localizer_roi=None
        self.failed_frames=0
        self.localization_count=0

    def localize(self,gray):
        h,w=gray.shape[:2]
        small=cv2.resize(gray,(288,224),interpolation=cv2.INTER_AREA)
        tensor=np.ascontiguousarray((small.astype(np.float32)/255.-.5)[None,None,:,:])
        output=self.localizer.run(["logit_box"],{"x":tensor})[0][0]
        self.localization_count+=1
        return decode_model_box(output,w,h)

    def _infer(self,frame):
        gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY) if frame.ndim==3 else frame
        h,w=gray.shape[:2]
        if self.roi is None:
            self.localizer_roi=self.localize(gray)
            self.roi=self.localizer_roi
            if self.roi is None: return None
        elif self.localizer_roi is None or rect_iou(self.localizer_roi,self.roi)<.25:
            detected=self.localize(gray)
            if detected is not None:
                if self.roi is None or rect_iou(detected,self.roi)<.25:
                    self.roi=detected
                self.localizer_roi=detected
        x,y,bw,bh=self.roi
        side=int(round(max(bw,bh)))
        if side<32 or side>max(w,h)*1.8: 
            self.roi=None
            return None
        c=(float(np.clip(x+bw/2,0,w)),float(np.clip(y+bh/2,0,h)))
        crop=cv2.getRectSubPix(gray,(side,side),c)
        output=self.pose.run(["quat","box"],{"x":normalized_pose_input(crop)})
        q=np.asarray(output[0][0],dtype=np.float64)
        box=np.asarray(output[1][0],dtype=np.float64)
        if not np.isfinite(q).all() or np.linalg.norm(q)<.5 or not np.isfinite(box).all():
            self.failed_frames+=1
            if self.failed_frames>2:self.roi=None
            return None
        predicted=(c[0]+side*.5*box[0],c[1]+side*.5*box[1],
                   side*.5*(box[2]-box[0]),side*.5*(box[3]-box[1]))
        if not valid_roi(predicted,w,h):
            self.failed_frames+=1
            if self.failed_frames>2:self.roi=None
            return None
        # Use OpenTrack-like rapid ROI following instead of the former lagging .25 value.
        cx=x+bw*.5; cy=y+bh*.5
        ncx=predicted[0]+predicted[2]*.5; ncy=predicted[1]+predicted[3]*.5
        alpha=0.40  # moderate ROI response; limits repeated re-localization on crop drift
        sw=bw+alpha*(predicted[2]-bw)
        sh=bh+alpha*(predicted[3]-bh)
        tx=cx+alpha*(ncx-cx)
        ty=cy+alpha*(ncy-cy)
        self.roi=(tx-sw*.5,ty-sh*.5,sw,sh)
        self.failed_frames=0
        return q/np.linalg.norm(q)
