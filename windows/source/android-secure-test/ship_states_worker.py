"""Read-only 5.0 subscriber; no attempts without a local passphrase or listener."""
import json,os,re,subprocess,threading,time
from pathlib import Path
from telemetry_credential import credential

def listening():
    try:
        p=subprocess.run([str(Path(os.environ.get('WINDIR',r'C:\Windows'))/'System32'/'netstat.exe'),'-an','-p','tcp'],capture_output=True,timeout=3,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        return bool(re.search(rb'(?im)^\s*TCP\s+127\.0\.0\.1:2942\s+\S+\s+LISTENING\s*$',p.stdout))
    except (OSError,subprocess.TimeoutExpired):return False

def start_reader(profile):
    stop=threading.Event()
    node=Path(r'C:\Program Files\nodejs\node.exe')
    reader=Path(__file__).with_name('all-states-reader.cjs')
    enabled=profile/'flightdeck_all_states_preview.enabled'
    status=profile/'telemetry_connection_status.json'
    old_status=None
    def set_status(label):
        nonlocal old_status
        if label==old_status:return
        old_status=label
        try:
            stage=status.with_suffix('.tmp')
            stage.write_text(json.dumps({'state':label,'at':int(time.time())}),encoding='utf-8')
            stage.replace(status)
        except OSError:pass
    def generation():
        try:
            st=enabled.stat()
            return st.st_mtime_ns,st.st_ino
        except OSError:return None
    def run():
        attempted=None
        while not stop.is_set():
            current=generation()
            if current is None:
                attempted=None;set_status('disabled');stop.wait(2);continue
            if not node.is_file() or not reader.is_file():
                set_status('reader_missing');stop.wait(3);continue
            phrase=credential()
            if not phrase:
                set_status('waiting_for_game_passphrase');stop.wait(3);continue
            identity=(current,phrase)
            if identity==attempted:
                stop.wait(3);continue
            if not listening():
                set_status('waiting_for_game_listener');stop.wait(3);continue
            attempted=identity
            env=os.environ.copy()
            env['SC_TELEMETRY_PASSPHRASE']=phrase
            try:
                set_status('connecting_once')
                with subprocess.Popen([str(node),str(reader),str(profile)],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as child:
                    env.pop('SC_TELEMETRY_PASSPHRASE',None)
                    since=time.monotonic()
                    try:
                        while child.poll() is None and generation()==current and not stop.wait(.5):
                            if time.monotonic()-since>=1.5:set_status('reader_running')
                    finally:
                        if child.poll() is None:
                            child.terminate()
                            try:child.wait(1)
                            except subprocess.TimeoutExpired:child.kill()
                    if not stop.is_set() and generation()==current:
                        errors={16:'game_rejected_passphrase',8:'game_rate_limited',14:'game_service_unavailable',12:'game_api_not_supported',15:'unexpected_telemetry_frame'}
                        set_status(errors.get(child.returncode,'stream_ended_waiting_for_explicit_rearm'))
            except OSError:set_status('reader_start_failed')
            stop.wait(2)
    thread=threading.Thread(target=run,daemon=True);thread.start()
    def close():
        stop.set();thread.join(4)
    return close

