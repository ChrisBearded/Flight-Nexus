"""Beta19 local Sherpa worker. JSON text/levels only; no game input or audio storage."""
import sys,os,ctypes,json,threading,time,queue
from pathlib import Path
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/'sherpa_deps'))
dll=root/'sherpa_deps'/'Scripts'
dll_dir=os.add_dll_directory(str(dll))
ort=ctypes.WinDLL(str(dll/'onnxruntime.dll'))
api=ctypes.WinDLL(str(dll/'sherpa-onnx-c-api.dll'))
import sherpa_onnx as so,numpy as np
from voice_engine import open_input,apply_mic_gain,audio_levels
def emit(tag,value):print(json.dumps([tag,value],ensure_ascii=True),flush=True)
def _hotwords_file():
    # Always use the same persistent UserData directory as launch_candidate.py.
    # Fresh tester installs or an explicit FLIGHT_NEXUS_DATA_DIR may omit root/UserData.
    base=Path(os.environ.get('FLIGHT_NEXUS_DATA_DIR') or root/'UserData')
    if base.is_symlink():
        raise RuntimeError('UserData directory is a symlink; refusing hotword write')
    folder=base/'voice'
    folder.mkdir(parents=True,exist_ok=True)
    if folder.is_symlink():
        raise RuntimeError('Voice data directory is a symlink; refusing hotword write')
    path=folder/'sherpa_hotwords.txt'
    if path.is_symlink():
        raise RuntimeError('Hotword file is a symlink; refusing hotword write')
    return path

def recognizer(cfg):
    m=root/'sherpa_model'
    f=lambda pattern:str(next(m.glob(pattern)))
    kw=dict(tokens=f('tokens.txt'),encoder=f('encoder*.onnx'),decoder=f('decoder*.onnx'),joiner=f('joiner*.onnx'),num_threads=2,provider='cpu',decoding_method='modified_beam_search',enable_endpoint_detection=True,rule2_min_trailing_silence=max(.5,min(5,float(cfg['pause']))),rule1_min_trailing_silence=max(2.4,float(cfg['pause'])),rule3_min_utterance_length=25)
    if cfg.get('hotwords'):
        hot=_hotwords_file()
        hot.write_text('\n'.join(cfg['hotwords'])+'\n',encoding='utf-8')
        kw.update(modeling_unit='bpe',bpe_vocab=f('bpe.vocab'),hotwords_file=str(hot),hotwords_score=1.5)
    return so.OnlineRecognizer.from_transducer(**kw)
def main():
    cfg=json.loads(sys.stdin.readline())
    stop=threading.Event();gain=[float(cfg['gain'])]
    def control():
        try:
            for line in sys.stdin:
                msg=json.loads(line)
                if msg.get('stop'):break
                if 'gain' in msg:gain[0]=float(msg['gain'])
        finally:stop.set()
    threading.Thread(target=control,daemon=True).start()
    emit('status','LOADING MODEL')
    rec=recognizer(cfg)
    if stop.is_set():return
    emit('status','OPENING MIC')
    import sounddevice as sd
    samples=queue.Queue(maxsize=60)
    def callback(indata,frames,timestamp,status):
        if not stop.is_set():
            try:samples.put_nowait(bytes(indata))
            except queue.Full:pass
    mic,rate,name=open_input(sd,cfg.get('device'),callback)
    stream=rec.create_stream()
    emit('log',f'SHERPA: {name} at {rate} Hz; preview only, no keys.')
    with mic:
        emit('status','LISTENING')
        last='';meter=0.;peak=-90.
        while not stop.is_set():
            try:payload=samples.get(timeout=.15)
            except queue.Empty:continue
            payload=apply_mic_gain(payload,gain[0]);rms,p=audio_levels(payload);peak=max(peak,p)
            now=time.monotonic()
            if now>=meter:
                emit('mic_level',[rms,peak]);meter=now+.1;peak=-90.
            stream.accept_waveform(rate,np.frombuffer(payload,dtype='<i2').astype(np.float32)/32768)
            while rec.is_ready(stream):rec.decode_stream(stream)
            text=rec.get_result(stream).strip().lower()
            if text and text!=last:emit('partial',text);last=text
            if rec.is_endpoint(stream):
                if text:emit('heard',[text,[]])
                rec.reset(stream);last=''
    emit('status','MUTED')
if __name__=='__main__':
    try:main()
    except Exception as e:emit('listener_error',str(e))

