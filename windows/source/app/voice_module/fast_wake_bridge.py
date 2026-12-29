"""Nonblocking wake-only subprocess; Whisper remains the source of truth."""
import base64,json,os,queue,subprocess,threading,time,sys,collections
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
class FastWake:
    def __init__(self,wake,emit,stop):
        self.emit=emit;self.stop=stop;self.q=queue.Queue(maxsize=64)
        self.closed=threading.Event()
        self.ready=threading.Event();self.error=None
        self._hits=collections.deque(maxlen=32);self._hits_lock=threading.Lock()
        self.p=subprocess.Popen([str(ROOT/'runtime'/'python.exe'),'-B','-X','utf8',str(Path(__file__).with_name('wake_spotter.py'))],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',bufsize=1,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        self.p.stdin.write(json.dumps({'wake':wake})+'\n');self.p.stdin.flush()
        self.writer=threading.Thread(target=self._write,daemon=True);self.reader=threading.Thread(target=self._read,daemon=True)
        self.writer.start();self.reader.start()
    def _write(self):
        try:
            while not self.closed.is_set() and not self.stop.is_set():
                try:sid,pcm=self.q.get(timeout=.15)
                except queue.Empty:continue
                self.p.stdin.write(json.dumps({'id':sid,'pcm':base64.b64encode(pcm).decode('ascii')})+'\n')
                self.p.stdin.flush()
        except (OSError,ValueError):pass
    def _read(self):
        try:
            for line in self.p.stdout:
                if self.closed.is_set() or self.stop.is_set():break
                obj=json.loads(line)
                if obj.get('ready'):
                    self.ready.set();self.emit('log','FAST WAKE: Sherpa keyword spotter ready; Whisper validates.')
                elif 'hit' in obj:
                    with self._hits_lock:self._hits.append(obj['hit'])
                    self.emit('log',f'FAST WAKE: candidate segment {obj["hit"]}')
                    self.emit('fast_wake',obj['hit'])
                elif 'error' in obj:
                    self.error=str(obj['error']);self.closed.set();self.ready.set()
                    self.emit('log','FAST WAKE unavailable: '+self.error)
        except (OSError,ValueError):pass
    def has_hit(self,sid):
        with self._hits_lock:return sid in self._hits
    def feed(self,sid,frame):
        if self.closed.is_set() or self.stop.is_set() or self.p.poll() is not None:return
        try:self.q.put_nowait((sid,frame))
        except queue.Full:
            self.closed.set()
            self.emit('log','FAST WAKE backlog; wake-only recognition paused.')
    def close(self):
        self.closed.set()
        if self.p.poll() is None:
            self.p.terminate()
            try:self.p.wait(timeout=2)
            except subprocess.TimeoutExpired:self.p.kill();self.p.wait()
        for t in (self.writer,self.reader):t.join(timeout=.5)
        for pipe in (self.p.stdin,self.p.stdout):
            try:pipe.close()
            except OSError:pass
