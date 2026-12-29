"""Single-save Ship AI voice preparation."""
from pathlib import Path
import json, subprocess, sys
HERE=Path(__file__).resolve().parent
LIMIT=512*1024*1024
WELCOME='Welcome aboard, Captain. All stations standing by.'

def plan(u,cid=None):
    from ship_voice_ui import valid_clip,response_texts
    if not u.state['enabled']:return []
    cfg={k:u.state[k] for k in ('voice','fx','speed')}
    if cid is not None:
        r=u.state['responses'].get(cid,{})
        return [{'text':t,'path':str(u.path(t,cfg)),'config':cfg} for t in response_texts(r) if len(t)<=240 and not valid_clip(u.path(t,cfg))]
    items=[(t,u.path(t,cfg)) for t in (WELCOME,'Sequence verified. No inputs sent.','Sequence sent.')]
    items += [(t,u.path(t,cfg)) for r in u.state['responses'].values() for t in response_texts(r)]
    return list({str(p):{'text':t,'path':str(p),'config':cfg} for t,p in items if t and len(t)<=240 and not valid_clip(p)}.values())

def save_and_prepare(u):
    if u.job is not None or getattr(u,'_auto_preparing',False):
        u.info.set('Voice preparation is already running. Select and save after it finishes.');return False
    if not u.save_settings():return False
    prepare(u)
    return True

def prepare(u,cid=None):
    from ship_voice_ui import game_running,valid_clip,VOICE_DIR
    app=u.app
    if not u.state['enabled']:
        u.info.set('Response saved. Enable Ship AI to prepare speech.' if cid is not None else 'AI settings saved. Spoken AI disabled; nothing generated.')
        return
    if u.job is not None or getattr(u,'_auto_preparing',False):return
    jobs=plan(u,cid)
    if not jobs:
        if cid is not None:
            u.info.set('Response saved. Audio ready or response disabled.')
            u.editor_feedback('save','Response saved')
            return
        u.info.set('AI voice ready. All required audio already cached.')
        if hasattr(app,'nav_audio_status'):app.nav_audio_status.set('Selected voice audio ready.')
        return
    def status(msg):
        u.info.set(msg)
        if cid is None and hasattr(app,'nav_audio_status'):app.nav_audio_status.set(msg)
    def allowed_in_game():
        return cid is not None and (app.status.get()=='MUTED' or bool(getattr(app,'test_var',None) and app.test_var.get()))
    if game_running() and not allowed_in_game():
        status('Response saved. Mute recognition or enable Test Mode, then press Save Response again.' if cid is not None else 'Voice saved. Bulk preparation deferred while Star Citizen runs. Save again after closing the game.')
        if cid is not None:u.editor_feedback('save','Saved / audio pending','error')
        return
    if app.status.get()!='MUTED':
        app._stop()
    u._auto_preparing=True
    if cid is not None:u.editor_feedback('save','Generating audio...','busy')
    def launch():
        if u.closed:return
        if app.listener.thread and app.listener.thread.is_alive():
            app.after(150,launch);return
        in_game=game_running()
        if in_game and not allowed_in_game():
            u._auto_preparing=False;status('Saved; audio preparation deferred. Mute recognition for single responses or close the game for bulk preparation.')
            if cid is not None:u.editor_feedback('save','Saved / audio pending','error')
            return
        batches=[[j] for j in jobs] if in_game else [jobs]
        request=VOICE_DIR/'auto-voice-request.json'
        log=VOICE_DIR/'auto-voice-generation.log'
        def spawn():
            request.write_text(json.dumps(batches.pop(0)),encoding='utf-8')
            with log.open('a',encoding='utf-8') as stream:
                u.job=subprocess.Popen([sys.executable,str(HERE/'auto_voice_worker.py'),str(request),*(['--in-game'] if in_game else [])],stdout=stream,stderr=subprocess.STDOUT,creationflags=0x08004000)
        try:spawn()
        except OSError as exc:
            u._auto_preparing=False;status('Saved; generation could not start: '+str(exc))
            if cid is not None:u.editor_feedback('save','Saved / audio failed','error')
            return
        def poll():
            if u.closed or u.job is None:return
            ready=sum(valid_clip(Path(j['path'])) for j in jobs)
            rc=u.job.poll()
            if rc is None:
                status('Generating this spoken response. Recognition muted.' if cid is not None else f'Preparing selected voice: {ready}/{len(jobs)} new clips. Recognition muted.')
                app.after(1000,poll);return
            u.job=None
            if rc==0 and batches:
                try:spawn();app.after(250,poll);return
                except OSError:rc=1
            u._auto_preparing=False
            ok=rc==0 and ready==len(jobs)
            if cid is not None:
                status('Response saved and audio ready. Start Listening to test.' if ok else 'Response saved; audio failed. Press Save Response to retry.')
                u.editor_feedback('save','Response saved / ready' if ok else 'Saved / audio failed','ok' if ok else 'error')
            else:
                status('Selected voice ready. Start Listening to test.' if ok else f'Voice saved; {ready}/{len(jobs)} clips ready. See auto-voice-generation.log; Save AI Settings to retry.')
        poll()
    status('Preparing this spoken response; recognition paused.' if cid is not None else 'Preparing selected voice; recognition paused.')
    app.after(0,launch)
