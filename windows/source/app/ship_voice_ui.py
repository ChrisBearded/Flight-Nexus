"""Ship AI: cached local neural command acknowledgments."""
import tkinter as tk
from tkinter import ttk
import os,sys,json,hashlib,subprocess,time,wave
from pathlib import Path

HERE=Path(__file__).resolve().parent
VOICE_DIR=Path(os.environ['FLIGHT_NEXUS_VOICE_SETTINGS']).parent
STATE=VOICE_DIR/'ship-voice.json'
CACHE=VOICE_DIR/'ship-voice-cache'
BG='#15233a'; DEEP='#0b1424'; TEXT='#e2edf6'; CYAN='#54e3df'; MUTED='#9db1c6'
BASE=[('af_heart','Heart'),('af_bella','Bella'),('af_kore','Kore'),('af_nicole','Nicole'),('bf_emma','Emma'),('am_michael','Michael'),('am_onyx','Onyx'),('bm_george','George')]
VOICES=dict(BASE+[('robot_male','Robot Male - Tactical AI'),('robot_female','Robot Female - Synthetic AI')]+[('robot_'+k,v+' - Robotic') for k,v in BASE])
FX={'jaeger':'Tactical','radio':'Radio','clean':'Clean'}
def valid_clip(p):
    try:
        with wave.open(str(p),'rb') as w:return 0<w.getnframes()/w.getframerate()<45 and w.getsampwidth()==2
    except (OSError,EOFError,wave.Error):return False
def game_running():
    r=subprocess.run(['tasklist','/FI','IMAGENAME eq StarCitizen.exe','/FO','CSV','/NH'],capture_output=True,text=True,creationflags=0x08000000,timeout=5)
    return r.returncode!=0 or '"StarCitizen.exe"' in r.stdout
def label(p,text,**kw):return tk.Label(p,text=text,bg=BG,fg=TEXT,anchor='w',justify='left',**kw)
def btn(p,text,fn):
    from serenity_modern_ui import sound_action
    return tk.Button(p,text=text,command=sound_action(fn),bg='#163b50',fg='#e2edf6',
                     activebackground='#24637c',activeforeground='#ffffff',
                     disabledforeground='#9db1c6',highlightbackground='#345a73',
                     relief='flat',bd=0,padx=8,pady=6,font=('Segoe UI',10,'bold'),
                     cursor='hand2')

def speech_busy(u):
    # Mixer channels are reusable. A command tone can occupy our old channel.
    ch=getattr(u,'channel',None)
    sound=getattr(u,'sound',None)
    if ch is None or sound is None:return False
    try:return ch.get_busy() and ch.get_sound() is sound
    except Exception:return False

def response_text(r,kind='action',phrase=''):
    overrides=r.get('triggers',{})
    key='action:'+phrase if kind=='action' else kind
    direct=overrides.get(key,'').strip()
    if direct:return direct
    if kind=='hold_start':return r.get('text','').strip()
    if kind!='action':return ''
    # Native recognizer adds door aliases. Inherit only the same door intent,
    # never the opposite action; explicit nonblank overrides take precedence.
    words=phrase.lower().strip().split()
    if words and words[-1]=='doors' and all(w in ('all','the') for w in words[1:-1]):
        intent={'open':'open','close':'close','closed':'close'}.get(words[0])
        if intent:
            same=[intent+' doors',intent+' all doors',intent+' the doors',intent+' all the doors']
            if intent=='close':same+=['closed doors','closed all doors','closed the doors']
            for alias in same:
                text=overrides.get('action:'+alias,'').strip()
                if text:return text
    return r.get('text','').strip()

def response_texts(r):
    if not r.get('enabled'):return []
    return list(dict.fromkeys(t.strip() for t in [r.get('text',''),*r.get('triggers',{}).values()] if t and t.strip()))

def trigger_fields(module,cfg,cid):
    if not cid:return []
    if module.can_hold(cfg,cid):return [('hold_stop','HOLD STOP / DISENGAGE RESPONSE')]
    aliases=module.aliases_for(cfg,cid)
    fields=[]
    if module.can_repeat(cfg,cid):
        start=module.repeat_control_phrases(cfg,cid,'start')
        stop=module.repeat_control_phrases(cfg,cid,'stop')
        aliases=[x for x in aliases if x not in start+stop]
        if start:fields.append(('repeat_start','Repeat start: '+', '.join(start)))
        if stop:fields.append(('repeat_stop','Repeat stop: '+', '.join(stop)))
    if len(aliases)>1 or fields:
        fields=[('action:'+x,x) for x in aliases]+fields
    return fields

