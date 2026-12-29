"""Launch Sherpa in a separate process so its ONNX DLLs never mix with the host."""
import json,threading,subprocess,sys,queue,time
from pathlib import Path
def run(listener,device,pause,hotwords):
    p=None
    try:
        script=Path(__file__).with_name('sherpa_worker.py')
        exe=Path(sys.executable).with_name('python.exe')
        p=subprocess.Popen([str(exe),'-B','-u','-X','utf8',str(script)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',creationflags=subprocess.CREATE_NO_WINDOW)
        def write(obj):p.stdin.write(json.dumps(obj)+'\n');p.stdin.flush()
        gain=listener.gain_db;write(dict(device=device,pause=pause,gain=gain,hotwords=hotwords))
        q=queue.Queue()
        def read():
            try:
                for line in p.stdout:
                    try:q.put(json.loads(line))
                    except ValueError:pass
            finally:q.put(None)
        threading.Thread(target=read,daemon=True).start()
        while not listener.stop_event.is_set():
            if gain!=listener.gain_db:
                gain=listener.gain_db;write(dict(gain=gain))
            try:item=q.get(timeout=.08)
            except queue.Empty:continue
            if item is None:
                if not listener.stop_event.is_set():listener.events.put(('listener_error','Sherpa worker exited. Switch to Vosk or restart listening.'))
                break
            tag,value=item
            listener.events.put((tag,value))
            if tag in ('listener_error',) or (tag=='status' and value=='MUTED'):break
    except Exception as e:
        if not listener.stop_event.is_set():listener.events.put(('listener_error','Sherpa: '+str(e)))
    finally:
        if p:
            try:p.stdin.write('{"stop":true}\n');p.stdin.flush();p.stdin.close()
            except Exception:pass
            try:p.wait(timeout=2)
            except subprocess.TimeoutExpired:p.terminate();p.wait(timeout=3)
            p.stdout.close()

