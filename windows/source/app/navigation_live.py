"""Owner-only QA: reuse native validated recognition and cached Ship AI audio."""
import json,time,re,threading,queue,os
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from navigation_catalog import PLACES,lookup,label,key
from route_plotter import GameUI,RouteError
from ship_voice_ui import VOICE_DIR,valid_clip,speech_busy,btn,game_running
from whisper_live_gate import wake_names
from serenity_core import normalize
HERE=Path(__file__).resolve().parent
SETTINGS=VOICE_DIR/'navigation-settings.json'
START='Routing to {destination}.'
DONE='Course plotted to {destination}. Awaiting quantum alignment, Captain.'
FAIL='Unable to verify the route to {destination}. Please check your starmap.'
FALLBACKS=('Routing to requested destination.','Course plotted. Awaiting quantum alignment, Captain.','Unable to verify the route. Please check your starmap.')
def parse(text,cfg,router,now,prefix='set course to'):
    text=normalize(text)
    for w in sorted(wake_names(cfg),key=len,reverse=True):
        if text.startswith('hey '+w+' '):text=text[4:]
        if text.startswith(w+' '):
            text=text[len(w):].strip();break
    else:
        if router.wake_until<=now:return None
    prefix=normalize(prefix)
    if prefix in ('set course to','set a course to','set the course to'):
        text=re.sub(r'^set (?:a |the )?course to(?= |$)','set course to',text);prefix='set course to'
    if not prefix or not (text==prefix or text.startswith(prefix+' ')):return None
    return lookup(text[len(prefix):].strip())
def save_json(p,raw):
    t=p.with_suffix('.tmp');t.write_text(json.dumps(raw,indent=2),encoding='utf-8');os.replace(t,p)
def catalog_voice_lines(places,template):
    # One full natural line per distinct name; existing per-destination
    # success and failure clips still take priority when available.
    priorities={'planets':0,'cities':1,'space_stations':2,'observed map marker':3,'moons':4}
    ordered=sorted((r for r in places if r['marker']),
                   key=lambda r:(priorities.get(r['kind'],5),r['name'].casefold()))
    return tuple(dict.fromkeys(template.replace('{destination}',r['name']) for r in ordered))