class ShipVoice:
    def __init__(self,app,module):
        self.app=app;self.module=module
        self.state={'enabled':False,'voice':'robot_female','fx':'jaeger','speed':.95,'volume':80,'responses':{},'portrait':'auto'}
        try:
            saved=json.loads(STATE.read_text(encoding='utf-8-sig'))
            if isinstance(saved,dict):self.state.update({k:saved[k] for k in self.state if k in saved})
        except (OSError,ValueError):pass
        if self.state['voice'] not in VOICES:self.state['voice']='robot_female'
        if self.state['fx'] not in FX:self.state['fx']='jaeger'
        if not isinstance(self.state['responses'],dict):self.state['responses']={}
        self.enabled=tk.BooleanVar(app,bool(self.state['enabled']))
        self.voice=tk.StringVar(app,VOICES[self.state['voice']])
        self.fx=tk.StringVar(app,FX[self.state['fx']])
        self.speed=tk.DoubleVar(app,max(.75,min(1.25,float(self.state['speed']))))
        self.volume=tk.IntVar(app,max(0,min(100,int(self.state['volume']))))
        self.response_enabled=tk.BooleanVar(app,False)
        self.response=tk.StringVar(app,'')
        self.info=tk.StringVar(app,'Select a command. Generate its audio before simulating.')
        self.job=None;self.channel=None;self.sound=None;self.cid=None;self.closed=False
        self.load_selection()
    def cfg(self):
        return {'voice':next(k for k,v in VOICES.items() if v==self.voice.get()),'fx':next(k for k,v in FX.items() if v==self.fx.get()),'speed':round(float(self.speed.get()),2)}
    def path(self,text,cfg=None):
        key=json.dumps([text.strip(),cfg or self.cfg()],sort_keys=True,ensure_ascii=True)
        return CACHE/(hashlib.sha256(key.encode()).hexdigest()+'.wav')
    def save(self):
        STATE.parent.mkdir(parents=True,exist_ok=True)
        t=STATE.with_suffix('.tmp');t.write_text(json.dumps(self.state,indent=2,ensure_ascii=False),encoding='utf-8');os.replace(t,STATE)
    def save_settings(self):
        if getattr(self,'_auto_preparing',False):
            self.info.set('Wait for current voice preparation to finish before saving another voice.');return False
        previous=self.state.copy()
        try:
            self.state.update(self.cfg());self.state['enabled']=bool(self.enabled.get());self.state['volume']=int(self.volume.get())
            self.save()
        except (OSError,ValueError,StopIteration,tk.TclError) as exc:
            self.state=previous
            self.info.set('AI settings not saved: '+str(exc))
            self._save_feedback(False)
            return False
        self.info.set('AI settings saved. Regenerate clips if voice or speed changed.')
        self._save_feedback(True)
        return True
    def _save_feedback(self,ok):
        b=getattr(self,'save_ai_button',None)
        if b is None or not b.winfo_exists():return
        pending=getattr(self,'_save_feedback_timer',None)
        if pending is not None:
            try:b.after_cancel(pending)
            except tk.TclError:pass
        else:
            self._save_feedback_colors={k:b.cget(k) for k in ('bg','fg','activebackground','activeforeground')}
        b.configure(text='AI settings saved' if ok else 'Save failed - retry',
                    bg='#187846' if ok else '#982e37',fg='#ffffff',
                    activebackground='#209758' if ok else '#b83b46',activeforeground='#ffffff')
        def restore():
            self._save_feedback_timer=None
            if b.winfo_exists():b.configure(text='Save AI settings',**self._save_feedback_colors)
        self._save_feedback_timer=b.after(2500,restore)
    def name(self,cid):
        return next((name for c,name,_ in self.module.all_commands(self.app.config_data) if c==cid),cid or 'Command')
    def editor_fields(self):
        cid=self.cid
        cfg=self.app.config_data
        if cid and cid==getattr(self.app,'selected_binding_id',None) and hasattr(self.app,'hold_enabled_var'):
            if self.app.hold_enabled_var.get():return [('hold_stop','HOLD STOP / DISENGAGE RESPONSE')]
            if self.module.can_hold(cfg,cid):
                # The draft is switching back to a normal action.
                import copy
                cfg=copy.deepcopy(cfg);cfg.setdefault('hold_enabled',{})[cid]=False
        return trigger_fields(self.module,cfg,cid)
    def refresh_draft(self):
        if not hasattr(self,'trigger_frame') or not self.trigger_frame.winfo_exists():return
        if self.cid!=getattr(self.app,'selected_binding_id',None):return
        if tuple(self.editor_fields())!=getattr(self,'_trigger_signature',()):
            self.load_selection()
    def load_selection(self):
        cid=getattr(self.app,'selected_binding_id',None)
        if cid==self.cid:
            # Multi-action editor can change aliases without changing selection.
            fields=tuple(self.editor_fields())
            if fields!=getattr(self,'_trigger_signature',()):
                prior={k:v.get() for k,v in getattr(self,'trigger_vars',{}).items()}
                self.refresh_trigger_fields()
                for key,var in getattr(self,'trigger_vars',{}).items():
                    if key in prior:var.set(prior[key])
            return
        self.cid=cid
        r=self.state['responses'].get(cid,{})
        self.response_enabled.set(bool(r.get('enabled',False)))
        self.response.set(r.get('text',''))
        self.refresh_trigger_fields()
    def refresh_trigger_fields(self):
        frame=getattr(self,'trigger_frame',None)
        if frame is None:return
        for w in frame.winfo_children():w.destroy()
        self.trigger_vars={}
        r=self.state['responses'].get(self.cid,{})
        fields=self.editor_fields()
        self._trigger_signature=tuple(fields)
        hold=any(k=='hold_stop' for k,_ in fields)
        if hasattr(self,'response_title'):self.response_title.configure(text='HOLD START / ENGAGE RESPONSE' if hold else 'CUSTOM SPOKEN RESPONSE (editable)')
        if not fields:return
        if not hold:
            label(frame,'OPTIONAL RESPONSES BY TRIGGER',font=('Segoe UI',9,'bold')).pack(anchor='w')
            label(frame,'Blank tap responses use the default above. Blank repeat responses stay silent.',wraplength=300,font=('Segoe UI',9)).pack(fill='x')
        else:
            label(frame,'Played only after the requested hold is released. Leave blank for silence.',wraplength=300,font=('Segoe UI',9)).pack(fill='x')
        for key,title in fields:
            label(frame,title,wraplength=300,font=('Segoe UI',9)).pack(anchor='w',pady=(3,0))
            var=tk.StringVar(self.app,r.get('triggers',{}).get(key,''))
            self.trigger_vars[key]=var
            tk.Entry(frame,textvariable=var,bg=DEEP,fg=TEXT,insertbackground=CYAN,relief='flat').pack(fill='x')
    def editor_feedback(self,key,message,status='ok'):
        b=getattr(self,'editor_buttons',{}).get(key)
        if b is None or not b.winfo_exists():return
        timers=getattr(self,'_editor_feedback_timers',{})
        self._editor_feedback_timers=timers
        pending=timers.pop(key,None)
        if pending is not None:
            try:b.after_cancel(pending)
            except tk.TclError:pass
        if not hasattr(b,'_feedback_original'):
            b._feedback_original={k:b.cget(k) for k in ('text','bg','fg','activebackground','activeforeground')}
        color={'ok':'#187846','busy':'#84601e','error':'#982e37'}[status]
        b.configure(text=message,bg=color,fg='#ffffff',activebackground=color,activeforeground='#ffffff')
        def restore():
            timers.pop(key,None)
            if b.winfo_exists() and hasattr(b,'_feedback_original'):
                b.configure(**b._feedback_original)
                del b._feedback_original
        if status!='busy':timers[key]=b.after(2500,restore)
    def save_response(self):
        if self.job is not None or getattr(self,'_auto_preparing',False):
            self.info.set('Finish current audio preparation before saving another response.')
            return False
        if not self.cid:
            self.editor_feedback('save','Select command','error');return False
        text=self.response_box.get('1.0','end-1c').strip() if hasattr(self,'response_box') else self.response.get().strip()
        self.refresh_draft()
        triggers=dict(self.state['responses'].get(self.cid,{}).get('triggers',{}))
        triggers.update({k:v.get().strip() for k,v in getattr(self,'trigger_vars',{}).items()})
        if len(text)>240 or any(len(t)>240 for t in triggers.values()) or (self.response_enabled.get() and not (text or any(triggers.values()))):
            self.info.set('Enter a spoken response of 1-240 characters.')
            self.editor_feedback('save','Check response','error');return False
        previous=self.state['responses'].copy()
        self.state['responses'][self.cid]={'enabled':bool(self.response_enabled.get()),'text':text,'triggers':triggers}
        try:self.save()
        except (OSError,ValueError) as exc:
            self.state['responses']=previous
            self.info.set('Response not saved: '+str(exc))
            self.editor_feedback('save','Save failed','error');return False
        self.editor_feedback('save','Response saved')
        if self.state['responses'][self.cid]['enabled']:
            __import__('auto_voice').prepare(self,self.cid)
        else:self.info.set('Response saved. Spoken response disabled.')
        return True
    def editor(self,parent):
        panel=tk.Frame(parent,bg=BG,padx=8,pady=6,highlightbackground='#345a73',highlightthickness=1)
        rows=[int(x.grid_info()['row']) for x in parent.winfo_children() if x.winfo_manager()=='grid']
        # Insert before original save section without losing original grid/advanced controls.
        before=next((int(w.grid_info()['row']) for w in parent.winfo_children() if w.winfo_manager()=='grid' and isinstance(w,tk.Label) and str(w.cget('text'))=='APPLY CHANGES'),max(rows)+1)
        for w in parent.winfo_children():
            if w is not panel and w.winfo_manager()=='grid' and int(w.grid_info()['row'])>=before:
                w.grid_configure(row=int(w.grid_info()['row'])+1)
        panel.grid(row=before,column=0,columnspan=3,sticky='ew',padx=5,pady=(5,6))
        label(panel,'05 / SPOKEN RESPONSE',font=('Segoe UI',10,'bold'),fg_override=None) if False else None
        tk.Label(panel,text='05 / SPOKEN RESPONSE',bg=BG,fg=CYAN,font=('Segoe UI',10,'bold')).pack(anchor='w')
        tk.Checkbutton(panel,text='Enable spoken response for this command',variable=self.response_enabled,bg=BG,fg=TEXT,selectcolor=DEEP,activebackground=BG,activeforeground=CYAN,wraplength=280,justify='left').pack(anchor='w')
        self.response_title=label(panel,'CUSTOM SPOKEN RESPONSE (editable)',font=('Segoe UI',9,'bold'))
        self.response_title.pack(anchor='w',pady=(5,2))
        entry=tk.Text(panel,height=3,width=26,wrap='word',undo=True,
                      bg=DEEP,fg=TEXT,insertbackground=CYAN,selectbackground='#19546c',
                      selectforeground=TEXT,relief='flat',bd=0,padx=7,pady=6,
                      highlightthickness=1,highlightbackground='#345a73',highlightcolor=CYAN,
                      font=('Segoe UI',10))
        entry.pack(fill='x',pady=(0,3))
        self.response_box=entry
        self.response_count=tk.StringVar(self.app,'0 / 240 characters')
        def sync_from_var(*_):
            value=self.response.get()
            if entry.get('1.0','end-1c')!=value:
                entry.delete('1.0','end');entry.insert('1.0',value)
                entry.edit_reset()
            entry.edit_modified(False)
            self.response_count.set(str(len(value))+' / 240 characters')
        def sync_to_var(_event=None):
            if not entry.edit_modified():return
            entry.edit_modified(False)
            value=entry.get('1.0','end-1c')
            if value!=self.response.get():self.response.set(value)
        self.response.trace_add('write',sync_from_var)
        entry.bind('<<Modified>>',sync_to_var,add='+')
        sync_from_var()
        label(panel,'',textvariable=self.response_count,font=('Segoe UI',9)).pack(anchor='e')
        label(panel,'Type what the AI should say. Save response prepares its audio using the saved Ship AI voice.',wraplength=330,font=('Segoe UI',9)).pack(fill='x',pady=(0,3))
        self.trigger_frame=tk.Frame(panel,bg=BG);self.trigger_frame.pack(fill='x',pady=3)
        self.refresh_trigger_fields()
        self.app.hold_enabled_var.trace_add('write',lambda *_:self.app.after_idle(self.refresh_draft))
        self.editor_buttons={}
        for pair in ((('save','Save response',self.save_response),),
                     (('preview','Preview voice',lambda:self.generate('preview')),('simulate','Simulate response',self.simulate))):
            row=tk.Frame(panel,bg=BG);row.pack(fill='x',pady=3)
            for i,(key,title,action) in enumerate(pair):
                control=btn(row,title,action)
                control.pack(side='left',fill='x',expand=True,padx=(0,2) if i==0 else (2,0))
                self.editor_buttons[key]=control
        label(panel,'Simulation sends no keys. Playback uses cached audio only.',wraplength=330,font=('Segoe UI',9)).pack(fill='x')
        label(panel,'',textvariable=self.info,wraplength=330,font=('Segoe UI',9)).pack(fill='x',pady=(3,0))
        self.editor_panel=panel
    def set_portrait(self,_event=None):
        from owner_voice_halo import CHOICES
        value=next((k for k,v in CHOICES.items() if v==self.portrait_var.get()),'auto')
        old=self.state.get('portrait','auto')
        if value==old:return
        self.state['portrait']=value
        try:self.save()
        except OSError:
            self.state['portrait']=old
            self.portrait_var.set(CHOICES.get(old,CHOICES['auto']))
            self.info.set('Could not save portrait preference.')

    def settings(self,parent):
        # Existing safety card is authoritative for tone; add section immediately after it.
        safety=self.app._premium_settings_cards[1]
        panel=tk.Frame(safety,bg=BG,padx=8,pady=8,highlightbackground='#345a73',highlightthickness=1)
        kids=safety.pack_slaves()
        after=next((w for w in kids if isinstance(w,tk.Label) and 'Replay the activation sound once' in str(w.cget('text'))),None)
        opts={'fill':'x','pady':(7,6)}
        if after:opts['after']=after
        panel.pack(**opts)
        tk.Label(panel,text='SHIP AI VOICE',bg=BG,fg=CYAN,font=('Segoe UI',11,'bold')).pack(anchor='w')
        tk.Checkbutton(panel,text='Spoken command confirmation',variable=self.enabled,bg=BG,fg=TEXT,selectcolor=DEEP,activebackground=BG,activeforeground=CYAN,wraplength=245,justify='left').pack(anchor='w')
        label(panel,'AI voice').pack(anchor='w')
        ttk.Combobox(panel,values=list(VOICES.values()),textvariable=self.voice,state='readonly',width=23).pack(fill='x')
        from owner_voice_halo import CHOICES
        self.portrait_var=tk.StringVar(self.app,CHOICES.get(self.state['portrait'],CHOICES['auto']))
        label(panel,'Reply portrait').pack(anchor='w',pady=(5,0))
        style=ttk.Combobox(panel,values=list(CHOICES.values()),textvariable=self.portrait_var,state='readonly',width=23)
        style.pack(fill='x')
        style.bind('<<ComboboxSelected>>',self.set_portrait)
        label(panel,'Audio profile').pack(anchor='w',pady=(5,0))
        ttk.Combobox(panel,values=list(FX.values()),textvariable=self.fx,state='readonly',width=23).pack(fill='x')
        label(panel,'Voice volume (%)').pack(anchor='w')
        tk.Scale(panel,from_=0,to=100,orient='horizontal',variable=self.volume,bg=BG,fg=TEXT,troughcolor=DEEP,highlightthickness=0).pack(fill='x')
        label(panel,'Speaking speed').pack(anchor='w')
        tk.Scale(panel,from_=.75,to=1.25,resolution=.05,orient='horizontal',variable=self.speed,bg=BG,fg=TEXT,troughcolor=DEEP,highlightthickness=0).pack(fill='x')
        for text,action in [('Save AI settings',lambda:__import__('auto_voice').save_and_prepare(self)),('Preview AI voice',lambda:self.generate('welcome')),('Stop playback',self.stop_playback)]:
            control=btn(panel,text,action)
            control.pack(fill='x',pady=2)
            if text=='Save AI settings':self.save_ai_button=control
        label(panel,'',textvariable=self.info,wraplength=240,font=('Segoe UI',9)).pack(fill='x',pady=3)
        label(panel,'Save AI settings prepares saved ship responses. Cached voices switch instantly. In game: cached audio and single previews/responses are allowed with recognition muted. Bulk generation requires closing Star Citizen.',wraplength=245,font=('Segoe UI',9)).pack(fill='x')
        self.settings_panel=panel
    def generate(self,mode):
        if self.job is not None or getattr(self,'_auto_preparing',False):
            self.info.set('Generation already running.');return
        if self.app.status.get()!='MUTED':
            if not self.app.test_var.get():
                self.info.set('Mute recognition before previewing speech.')
                self.editor_feedback(mode,'Mute required','error');return
            self.app._stop()
            self._auto_preparing=True
            def after_mute():
                if self.closed:return
                if self.app.listener.thread and self.app.listener.thread.is_alive():
                    self.app.after(100,after_mute);return
                self.app.status.set('MUTED')
                self._auto_preparing=False
                self.generate(mode)
            self.app.after(100,after_mute)
            return
        c={k:self.state[k] for k in ('voice','fx','speed')} if mode=='preview' else self.cfg()
        if mode=='all':
            texts=[t for r in self.state['responses'].values() for t in response_texts(r)]
        elif mode=='welcome':texts=['Welcome aboard, Captain. All stations standing by.']
        else:
            texts=[self.response_box.get('1.0','end-1c').strip() if hasattr(self,'response_box') else self.response.get().strip()]
            if mode=='preview':texts.extend(v.get().strip() for v in getattr(self,'trigger_vars',{}).values())
        texts=list(dict.fromkeys(t for t in texts if t and len(t)<=240))
        if not texts:
            self.info.set('No valid spoken responses selected.')
            self.editor_feedback(mode,'Check response','error');return
        CACHE.mkdir(parents=True,exist_ok=True)
        jobs=[{'text':t,'config':c,'path':str(self.path(t,c))} for t in texts if not valid_clip(self.path(t,c))]
        if mode=='preview' and len(texts)>1 and jobs:
            self.info.set('Save Response first to prepare missing trigger audio.');self.editor_feedback(mode,'Save response first','error');return
        if not jobs:
            self.info.set('Audio already cached.')
            if mode in ('preview','welcome'):
                self.preview_clips(mode,texts,c)
            else:self.editor_feedback(mode,'Audio ready')
            return
        in_game=game_running()
        if in_game and (mode=='all' or len(jobs)!=1):
            self.info.set('Bulk generation requires closing Star Citizen.')
            self.editor_feedback(mode,'Game running','error');return
        roots=[CACHE]
        if sum(p.stat().st_size for root in roots for p in root.glob('*.wav'))>=512*1024*1024:
            self.info.set('512 MiB voice cache limit reached. Existing recordings preserved.')
            self.editor_feedback(mode,'Cache full','error');return
        request=VOICE_DIR/'generation-request.json';request.write_text(json.dumps(jobs),encoding='utf-8')
        log=VOICE_DIR/'generation-worker.log'
        with log.open('w',encoding='utf-8') as stream:
            self.job=subprocess.Popen([sys.executable,str(HERE/'auto_voice_worker.py'),str(request),*(['--in-game'] if in_game else [])],stdout=stream,stderr=subprocess.STDOUT,creationflags=0x08004000)
        self.editor_feedback(mode,'Generating...','busy')
        self.info.set('Generating '+str(len(jobs))+' response(s). Initial model download may be required.')
        self.app.after(250,lambda:self.poll(mode,texts,c))
    def poll(self,mode,texts,c):
        if self.closed or self.job is None:return
        rc=self.job.poll()
        if rc is None:
            self.app.after(300,lambda:self.poll(mode,texts,c));return
        self.job=None
        if rc!=0 or not all(valid_clip(self.path(t,c)) for t in texts):
            self.info.set('Neural generation failed. Check generation-worker.log. No Windows voice fallback.')
            self.editor_feedback(mode,'Generation failed','error');return
        self.info.set('Audio ready. Neural generator closed; cached playback only.')
        if mode in ('preview','welcome'):
            self.preview_clips(mode,texts,c)
        else:self.editor_feedback(mode,'Audio ready')
    def preview_clips(self,mode,texts,c):
        if speech_busy(self) or getattr(self,'_preview_active',False):
            self.info.set('Preview already playing.');return
        self._preview_token=getattr(self,'_preview_token',0)+1
        token=self._preview_token
        self._preview_active=True
        paths=[self.path(t,c) for t in texts]
        volume=int(self.volume.get())
        profile=os.environ.get('FLIGHT_NEXUS_DATA_DIR')
        from owner_voice_halo import avatar_for,ROOT
        style=avatar_for(self.state.get('portrait','auto'),c.get('voice'))
        demo=(mode=='welcome' and profile and volume>0 and paths and
              all(valid_clip(p) for p in paths) and style in ('violet','gunblue'))
        def current():return not self.closed and self._preview_token==token
        def finish(ok):
            if demo:
                self._preview_emma_until=time.monotonic()+1.25
            self._preview_active=False
            self.channel=None;self.sound=None
            self.editor_feedback(mode,'Preview complete' if ok else 'Preview stopped','ok' if ok else 'error')
            self.info.set('Preview complete.' if ok else 'Preview stopped.')
        def next_clip():
            if not current():return
            if self.app.status.get()!='MUTED':finish(False);return
            if not paths:finish(True);return
            if not self.play_clip(paths.pop(0),volume,c.get('voice')):finish(False);return
            self.app.after(75,wait_clip)
        def wait_clip():
            if not current():return
            if speech_busy(self):self.app.after(75,wait_clip);return
            self.app.after(175,next_clip)
        self.editor_feedback(mode,'Playing preview','busy')
        if demo:
            try:
                from emma_desktop_portrait import clip
                from emma_visual_controller import wake,desktop_lift_seconds
                clip(str(ROOT),'wake',style)
                length=round(1000*desktop_lift_seconds(style))
                wake(profile,style)
                self._preview_emma_until=time.monotonic()+length/1000+7
                page=getattr(self.app,'settings_page',None)
                if page is not None and getattr(self.app,'_compact_active_page',None) is page:
                    self.app.navigate(page,toggle=True)
                self.app.after(length,next_clip)
                return
            except (OSError,ValueError,ImportError,AttributeError):
                self._preview_emma_until=0
        next_clip()
    def deck_wake_visual(self, desktop_only=False):
        if not self.state.get('enabled') or not self.enabled.get():return
        profile=os.environ.get('FLIGHT_NEXUS_DATA_DIR')
        view=self.state.get('portrait','auto')
        key=self.state.get('voice','')
        from owner_voice_halo import avatar_for
        if avatar_for(view,key)=='gunblue':
            from emma_visual_controller import wake
            wake(profile,'gunblue',desktop_only=desktop_only)
        elif view=='violet' or (view=='auto' and ('emma' in key.lower() or key=='robot_female')):
            from emma_visual_controller import wake
            wake(profile,'violet',desktop_only=desktop_only)

    def _deck_reply(self, present):
        from fd_ai_state import publish
        profile=os.environ.get('FLIGHT_NEXUS_DATA_DIR')
        if not profile:return
        if not present:
            publish(profile,None)
            from emma_visual_controller import reply
            reply(profile,False,None)
            return
        view=self.state.get('portrait','auto')
        voice=self._halo_voice_key
        normalized=voice[6:] if voice.startswith('robot_') and voice not in ('robot_male','robot_female') else voice
        style=view if view in ('violet','gunblue','mic') else ('gunblue' if normalized in ('am_michael','am_onyx','bm_george','robot_male') else 'violet')
        publish(profile,style)
        from emma_visual_controller import reply
        reply(profile,True,style)

    def _deck_reply_tick(self):
        self._deck_reply_job=None
        sound=getattr(self,'sound',None)
        if not speech_busy(self) or sound is None or sound.get_volume()<=0:
            self._deck_reply(False)
            return
        self._deck_reply(True)
        self._deck_reply_job=self.app.after(170,self._deck_reply_tick)

    def _cancel_deck_reply(self):
        job=getattr(self,'_deck_reply_job',None)
        if job:
            self.app.after_cancel(job)
            self._deck_reply_job=None
        self._deck_reply(False)

    def stop_playback(self):
        self._preview_emma_until=0
        try:self._cancel_deck_reply()
        except Exception:pass
        if getattr(self,'_preview_active',False):
            self._preview_active=False
            self.editor_feedback('preview','Preview stopped')
        self._preview_token=getattr(self,'_preview_token',0)+1
        if speech_busy(self):self.channel.stop()
        self.channel=None;self.sound=None
    def play_clip(self,path,volume,voice_key=None):
        if not valid_clip(path):self.info.set('No cached audio. Generate this response first.');return False
        # Preview is deliberately muted. Production microphone echo suppression is a release gate.
        if self.app.status.get()!='MUTED' and not getattr(self.app.listener,'ship_audio_gate',False):
            self.info.set('Mute recognition before playing a preview to prevent microphone feedback.');return False
        if speech_busy(self):
            self.info.set('Speech already playing; overlapping response skipped.');return False
        try:
            import pygame
            if not pygame.mixer.get_init():pygame.mixer.init()
            self.sound=pygame.mixer.Sound(str(path));self.sound.set_volume(max(0,min(100,volume))/100)
            self.channel=self.sound.play()
            if self.channel is None:raise RuntimeError('No playback channel available')
            # Presentation metadata is set only after an actual playback channel starts.
            self._halo_voice_key=voice_key or self.state.get('voice')
            self._halo_started=time.monotonic()
            try:
                if getattr(self,'_deck_reply_job',None):self.app.after_cancel(self._deck_reply_job)
                self._deck_reply_tick()
            except Exception:pass
            self.info.set('Playing cached response.');return True
        except Exception as e:self.info.set('Audio playback failed: '+str(e));return False
    def play_for(self,cid,kind='action',phrase=''):
        if not self.state['enabled']:self.info.set('Spoken confirmation disabled.');return False
        r=self.state['responses'].get(cid,{})
        if not r.get('enabled'):self.info.set('Spoken response disabled for this command.');return False
        c={k:self.state[k] for k in ('voice','fx','speed')}
        text=response_text(r,kind,phrase)
        return self.play_clip(self.path(text,c),self.state['volume'],c.get('voice')) if text else False
    def simulate(self):
        if self.app.status.get()!='MUTED':
            self.info.set('Mute recognition before simulating speech.');return
        if not self.save_settings() or not self.save_response():
            self.editor_feedback('simulate','Save failed','error');return
        if self.job is not None or getattr(self,'_auto_preparing',False):
            self.info.set('Preparing saved response. Simulate again when audio is ready.');return
        r=self.state['responses'].get(self.cid,{})
        texts=response_texts(r) if self.state['enabled'] else []
        if not texts:return
        cfg={k:self.state[k] for k in ('voice','fx','speed')}
        if not all(valid_clip(self.path(t,cfg)) for t in texts):
            self.info.set('Save Response first to prepare audio.');return
        self.app._play_execution_tone()
        self.preview_clips('simulate',texts,cfg)
        self.app.log('SHIP VOICE SIMULATION: no game input sent.')
    def close(self):
        self.closed=True;self.stop_playback()
        if self.job is not None and self.job.poll() is None:
            # Kill only the dedicated worker and its children, never the user's browser.
            subprocess.run(['taskkill','/PID',str(self.job.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=0x08000000,timeout=5)
        self.job=None

def install(App,module):
    orig_commands=App._build_commands;orig_settings=App._build_settings
    orig_select=App._select_command;orig_save=App._save_command;orig_opts=App._save_options
    def voice(self):
        if not hasattr(self,'_ship_voice'):self._ship_voice=ShipVoice(self,module)
        return self._ship_voice
    def commands(self,parent):
        orig_commands(self,parent);voice(self).editor(parent.winfo_children()[3])
    def settings(self,parent):
        orig_settings(self,parent);voice(self).settings(parent)
    def select(self,*a,**kw):
        result=orig_select(self,*a,**kw)
        if hasattr(self,'_ship_voice'):self._ship_voice.load_selection()
        return result
    def save(self,*a,**kw):
        result=orig_save(self,*a,**kw)
        if result is True:voice(self).save_response()
        return result
    def options(self,*a,**kw):
        result=orig_opts(self,*a,**kw)
        if result is True:voice(self).save_settings()
        return result
    App._build_commands=commands;App._build_settings=settings;App._select_command=select
    App._save_command=save;App._save_options=options
    # Reuse native command execution; never invent a new key-output path.
    original_start=App._start
    original_stop=App._stop
    original_dispatch=App._dispatch
    original_init=App.__init__
    def init(self,*a,**kw):
        original_init(self,*a,**kw)
        self.game_var.set(True)
        self.config_data['game_only']=True
        self.bind('<Destroy>',lambda e: self._ship_voice.close() if e.widget is self and hasattr(self,'_ship_voice') else None,add='+')
    def qa_stop(self,*a,**kw):
        self._qa_speech_token=getattr(self,'_qa_speech_token',0)+1
        self._qa_speaking=False
        if hasattr(self,'_ship_voice'):self._ship_voice.stop_playback()
        self.listener.ship_audio_gate=False
        return original_stop(self,*a,**kw)
    def qa_start(self,*a,**kw):
        if getattr(self,'_qa_speaking',False):return
        u=self._ship_voice
        if getattr(u,'_preview_active',False):
            u.info.set('Stop preview playback before starting recognition.');return
        if getattr(u,'_auto_preparing',False) or u.job is not None:
            u.info.set('Voice preparation running. Start Listening when ready.');return
        self.game_var.set(True)
        self.config_data['game_only']=True
        # Native Whisper English command focus remains authoritative.
        if self.engine_var.get()=='whisper-en':self.recognition_mode.set('Command focus')
        return original_start(self,*a,**kw)
    def speak_chain(self,cids,simulated=False,verified_text=None):
        def trace(message):
            self.log(message)
            try:
                with (VOICE_DIR/'ship-ai-playback.log').open('a',encoding='utf-8') as f:
                    f.write(time.strftime('%H:%M:%S')+' '+message+'\n')
            except OSError:pass

        u=self._ship_voice
        if getattr(self,'_qa_speaking',False) or self.listener.stop_event.is_set():return
        if not u.state['enabled']:return
        c={k:u.state[k] for k in ('voice','fx','speed')}
        clips=[]
        if verified_text is not None:
            exact=u.path(verified_text,c)
            generic=u.path('Sequence verified. No inputs sent.' if simulated else 'Sequence sent.',c)
            if valid_clip(exact):clips.append(('verified_sequence',exact))
            elif valid_clip(generic):clips.append(('verified_sequence',generic))
            else:trace('SHIP AI: verified sequence cue is not cached for the selected voice.')
        for item in cids:
            cid,kind,phrase=item if isinstance(item,tuple) else (item,'action','')
            r=u.state['responses'].get(cid,{})
            text=response_text(r,kind,phrase)
            if not r.get('enabled') or not text:continue
            path=u.path(text,c)
            if valid_clip(path):clips.append((cid,path))
            else:trace('SHIP AI: cached audio missing for '+str(cid))
        if not clips:return
        # Native mute cancels continuous actions; never do that merely to speak.
        continuous=bool(self.holds.active() or self.repeats.active())
        if self.sequences.active() or getattr(self,'chain_pending',None):
            trace('SHIP AI: response skipped while another sequence or confirmation is active.');return
        keep_capture=continuous or getattr(self,'active_engine','') in ('hybrid-preview','hybrid-light-trial','hybrid-sequence-trial','hybrid')
        engine=getattr(self,'active_engine','')
        hybrid_repeat_reply=(engine=='hybrid' and not self.holds.active() and verified_text is None
                             and len(cids)==1 and isinstance(cids[0],tuple)
                             and cids[0][1] in ('repeat_start','repeat_stop'))
        if continuous and engine!='whisper-en' and not hybrid_repeat_reply:
            trace('SHIP AI: this continuous reply has no supported capture protection.');return
        if speech_busy(u):
            trace('SHIP AI: response skipped because playback is busy.');return
        self._qa_speaking=True
        token=getattr(self,'_qa_speech_token',0)+1
        self._qa_speech_token=token
        volume=u.state['volume']
        if keep_capture:
            self.listener.ship_audio_gate=True
            self.router.reset();self._preview_wake_reset()
            self.listener.wake_gate_state=(self.listener.wake_gate_state[0],0.)
        else:original_stop(self)
        def current():
            return token==self._qa_speech_token and self.winfo_exists()
        def resume():
            if not current():return
            if (speech_busy(u)) or (not keep_capture and self.listener.thread and self.listener.thread.is_alive()):
                self.after(100,resume);return
            u.channel=None;u.sound=None
            self._qa_speaking=False
            if keep_capture:self.listener.ship_audio_gate=False
            else:qa_start(self)
        def speak_next():
            if not current():return
            if not keep_capture and self.listener.thread and self.listener.thread.is_alive():
                self.after(100,speak_next);return
            if not keep_capture:self.status.set('MUTED')
            if not clips:
                self.after(200,resume);return
            cid,path=clips.pop(0)
            ok=u.play_clip(path,volume,c.get('voice'))
            trace('SHIP AI: '+('simulated' if simulated else 'submitted')+' response '+('started' if ok else 'failed')+' for '+str(cid))
            self.after(75,wait_clip)
        def wait_clip():
            if not current():return
            if speech_busy(u):
                self.after(75,wait_clip);return
            self.after(175,speak_next)
        self.after(350,speak_next)
    def speak_sequence_verified(self,plan):
        if self.active_engine not in ('hybrid-preview','hybrid') or not self.test_var.get():return
        names=[alias.strip() for _,_,alias in plan]
        if not names or any(not alias for alias in names):return
        line='Sequence verified: '+', then '.join(names)+'. No inputs sent.'
        speak_chain(self,(),simulated=True,verified_text=line)

    def speak_sequence_sent(self,aliases):
        if self.active_engine in ('hybrid-sequence-trial','hybrid') and not self.test_var.get():
            speak_chain(self,(),simulated=False,verified_text='Sequence sent: '+', then '.join(aliases)+'.')

    def speak_submitted(self,cid,simulated=False):
        return speak_chain(self,(cid,),simulated)
    def qa_dispatch(self,cid,phrase='',confirmed=False):
        if not self.test_var.get():
            if getattr(self,'_qa_speaking',False):return
            if not module.is_star_citizen_focused():
                self.log('KEY BLOCKED: Star Citizen must be focused in live QA.');return
            return original_dispatch(self,cid,phrase,confirmed)
        if not module.command_enabled(self.config_data,cid):return
        self.log('SHIP VOICE QA: recognized '+str(cid)+'; Test Mode, no game input.')
        if confirmed:self._play_confirmation_accepted()
        else:self._play_execution_tone()
        speak_submitted(self,(cid,'action',phrase),True)
    App.__init__=init
    App._start=qa_start
    App._stop=qa_stop
    App._dispatch=qa_dispatch
    App._ship_voice_submitted=speak_submitted
    App._ship_voice_chain_submitted=speak_chain
    App._ship_voice_sequence_verified=speak_sequence_verified
    App._ship_voice_sequence_sent=speak_sequence_sent
