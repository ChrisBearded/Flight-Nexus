import threading,time
class SequenceController:
    """Exclusive, finite sequence; no direct knowledge of game or Tk."""
    def __init__(self,lock,notify=lambda msg:None):
        self.lock=lock;self.notify=notify;self.guard=threading.Lock()
        self.job=None
    def active(self):
        with self.guard:return self.job is not None
    def cancel(self):
        with self.guard:
            if self.job:self.job.set();return True
            return False
    def start(self,name,steps,allowed,send,on_complete=None):
        stop=threading.Event()
        with self.guard:
            if self.job or not allowed() or not self.lock.acquire(blocking=False):return False
            self.job=stop
        def permitted():return not stop.is_set() and allowed()
        def worker():
            done=0
            success=False
            try:
                for i,step in enumerate(steps,1):
                    if not permitted():break
                    send(step)
                    done+=1
                    self.notify(f'SEQUENCE INPUT SENT: {i}/{len(steps)} {step["name"]}; game state not verified.')
                    if not permitted():break
                    if i==len(steps):continue
                    end=time.monotonic()+step['delay']
                    while permitted() and time.monotonic()<end:
                        stop.wait(min(.05,max(0,end-time.monotonic())))
                    if not permitted():break
                success=done==len(steps) and permitted()
                self.notify(f'SEQUENCE {"COMPLETED" if success else "STOPPED"}: {name} ({done}/{len(steps)} inputs sent).')
            except Exception as exc:self.notify('SEQUENCE ERROR: '+str(exc))
            finally:
                with self.guard:
                    self.job=None
                    self.lock.release()
                if on_complete is not None:on_complete(success)
        # Non-daemon: an in-flight bounded key press must get its key-up on clean exit.
        try:threading.Thread(target=worker,name='flight-nexus-sequence',daemon=False).start()
        except Exception:
            with self.guard:self.job=None;self.lock.release()
            raise
        return True
