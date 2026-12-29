"""Local CPU speech-preview only. Audio stays in memory; no key output."""
import atexit,collections,io,json,os,queue,socket,subprocess,threading,time,urllib.request,urllib.error,uuid,wave
from pathlib import Path
import numpy as np
from voice_engine import open_input,apply_mic_gain,audio_levels
ROOT=Path(__file__).resolve().parents[2]
FAST_MODEL=Path(__file__).with_name('hybrid-ggml-base.en-q5_1.bin')
MAX_SEGMENT_AGE=2.5
class Decoder:
    def __init__(self,language,audio_context=768,threads=4,priority=None,model_override=None):
        self.language=language
        if priority is None:priority=subprocess.BELOW_NORMAL_PRIORITY_CLASS
        with socket.socket() as s:
            s.bind(('127.0.0.1',0));self.port=s.getsockname()[1]
        exe=ROOT/'whisper'/'cpu'/'Release'/'whisper-server.exe'
        model=model_override or ROOT/'whisper'/'ggml-small-q5_1.bin'
        self.path='/'+uuid.uuid4().hex
        self.url=f'http://127.0.0.1:{self.port}'
        options=['-nf','-bo','1','-bs','1','-mc','0'] if model_override else []
        self.p=subprocess.Popen([str(exe),'-m',str(model),'-t',str(threads),'-ac',str(audio_context),'-ng','-l',language,'-nt','-sns','--host','127.0.0.1','--port',str(self.port),'--inference-path',self.path,*options],cwd=str(exe.parent),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW|priority)
        atexit.register(self.close)
    def ready(self,stop):
        deadline=time.monotonic()+30
        while time.monotonic()<deadline and not stop.is_set():
            if self.p.poll() is not None:raise RuntimeError('Whisper server exited')
            try:
                urllib.request.urlopen(self.url+'/',timeout=.3).close();return
            except urllib.error.HTTPError:return
            except OSError:time.sleep(.15)
        raise RuntimeError('Whisper startup cancelled or timed out')
    def decode(self,wav,timeout=40):
        b=uuid.uuid4().hex; parts=[]
        for k,val in [('response_format','json'),('language',self.language),('temperature','0.0')]:
            parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{val}\r\n'.encode())
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="speech.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode()+wav+b'\r\n')
        body=b''.join(parts)+f'--{b}--\r\n'.encode()
        req=urllib.request.Request(self.url+self.path,data=body,headers={'Content-Type':'multipart/form-data; boundary='+b})
        with urllib.request.urlopen(req,timeout=timeout) as r: result=json.load(r)
        return result.get('text','').strip()
    def close(self):
        atexit.unregister(self.close)
        if self.p.poll() is None:
            self.p.terminate()
            try:self.p.wait(timeout=3)
            except subprocess.TimeoutExpired:self.p.kill();self.p.wait()

def wav_bytes(pcm,rate):
    x=np.frombuffer(pcm,dtype='<i2')
    if rate!=16000:
        n=int(len(x)*16000/rate)
        x=np.interp(np.arange(n)*rate/16000,np.arange(len(x)),x).astype('<i2')
    out=io.BytesIO()
    with wave.open(out,'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(x.tobytes())
    return out.getvalue()
