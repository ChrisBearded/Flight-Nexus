from pathlib import Path
import json,os,socket,struct,base64,subprocess,time,urllib.request
qa=Path(__file__).resolve().parent
d=qa
import sys,wave,io
def join_paused_wav(clips,ms):
    dest=io.BytesIO()
    with wave.open(dest,'wb') as out:
        fmt=None
        for clip in clips:
            with wave.open(io.BytesIO(clip),'rb') as f:
                nextfmt=(f.getnchannels(),f.getsampwidth(),f.getframerate())
                if fmt is None:
                    fmt=nextfmt
                    out.setnchannels(fmt[0]);out.setsampwidth(fmt[1]);out.setframerate(fmt[2])
                elif nextfmt!=fmt:raise RuntimeError('Incompatible voice clip formats.')
                else:out.writeframes(b'\x00'*(int(fmt[2]*ms/1000)*fmt[0]*fmt[1]))
                out.writeframes(f.readframes(f.getnframes()))
    return dest.getvalue()

request=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig'))
in_game='--in-game' in sys.argv[2:]
catalog='--route-catalog' in sys.argv[2:]
def catalog_game_running():
    r=subprocess.run(['tasklist','/FI','IMAGENAME eq StarCitizen.exe','/FO','CSV','/NH'],capture_output=True,text=True,creationflags=0x08000000,timeout=5)
    return r.returncode!=0 or '"starcitizen.exe"' in r.stdout.lower()
if catalog and (in_game or catalog_game_running()):
    print('Paused: close Star Citizen before preparing the route catalog.',flush=True)
    raise SystemExit(2)
if in_game and len(request)!=1:raise RuntimeError('In-game worker only permits one clip.')
if in_game:
    import threading
    def deadline():
        # Terminate only the dedicated worker tree if synthesis stalls.
        subprocess.run(['taskkill','/PID',str(os.getpid()),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=0x08000000)
    watchdog=threading.Timer(90,deadline);watchdog.daemon=True;watchdog.start()
def find_browser():
    roots=[Path(os.environ[k]) for k in ('ProgramFiles','ProgramFiles(x86)','LOCALAPPDATA') if os.environ.get(k)]
    for relative in ('Google/Chrome/Application/chrome.exe','Microsoft/Edge/Application/msedge.exe'):
        for root in roots:
            candidate=root/relative
            if candidate.is_file():
                return candidate
    raise RuntimeError('No supported Chromium browser found. Install Google Chrome or Microsoft Edge, then retry.')
chrome=find_browser()
print('Using browser:',chrome.name,flush=True)
voice_dir=Path(os.environ['FLIGHT_NEXUS_VOICE_SETTINGS']).parent
profile=voice_dir/'ship-ai-generator-browser'
profile.mkdir(exist_ok=True)
portfile=profile/'DevToolsActivePort'
if portfile.exists():portfile.unlink()
p=subprocess.Popen([str(chrome),'--headless=new','--disable-gpu','--disable-background-timer-throttling','--disable-renderer-backgrounding','--no-first-run','--remote-debugging-port=0','--autoplay-policy=no-user-gesture-required','--user-data-dir='+str(profile),'about:blank'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=0x00004000)
try:
    for i in range(100):
        if portfile.exists():break
        time.sleep(.1)
    port=int(portfile.read_text().splitlines()[0])
    pages=json.load(urllib.request.urlopen(f'http://127.0.0.1:{port}/json/list'))
    url=next(x['webSocketDebuggerUrl'] for x in pages if x['type']=='page')
    path=url.split(str(port),1)[1]
    sock=socket.create_connection(('127.0.0.1',port),timeout=240)
    key=base64.b64encode(os.urandom(16)).decode()
    sock.sendall(f'GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n'.encode())
    f=sock.makefile('rb')
    assert b'101' in f.readline()
    while f.readline()!=b'\r\n':pass
    def send(data):
        data=json.dumps(data).encode();n=len(data);mask=os.urandom(4)
        hdr=bytes([129,128|n]) if n<126 else bytes([129,254])+struct.pack('!H',n) if n<65536 else bytes([129,255])+struct.pack('!Q',n)
        sock.sendall(hdr+mask+bytes(x^mask[i%4] for i,x in enumerate(data)))
    def read():
        h=f.read(2);assert len(h)==2
        n=h[1]&127
        if n==126:n=struct.unpack('!H',f.read(2))[0]
        elif n==127:n=struct.unpack('!Q',f.read(8))[0]
        mask=f.read(4) if h[1]&128 else None
        b=f.read(n)
        if mask:b=bytes(x^mask[i%4] for i,x in enumerate(b))
        return json.loads(b)
    i=0
    def call(method,params={}):
        global i
        i+=1;send({'id':i,'method':method,'params':params})
        while True:
            v=read()
            if v.get('id')==i:return v

    call('Page.navigate',{'url':(d/'generator.html').as_uri()})
    for _ in range(100):
        time.sleep(.1)
        r=call('Runtime.evaluate',{'expression':'typeof window.generateForNexus','returnByValue':True})
        if r.get('result',{}).get('result',{}).get('value')=='function':break
    else:raise RuntimeError('Generator page failed to initialize.')
    for job in request:
        def generate(speech):
            args=json.dumps([speech,job['config']],ensure_ascii=True)
            expr='window.generateForNexus(...'+args+')'
            r=call('Runtime.evaluate',{'expression':expr,'awaitPromise':True,'returnByValue':True})
            if r.get('error') or r.get('result',{}).get('exceptionDetails'):raise RuntimeError(str(r)[:1500])
            return base64.b64decode(r['result']['result']['value'],validate=True)
        speech=job['text']
        pause=max(0,min(500,int(job.get('pause_commas_ms',0))))
        if Path(sys.argv[1]).name=='nav-serial-reply-request.json':pause=0
        if pause and ',' in speech:
            fragments=[v.strip() for v in speech.split(',') if v.strip()]
            if len(fragments)>6:raise RuntimeError('Too many pause breaks in one clip.')
            audio=join_paused_wav([generate(v) for v in fragments],pause)
        else:audio=generate(speech)
        with wave.open(io.BytesIO(audio),'rb') as w:
            assert 0<w.getnframes()/w.getframerate()<45 and w.getsampwidth()==2
        path=Path(job['path']);path.parent.mkdir(parents=True,exist_ok=True)
        roots=[voice_dir/'ship-voice-cache']
        used=sum(f.stat().st_size for root in roots for f in root.glob('*.wav'))
        if used+len(audio)>512*1024*1024:raise RuntimeError('512 MiB voice cache limit; existing audio preserved.')
        tmp=path.with_suffix('.incoming');tmp.write_bytes(audio);os.replace(tmp,path)
        print('CACHED',path.name,len(audio),flush=True)
    call('Browser.close')

finally:
    if p.poll() is None:
        try:p.wait(timeout=5)
        except subprocess.TimeoutExpired:p.terminate()