class Nav:
    def __init__(self,a):
        self.a=a;self.busy=False;self.cancel=threading.Event();self.events=queue.Queue();self.job=None;self.token=0
        raw={}
        try:raw=json.loads(SETTINGS.read_text(encoding='utf-8-sig'))
        except (OSError,ValueError):pass
        if not isinstance(raw,dict):raw={}
        self.enabled=tk.BooleanVar(a,raw.get('enabled') is True)
        self.live=tk.BooleanVar(a,raw.get('live') is True)
        self.prefix=tk.StringVar(a,raw.get('prefix','Set course to'))
        self.start=tk.StringVar(a,raw.get('start',START));self.done=tk.StringVar(a,raw.get('done',DONE));self.fail=tk.StringVar(a,raw.get('fail',FAIL))
        self.status=tk.StringVar(a,'Navigation enabled; live plotting allowed.' if self.enabled.get() and self.live.get() else 'Navigation enabled; preview only.' if self.enabled.get() else 'Navigation inactive.')
        self.detail=tk.StringVar(a,'Skyline opens automatically and closes after a verified route. Manual quantum only.')
        self.search=tk.StringVar(a,'Levski')
        self.audio=tk.StringVar(a,'Personalized audio when cached; generic acknowledgments otherwise. No synthesis during routing.')
        self._reply_worker=None; self._reply_due=0.; self._reply_blocked=False
        self._reply_queue=[]; self._reply_preferred=None
        self.build()
        if (VOICE_DIR/'nav-serial-replies.enabled').is_file():
            self.queue_saved_replies()
        a.after(15000,self.poll_saved_replies)
    def build(self):
        a = self.a
        from serenity_modern_ui import BG, PANEL, DEEP, CYAN, TEXT, MUTED, EDGE, ConceptButton
        page = tk.Frame(a.tabs, bg=BG)
        a.tabs.add(page, text="Flight Assistant")
        nav = a._compact_nav
        index = len(a.nav_buttons)
        nav.columnconfigure(index, weight=1, uniform="voice_nav")
        def show():
            halo = getattr(getattr(a, "_owner_voice_halo", None), "frame", None)
            if halo is not None:
                halo.grid_remove()
            if not a.tabs.winfo_manager():
                a.tabs.pack(fill="both", expand=True, after=nav)
            a.tabs.select(page)
            a._compact_active_page = page
            for candidate, widget in a.nav_buttons.items():
                widget.accent = candidate is page
                widget.draw()
        button = ConceptButton(nav, "Flight Assistant", show, False, 100)
        button.configure(height=36)
        button.grid(row=0, column=index, sticky="ew", padx=2)
        a.nav_buttons[page] = button
        self.show = show
        self.panel = page
        outer = tk.Canvas(page, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(page, orient="vertical", command=outer.yview, style="Nexus.Vertical.TScrollbar")
        sb.pack(side="right", fill="y")
        outer.pack(side="left", fill="both", expand=True)
        outer.configure(yscrollcommand=sb.set)
        content = tk.Frame(outer, bg=BG, padx=10, pady=4)
        inner = outer.create_window((0, 0), window=content, anchor="nw")
        outer.bind("<Configure>", lambda e: outer.itemconfigure(inner, width=e.width))
        content.bind("<Configure>", lambda e: outer.configure(scrollregion=outer.bbox("all")))
        def wheel(event):
            outer.yview_scroll(-max(1, abs(event.delta)//120) if event.delta > 0 else max(1, abs(event.delta)//120), "units")
            return "break"
        outer.bind("<MouseWheel>", wheel)
        def card(title):
            box = tk.Frame(content, bg=PANEL, highlightbackground=EDGE, highlightthickness=1, bd=0)
            box.pack(fill="x", pady=(0, 10), padx=2)
            def pack_text(text=None, var=None, size=10, color=MUTED, bold=False):
                options = {"textvariable":var} if var is not None else {"text":text}
                w = tk.Label(box, bg=PANEL, fg=color, anchor="w", justify="left", font=("Segoe UI",size,"bold" if bold else "normal"), **options)
                w.pack(fill="x", padx=13, pady=(7,3))
                box.bind("<Configure>", lambda e: w.configure(wraplength=max(110,e.width-28)), add="+")
                w.bind("<MouseWheel>",wheel)
                return w
            pack_text(title,size=14,color=TEXT,bold=True)
            return box,pack_text
        def row(box,title,var,check=False):
            line = tk.Frame(box,bg=PANEL)
            line.pack(fill="x",padx=13,pady=(4,5))
            w = tk.Label(line,text=title,bg=PANEL,fg=TEXT,anchor="w",font=("Segoe UI",10))
            w.pack(side="left")
            if check:
                ctrl=tk.Checkbutton(line,variable=var,bg=PANEL,fg=TEXT,selectcolor=DEEP,activebackground=PANEL,activeforeground=CYAN,highlightthickness=0,command=on_switch)
                ctrl.pack(side="right")
            else:
                ctrl=tk.Entry(line,textvariable=var,bg=DEEP,fg=TEXT,insertbackground=TEXT,relief="flat",width=26,highlightbackground=EDGE,highlightcolor=CYAN,highlightthickness=1,font=("Segoe UI",10))
                ctrl.pack(side="right",fill="x",expand=True,padx=(12,0),ipady=4)
            tk.Frame(box,bg=EDGE,height=1).pack(fill="x",padx=13)
            return ctrl
        def actions(box, items):
            bar=tk.Frame(box,bg=PANEL)
            bar.pack(fill="x",padx=13,pady=9)
            result=[]
            for i,(title,callback,primary) in enumerate(items):
                w=ConceptButton(bar,title,callback,primary,90)
                w.configure(height=34)
                bar.columnconfigure(i,weight=1,uniform="flightassist")
                w.grid(row=0,column=i,sticky="ew",padx=(0 if i==0 else 3,0))
                result.append(w)
            return result
        def on_switch():
            a.listener.hybrid_navigation_enabled=bool(self.enabled.get())
            if not self.enabled.get() or not self.live.get(): self.cancel.set()
            self.status.set("Assistant off" if not self.enabled.get() else "Assistant on · live plotting armed" if self.live.get() else "Assistant on · lookup only")
            self.detail.set("Live plotting is off." if not self.live.get() else "Live plotting takes effect only with the assistant enabled. Quantum travel stays manual.")
        status, lab = card("Route status")
        lab(var=self.status,size=12,color=CYAN,bold=True)
        lab(var=self.detail)
        row(status,"Enable Navigation Assistant",self.enabled,True)
        row(status,"Allow Live Map Plotting",self.live,True)
        find, lab = card("Destination lookup")
        self.destination_entry=row(find,"Destination",self.search)
        self.destination_entry.bind("<Return>",lambda e:self.find())
        self.find_button,self.prepare_button,self.cancel_button=actions(find,[
            ("Find destination",self.find,True),("Prepare voice responses",self.prepare,False),("Cancel navigation",self.abort,False)])
        actions(find,[("Prepare all destination names",self.prepare_catalog,False)])
        lab(var=self.audio)
        lab("Lookup doesn’t send game inputs. Close Star Citizen before preparing voice responses.")
        voice, lab = card("Voice responses")
        row(voice,"Command prefix",self.prefix)
        row(voice,"Searching",self.start)
        row(voice,"Route verified",self.done)
        row(voice,"Could not set route",self.fail)
        save_caption = "Save navigation settings"
        flash_job = None
        def set_save_caption(caption):
            self.save_button.caption = caption
            self.save_button.draw()
        def reset_save_caption():
            nonlocal flash_job
            flash_job = None
            set_save_caption(save_caption)
        def save_with_feedback():
            nonlocal flash_job
            if flash_job is not None:
                self.save_button.after_cancel(flash_job)
                reset_save_caption()
            if self.save():
                set_save_caption("Navigation settings saved")
                flash_job = self.save_button.after(2200, reset_save_caption)
        self.save_button,=actions(voice,[(save_caption,save_with_feedback,True)])
        on_switch()
    def save(self):
        if not all('{destination}' in v.get() and len(v.get())<=180 for v in (self.start,self.done,self.fail)) or not self.prefix.get().strip():
            self.detail.set('Each response needs {destination}; prefix must not be empty.');return
        try:
            save_json(SETTINGS,{'prefix':self.prefix.get(),'start':self.start.get(),'done':self.done.get(),'fail':self.fail.get(),'enabled':bool(self.enabled.get()),'live':bool(self.live.get())})
        except OSError as exc:
            self.detail.set('Navigation settings could not be saved: '+str(exc));return
        self.detail.set('Navigation settings saved.')
        try:
            (VOICE_DIR/'nav-serial-replies.enabled').touch()
            self.queue_saved_replies()
        except OSError:
            self.audio.set('Settings saved; could not queue the voice clips.')
        return True
    def find(self):
        rows=lookup(self.search.get());self.detail.set(' / '.join(label(r) for r in rows) if rows else 'No matching destination.')
        if len(rows)==1:self.audio.set('Cached voice: '+', '.join(k+(' ready' if valid_clip(self.clip(v.get(),rows[0])) else ' pending') for k,v in [('search',self.start),('confirmed',self.done),('failure',self.fail)]))
    def clip(self,t,r):
        u=self.a._ship_voice;cfg={k:u.state[k] for k in ('voice','fx','speed')}
        line=t.replace('{destination}',r['name'])
        paced=self.paced_path(line,cfg)
        return paced if valid_clip(paced) else u.path(line,cfg)
    def paced_path(self,t,cfg):
        return self.a._ship_voice.path(t,dict(cfg,route_pause_v=1))
    def queue_saved_replies(self):
        voice=self.a._ship_voice
        cfg={k:voice.state[k] for k in ('voice','fx','speed')}
        names=[r['name'] for r in lookup(self.search.get()) if r['marker']]
        names+=['Lorville','Hurston','Orison','MicroTech','New Babbage','Crusader','Port Tressler']
        names+=list(dict.fromkeys(r['name'] for r in PLACES if r['marker']))
        self._reply_queue=[]; self._reply_blocked=False
        self._reply_due=time.monotonic()+20.
        for name in dict.fromkeys(names):
            for v,default in ((self.start,START),(self.done,DONE),(self.fail,FAIL)):
                t=v.get().strip()
                if t==default or '{destination}' not in t:continue
                line=t.replace('{destination}',name)
                path=self.paced_path(line,cfg)
                if not valid_clip(path):
                    self._reply_queue.append((name,dict(text=line,path=str(path),config=cfg,pause_commas_ms=170)))
        if self._reply_queue:self.audio.set('Personalized replies queued: '+str(len(self._reply_queue))+'. Preparing one at a time.')
    def poll_saved_replies(self):
        a=self.a; u=a._ship_voice
        try:
            if self._reply_worker is not None:
                code=self._reply_worker.poll()
                if code is None:return
                if u.job is self._reply_worker:u.job=None
                self._reply_worker=None;self._reply_due=time.monotonic()+45.
                if code:
                    self._reply_blocked=True
                    self.audio.set('Personalized reply queue paused. Existing audio is kept. Save to retry.')
                    return
                self.audio.set('Personalized replies remaining: '+str(len(self._reply_queue)))
            if not self._reply_queue or self._reply_blocked or time.monotonic()<self._reply_due:return
            if game_running():return  # never compete with a live route or retry blocked synthesis
            if self.busy or u.job is not None or getattr(u,'_auto_preparing',False) or speech_busy(u) or getattr(a,'_qa_speaking',False):return
            preferred=next((i for i,(name,job) in enumerate(self._reply_queue) if name==self._reply_preferred),0)
            name,job=self._reply_queue.pop(preferred)
            if valid_clip(Path(job['path'])):return
            import subprocess,sys
            req=VOICE_DIR/'nav-serial-reply-request.json';save_json(req,[job])
            with (VOICE_DIR/'nav-serial-reply.log').open('a',encoding='utf-8') as f:
                self._reply_worker=subprocess.Popen([sys.executable,str(HERE/'auto_voice_worker.py'),str(req)],
                  stdout=f,stderr=subprocess.STDOUT,creationflags=0x08004000|subprocess.BELOW_NORMAL_PRIORITY_CLASS)
                u.job=self._reply_worker
            self.audio.set('Preparing one personalized reply for '+name+'.')
        except (OSError,ValueError):
            self._reply_blocked=True
            self.audio.set('Could not prepare personalized audio. Existing audio is kept.')
        finally:a.after(5000,self.poll_saved_replies)
    def prepare(self):
        # Per destination, no bulk downloads/generation during gameplay.
        a=self.a;u=a._ship_voice;rs=lookup(self.search.get())
        if len(rs)!=1 or game_running() or a.status.get()!='MUTED' or u.job is not None or self.busy:
            self.audio.set('Choose one destination, mute recognition, and close Star Citizen before preparing audio.');return
        import subprocess,sys
        cfg={k:u.state[k] for k in ('voice','fx','speed')}
        jobs=[]
        for v in (self.start,self.done,self.fail):
            t=v.get();p=self.clip(t,rs[0])
            if '{destination}' in t and not valid_clip(p):jobs.append(dict(text=t.replace('{destination}',rs[0]['name']),path=str(p),config=cfg))
        for t in FALLBACKS:
            p=u.path(t,cfg)
            if not valid_clip(p):jobs.append(dict(text=t,path=str(p),config=cfg))
        if not jobs:self.audio.set('All selected responses are ready.');return
        req=VOICE_DIR/'nav-voice-request.json';save_json(req,jobs)
        with (VOICE_DIR/'nav-voice-worker.log').open('a',encoding='utf-8') as f:
            u.job=subprocess.Popen([sys.executable,str(HERE/'auto_voice_worker.py'),str(req)],stdout=f,stderr=subprocess.STDOUT,creationflags=0x08004000)
        def poll():
            if u.job is None:return
            if u.job.poll() is None:a.after(700,poll);return
            u.job=None;self.find()
        self.audio.set('Preparing selected cached responses.');a.after(500,poll)
    def prepare_catalog(self):
        a=self.a;u=a._ship_voice
        if game_running() or a.status.get()!='MUTED' or u.job is not None or self.busy or getattr(u,'_auto_preparing',False):
            self.audio.set('Close Star Citizen and mute recognition before preparing all destination names.');return
        import subprocess,sys
        template=self.start.get()
        if '{destination}' not in template:
            self.audio.set('Add {destination} to the Searching line to prepare named replies.');return
        cfg={k:u.state[k] for k in ('voice','fx','speed')}
        all_lines=catalog_voice_lines(PLACES,template)
        paths=[(t,u.path(t,cfg)) for t in all_lines]
        jobs=[dict(text=t,path=str(p),config=cfg) for t,p in paths if not valid_clip(p)]
        if not jobs:
            self.audio.set(f'All {len(paths)} destination names are ready.');return
        req=VOICE_DIR/'nav-catalog-voice-request.json';save_json(req,jobs)
        with (VOICE_DIR/'nav-catalog-voice-worker.log').open('a',encoding='utf-8') as f:
            worker=subprocess.Popen([sys.executable,str(HERE/'auto_voice_worker.py'),str(req),'--route-catalog'],
                                    stdout=f,stderr=subprocess.STDOUT,creationflags=0x08004000)
        u.job=worker
        def poll():
            if u.job is not worker:return
            code=worker.poll()
            if code is None:
                a.after(4000,poll);return
            u.job=None
            ready=sum(valid_clip(p) for _,p in paths)
            tail=' Ready.' if ready==len(paths) else ' Run again with Star Citizen closed to resume.'
            self.audio.set(f'{ready}/{len(paths)} destination names cached.'+tail)
        self.audio.set(f'Preparing {len(jobs)} missing destination names. Keep Star Citizen closed.')
        a.after(1000,poll)

    def abort(self):
        self.cancel.set();self.token+=1
        if self.busy:self.detail.set('Cancellation requested; no further clicks will be sent.')
    def route(self,rs,*,hybrid_verified=False):
        a=self.a;u=a._ship_voice
        if not rs:self.status.set('Destination not found');self.detail.set('Repeat an exact destination name.');return
        if len(rs)!=1:self.status.set('Ambiguous destination');self.detail.set('Specify system or parent: '+', '.join(label(r) for r in rs));return
        r=rs[0]
        if self.busy or (u.job is not None and u.job is not self._reply_worker) or getattr(u,'_auto_preparing',False) or getattr(a,'_qa_speaking',False) or a.holds.active() or a.repeats.active() or a.sequences.active() or a.chain_pending or a.router.pending_confirm or speech_busy(u):
            self.status.set('Navigation blocked: another action or speech is active.');return
        if not self.live.get() or a.test_var.get():
            self.status.set('Preview: '+label(r));self.detail.set('Recognized destination; no route sent in simulation/Test Mode.');return
        if not r['marker']:
            self.status.set('No verified quantum marker: '+label(r));return
        verified_engine=a.active_engine=='whisper-en' or (a.active_engine=='hybrid' and hybrid_verified)
        if not verified_engine or a.listener.stop_event.is_set():
            self.status.set('Live navigation requires active verified English recognition.');return
        from windows_keys import is_star_citizen_focused
        if not is_star_citizen_focused():self.status.set('Star Citizen not focused.');return
        if not a.key_output_lock.acquire(blocking=False):self.status.set('Key output busy.');return
        self.busy=True;self.cancel.clear();self.token+=1;token=self.token
        a.router.reset();a._preview_wake_reset();a.listener.ship_audio_gate=True;a._qa_speaking=True
        a.listener.wake_gate_state=(a.listener.wake_gate_state[0],0.)
        trace=[]
        def record_stage(stage,detail):
            trace.append(dict(stage=stage,detail=str(detail)[:260]))
            try:save_json(VOICE_DIR/'nav-last-route.json',dict(at=int(time.time()),stage=stage,place=r['name'],system=r['system'],detail=str(detail)[:300],steps=trace[-10:]))
            except OSError:pass
        record_stage('started','Route requested')
        self.status.set('Routing to '+r['name']);self.detail.set(self.start.get().replace('{destination}',r['name']))
        settings=(self.start.get(),self.done.get(),self.fail.get());volume=u.state['volume']
        self._reply_preferred=r['name']
        try:
            paths=[self.clip(t,r) for t in settings]
            cfg={k:u.state[k] for k in ('voice','fx','speed')}
            timed=[self.paced_path(t.replace('{destination}',r['name']),cfg) for t in settings]
            paths=[timed[i] if valid_clip(timed[i]) else p if valid_clip(p) else u.path(FALLBACKS[i],cfg) for i,p in enumerate(paths)]
        except Exception:
            paths=[None,None,None]
            self.audio.set('Route proceeding without audio.')
        def play(index):
            if u.state['enabled'] and paths[index] is not None and valid_clip(paths[index]):u.play_clip(paths[index],volume)
            elif u.state['enabled']:self.audio.set('Voice clip not cached; text response shown. Prepare destination off-game.')
        try:play(0)
        except Exception:
            self.audio.set('Route proceeding without audio.')
        def worker():
            try:
                ui=GameUI(lambda:not self.cancel.is_set() and not a.listener.stop_event.is_set(),lambda msg:self.events.put(('progress',msg)))
                ui.plot(r);self.events.put(('finished',(True,ui.close_status)))
            except Exception as e:self.events.put(('finished',(False,str(e))))
            finally:a.key_output_lock.release()
        try:threading.Thread(target=worker,daemon=True,name='navigation-map-qa').start()
        except Exception:
            a.key_output_lock.release()
            a.listener.ship_audio_gate=False;a._qa_speaking=False;self.busy=False
            self.status.set('Navigation could not start. No route was sent.')
            return
        def finish(ok,msg):
            if token!=self.token or self.cancel.is_set() or a.listener.stop_event.is_set():
                self.status.set('Navigation cancelled');self.detail.set('No further navigation input. Check the map.');cleanup();return
            self.status.set(('Course plotted to ' if ok else 'Route not verified: ')+r['name'])
            self.detail.set(settings[1 if ok else 2].replace('{destination}',r['name'])+' '+msg)
            record_stage('verified' if ok else 'stopped',msg)
            a.log('NAVIGATION: '+str(ok)+' '+msg)
            audio_until=time.monotonic()+8
            def after_first():
                if token!=self.token or self.cancel.is_set():cleanup();return
                if speech_busy(u):
                    if time.monotonic()<audio_until:a.after(100,after_first);return
                    cleanup(force=True);return
                try:play(1 if ok else 2)
                finally:a.after(150,cleanup)
            after_first()
        cleanup_until=time.monotonic()+56
        def cleanup(force=False):
            if not force and speech_busy(u) and not self.cancel.is_set() and time.monotonic()<cleanup_until:
                a.after(100,cleanup);return
            a.listener.ship_audio_gate=False;a._qa_speaking=False;self.busy=False
        def poll():
            while True:
                try:kind,value=self.events.get_nowait()
                except queue.Empty:break
                if kind=='finished':finish(*value);return
                if not self.cancel.is_set():self.detail.set(value);record_stage('progress',value);a.log('NAVIGATION: '+value)
            a.after(100,poll)
        a.after(100,poll)
def install(App):
    original_init=App.__init__;original_chain=App._interpret_chain;original_stop=App._stop
    def init(self,*args,**kw):
        original_init(self,*args,**kw);self.navigation=Nav(self);old=self.router.handle
        def handle(text,now=None):
            n=self.navigation
            if n.enabled.get() and not self.router.pending_confirm and not self.chain_pending:
                result=parse(text,self.config_data,self.router,time.monotonic() if now is None else now,n.prefix.get())
                if result is not None:
                    self.router.reset();n.route(result);return {'kind':'navigation','message':n.status.get()}
            return old(text,now)
        self.router.handle=handle
    def chain(self,phrase):
        n=getattr(self,'navigation',None)
        if n and n.enabled.get() and not self.chain_pending and not self.router.pending_confirm and parse(phrase,self.config_data,self.router,time.monotonic(),n.prefix.get()) is not None:return phrase
        return original_chain(self,phrase)
    def stop(self,*args,**kw):
        if hasattr(self,'navigation'):self.navigation.abort()
        return original_stop(self,*args,**kw)
    App.__init__=init;App._interpret_chain=chain;App._stop=stop
