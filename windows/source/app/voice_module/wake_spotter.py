"""Isolated Sherpa keyword spotter. No game output, no audio persistence."""
import os,sys,ctypes,json,base64
from pathlib import Path
import numpy as np
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/'sherpa_deps'))
dll=root/'sherpa_deps'/'Scripts'
dll_dir=os.add_dll_directory(str(dll))
ort=ctypes.WinDLL(str(dll/'onnxruntime.dll'))
api=ctypes.WinDLL(str(dll/'sherpa-onnx-c-api.dll'))
import sherpa_onnx as so
import sentencepiece as sp
def emit(x):
    print(json.dumps(x),flush=True)
def main():
    cfg=json.loads(sys.stdin.readline())
    m=next(root.glob('sherpa-onnx-kws-zipformer-gigaspeech-*'))
    f=lambda pat:str(next(m.glob(pat)))
    raw=cfg['wake']
    names=raw if isinstance(raw,list) else [raw]
    if not names or len(names)>8:raise ValueError('Unsupported wake phrases')
    names=list(dict.fromkeys(str(x).strip().upper() for x in names))
    if any(not name or not all(c.isalpha() or c==' ' for c in name) for name in names):raise ValueError('Unsupported wake phrase')
    p=sp.SentencePieceProcessor(model_file=f('bpe.model'))
    lines=[]
    for name in names:
        tokens=p.encode(name,out_type=str)
        if not tokens or any(p.piece_to_id(t)==p.unk_id() for t in tokens):continue
        line=' '.join(tokens)+' @WAKE'
        if line not in lines:lines.append(line)
    if not lines:raise ValueError('Unsupported keyword tokens')
    from tempfile import TemporaryDirectory
    scratch=TemporaryDirectory(prefix='nexus-wake-')
    kf=Path(scratch.name)/'keywords.txt'
    kf.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    wake=names[0]
    k=so.KeywordSpotter(tokens=f('tokens.txt'),encoder=f('encoder*.int8.onnx'),decoder=f('decoder*.int8.onnx'),joiner=f('joiner*.int8.onnx'),keywords_file=str(kf),num_threads=1,keywords_threshold=.25,keywords_score=1.,num_trailing_blanks=1)
    emit({'ready':True,'wake':wake})
    segment=None;stream=None;hit=False
    for line in sys.stdin:
        msg=json.loads(line)
        if msg.get('stop'):break
        sid=msg['id']
        if sid!=segment:
            stream=k.create_stream();segment=sid;hit=False
        if hit:continue
        x=np.frombuffer(base64.b64decode(msg['pcm']),dtype='<i2').astype(np.float32)/32768
        if len(x)!=512:
            x=np.interp(np.arange(512)*len(x)/512,np.arange(len(x)),x).astype(np.float32)
        stream.accept_waveform(16000,x)
        while k.is_ready(stream):
            k.decode_stream(stream)
            if k.get_result(stream):
                emit({'hit':sid});hit=True;break
if __name__=='__main__':
    try:main()
    except Exception as e:emit({'error':str(e)})
