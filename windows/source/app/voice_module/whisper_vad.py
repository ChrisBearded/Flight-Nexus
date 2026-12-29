"""Silero VAD v5.1.2 streaming segmentation; PCM only in RAM."""
import collections
import numpy as np
from pathlib import Path
class Silero:
    def __init__(self):
        import onnxruntime as ort
        o=ort.SessionOptions()
        o.intra_op_num_threads=1;o.inter_op_num_threads=1
        self.session=ort.InferenceSession(str(Path(__file__).resolve().parents[2]/'whisper'/'silero_vad.onnx'),sess_options=o,providers=['CPUExecutionProvider'])
        self.reset()
    def reset(self):
        self.state=np.zeros((2,1,128),dtype=np.float32)
        self.context=np.zeros((1,64),dtype=np.float32)
    def probability(self,pcm):
        x=np.frombuffer(pcm,dtype='<i2').astype(np.float32)/32768
        if len(x)!=512:
            x=np.interp(np.arange(512)*len(x)/512,np.arange(len(x)),x).astype(np.float32)
        x=np.concatenate((self.context,x.reshape(1,512)),axis=1)
        prob,self.state=self.session.run(None,{'input':x,'state':self.state,'sr':np.array(16000,dtype=np.int64)})
        self.context=x[:,-64:]
        return float(prob[0,0])
class Segments:
    def __init__(self,rate,pause=.7):
        self.rate=rate;self.endpoint=max(.5,min(3.,float(pause)))
        self.pre=collections.deque();self.pre_s=0.;self.buf=[];self.total=0.;self.quiet=0.;self.voiced=0.;self.start_count=0;self.in_speech=False;self.last_drop=None
    def push(self,frame,prob):
        dt=len(frame)/2/self.rate
        # Two positive frames to start; lower threshold to continue, for natural pauses.
        if not self.buf:
            self.pre.append(frame);self.pre_s+=dt
            while self.pre_s>.32:self.pre_s-=len(self.pre.popleft())/2/self.rate
            self.start_count=self.start_count+1 if prob>=.42 else 0
            if self.start_count<2:return None
            self.buf=list(self.pre);self.total=self.pre_s;self.voiced=2*dt;self.quiet=0.;self.in_speech=True
        else:
            self.buf.append(frame);self.total+=dt
            if prob>=(.25 if self.in_speech else .42):
                self.in_speech=True;self.voiced+=dt;self.quiet=0.
            else:
                self.in_speech=False;self.quiet+=dt
        if self.quiet<self.endpoint and self.total<15.:return None
        reason='silence' if self.quiet>=self.endpoint else 'limit'
        payload=b''.join(self.buf)
        # Keep 160 ms after speech, instead of making Whisper decode all trailing silence.
        trim=max(0,int((self.quiet-.16)*self.rate))*2
        if trim:payload=payload[:-trim]
        result=(payload,len(payload)/2/self.rate,reason,self.quiet) if self.voiced>=.096 and payload else None
        self.last_drop=None if result else (self.voiced,self.total,reason)
        self.buf=[];self.total=self.quiet=self.voiced=0.;self.start_count=0;self.in_speech=False;self.pre.clear();self.pre_s=0.
        return result
