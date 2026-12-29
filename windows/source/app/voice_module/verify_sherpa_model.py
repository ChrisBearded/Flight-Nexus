import sys,wave,time
from pathlib import Path
import numpy as np
from sherpa_worker import recognizer,root
m=root/'sherpa_model'
cfg=dict(pause=1,hotwords=['CORTANA','MOBIGLAS','QUANTUM DRIVE','LANDING GEAR','COUNTERMEASURES'])
t=time.perf_counter();r=recognizer(cfg);print('Hotword model load:',round(time.perf_counter()-t,2),'seconds',flush=True)
def decode(file):
 with wave.open(str(file),'rb') as w:
  rate=w.getframerate();assert w.getnchannels()==1 and w.getsampwidth()==2
  audio=np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').astype(np.float32)/32768
 s=r.create_stream();t=time.perf_counter()
 for i in range(0,len(audio),1600):
  s.accept_waveform(rate,audio[i:i+1600])
  while r.is_ready(s):r.decode_stream(s)
 s.accept_waveform(rate,np.zeros(rate,dtype=np.float32));s.input_finished()
 while r.is_ready(s):r.decode_stream(s)
 text=r.get_result(s).strip()
 print(file.name, 'audio',round(len(audio)/rate,2),'decode',round(time.perf_counter()-t,2),'text',text,flush=True)
 return text
assert 'YELLOW LAMPS' in decode(next((m/'test_wavs').glob('*.wav')))
for f in sorted((root/'qa_audio').glob('*.wav')):decode(f)
print('PASS: real model decoding with contextual hotwords enabled.')
