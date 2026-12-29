"""One workspace refresh, with no implicit enabling of stopped modules."""
NAMES=('Epic Arrival','Voice Command','Head Tracker')
TRANSIENT=('STARTING','STOPPING')

class WorkspaceRefresh:
    def __init__(self, schedule, clock, state, stop, start, deck_ready, deck_refresh, report, closing):
        self.schedule=schedule;self.clock=clock;self.state=state
        self.stop=stop;self.start=start;self.deck_ready=deck_ready
        self.deck_refresh=deck_refresh;self.report=report;self.closing=closing
        self.busy=False;self.pending={};self.good=[];self.failed=[]
    def run(self):
        if self.busy or self.closing():return False
        states={n:self.state(n) for n in NAMES}
        deck=self.deck_ready()
        moving=[n for n,s in states.items() if s in TRANSIENT]
        if deck=='busy':moving.append('Flight Deck')
        if moving:
            self.report('Wait for '+', '.join(moving)+' to finish before refreshing.',False)
            return False
        chosen=[n for n,s in states.items() if s=='ACTIVE']
        if not chosen and deck!='active':
            self.report('No active modules to refresh.',False)
            return False
        self.busy=True;self.pending={};self.good=[];self.failed=[]
        self.report('Refreshing active Nexus modules…',True)
        for n in chosen:
            try:
                self.stop(n)
                self.pending[n]=('stop',self.clock()+18)
            except Exception:
                self.failed.append(n)
        if deck=='active':
            self.pending['Flight Deck']=('deck',self.clock()+45)
            try:self.deck_refresh(self.done_deck)
            except Exception:self.done_deck(False)
        self.poll()
        return True
    def done_deck(self,success):
        if self.closing() or self.pending.get('Flight Deck',('',0))[0]!='deck':return
        self.pending.pop('Flight Deck',None)
        (self.good if success else self.failed).append('Flight Deck')
    def poll(self):
        if self.closing():
            self.busy=False;self.pending.clear();return
        for name,(phase,deadline) in tuple(self.pending.items()):
            try:
                if self.clock()>=deadline:raise RuntimeError('timed out')
                if phase=='deck':continue
                state=self.state(name)
                if state=='ERROR':raise RuntimeError('module error')
                if phase=='stop' and state=='STANDBY':
                    self.start(name)
                    self.pending[name]=('start',self.clock()+28)
                elif phase=='start' and state=='ACTIVE':
                    self.good.append(name);del self.pending[name]
            except Exception:
                self.failed.append(name);self.pending.pop(name,None)
        if self.pending:
            self.schedule(250,self.poll);return
        self.busy=False
        ok=('Refreshed '+', '.join(self.good)+'.') if self.good else 'No modules confirmed refreshed.'
        error=(' Check '+', '.join(self.failed)+'.') if self.failed else ''
        self.report(ok+error,False)
