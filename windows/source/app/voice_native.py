"""Native Voice Command frame, using the unchanged v0.4 engine and UI source."""
import importlib.util,os
import sys
import types
from pathlib import Path
ROOT=Path(__file__).resolve().parent
SOURCE=ROOT/'voice_module'

def create(parent, sound=None):
    sys.path.insert(0,str(SOURCE))
    path=SOURCE/'serenity_companion.py'
    source=path.read_text(encoding='utf-8-sig')
    assert 'class SerenityApp(tk.Tk):' in source
    source=source.replace('class SerenityApp(tk.Tk):','class SerenityApp(tk.Frame):',1)
    old='class SerenityApp(tk.Frame):\n    def __init__(self):\n        super().__init__()'
    new='''class SerenityApp(tk.Frame):
    def title(self,*args): pass
    def geometry(self,*args): pass
    def minsize(self,*args): pass
    def protocol(self,*args): pass
    def __init__(self,parent):
        super().__init__(parent)'''
    assert old in source
    source=source.replace(old,new,1).replace('widget.winfo_toplevel() is not self','widget.winfo_toplevel() is not self.winfo_toplevel()')
    # Hook only successful existing submissions. No new game input path.
    def inject(old,new):
        nonlocal source
        assert source.count(old)==1,old
        source=source.replace(old,new,1)
    inject("                self.events.put(('command_execution_tone',None))\n                self.events.put(('log', f'KEY SUBMITTED:", "                self.events.put(('command_execution_tone',None))\n                self.events.put(('ship_voice_submitted',(command,'action',phrase)))\n                self.events.put(('log', f'KEY SUBMITTED:")
    inject("        if self.sequences.start(name,steps,allowed,send):", "        def finished(ok):\n            if ok:self.events.put(('ship_voice_submitted',cid))\n        if self.sequences.start(name,steps,allowed,send,on_complete=finished):")
    inject("                self.events.put(('command_execution_tone',None))\n            else:self.log('HOLD BLOCKED:", "                self.events.put(('command_execution_tone',None))\n                self.events.put(('ship_voice_submitted',cid))\n            else:self.log('HOLD BLOCKED:")
    inject("                self.events.put(('command_execution_tone',None))\n            return ok", "                self.events.put(('command_execution_tone',None))\n                self.events.put(('ship_voice_submitted',(cid,'repeat_start','')))\n            return ok")
    inject("                elif tag == 'command_execution_tone':", "                elif tag == 'ship_voice_submitted':\n                    if self.status.get()=='MUTED':self._ship_voice.play_for(*value) if isinstance(value,tuple) else self._ship_voice.play_for(value)\n                    else:self._ship_voice_submitted(value)\n                elif tag == 'command_execution_tone':")

    inject("    def _start_sequence(self,cid,confirmed=False):", "    def _start_sequence(self,cid,confirmed=False,phrase=''):")
    inject("self._start_sequence(command,confirmed=confirmed)", "self._start_sequence(command,confirmed=confirmed,phrase=phrase)")
    inject("if ok:self.events.put(('ship_voice_submitted',cid))", "if ok:self.events.put(('ship_voice_submitted',(cid,'action',phrase)))")

    # Chain speech uses the existing validated execution plan, not a second dispatcher.
    inject("self.events.put(('chain_finished',(generation,ok,terminal)))",
           "self.events.put(('chain_finished',(generation,ok,terminal,tuple((cid,'action',alias) for kind,cid,alias in plan if kind in ('action','confirm')))))")
    inject("generation,ok,terminal=value", "generation,ok,terminal,spoken_ids=value")
    inject("                        if ok and terminal:",
           "                        if ok and not terminal and self.active_engine not in ('hybrid','hybrid-sequence-trial'):self._ship_voice_chain_submitted(spoken_ids)\n                        if ok and terminal:")
    inject("            self.log('CHAIN PREVIEW ONLY: Test mode; no game inputs sent.');return",
           "            self.log('CHAIN PREVIEW ONLY: Test mode; no game inputs sent.')\n            self._ship_voice_chain_submitted(tuple((cid,'repeat_start' if kind=='repeat_start' else 'repeat_stop' if kind=='repeat_stop' else 'hold_start' if kind=='hold_start' else 'action',alias) for kind,cid,alias in plan if kind in ('action','confirm','repeat_start','repeat_stop','hold_start')),True)\n            return")
    inject("                if tag == 'heard':\n                    try:self._heard(*value)",
           "                if tag == 'heard':\n                    if getattr(self,'_qa_speaking',False):continue\n                    try:self._heard(*value)")
    inject("if self.repeats.stop(cmd_id):\n            self.log", "if self.repeats.stop(cmd_id):\n            self.events.put(('ship_voice_submitted',(cmd_id,'repeat_stop','')))\n            self.log")
    inject("                elif tag == 'fast_wake':\n                    self._fast_wake_hit(value)", "                elif tag == 'fast_wake':\n                    if not getattr(self,'_qa_speaking',False):self._fast_wake_hit(value)")
    inject("    def _start_repeat(self, cmd_id):", "    def _start_repeat(self, cmd_id, ship_chain=None):")
    inject("    def _start_hold(self,cid):", "    def _start_hold(self,cid,ship_chain=None):")
    inject("self.events.put(('ship_voice_submitted',(cid,'repeat_start','')))", "self.events.put(('ship_voice_submitted',(cid,'repeat_start','')) if ship_chain is None else ('ship_voice_terminal_chain',(ship_chain[0],ship_chain[1]+((cid,'repeat_start',''),))))")
    inject("self.events.put(('ship_voice_submitted',cid))\n            else:self.log('HOLD BLOCKED:", "self.events.put(('ship_voice_submitted',(cid,'hold_start','')) if ship_chain is None else ('ship_voice_terminal_chain',(ship_chain[0],ship_chain[1]+((cid,'hold_start',''),))))\n            else:self.log('HOLD BLOCKED:")
    inject("def finish_terminal(g=generation,t=terminal):", "def finish_terminal(g=generation,t=terminal,spoken=spoken_ids):")
    inject("if kind=='repeat_start':self._start_repeat(cid)\n                                elif kind=='hold_start':self._start_hold(cid)", "if kind=='repeat_start':self._start_repeat(cid,ship_chain=(g,spoken))\n                                elif kind=='hold_start':self._start_hold(cid,ship_chain=(g,spoken))")
    inject("                elif tag == 'chain_collecting':", "                elif tag == 'ship_voice_terminal_chain':\n                    generation,spoken_ids=value\n                    if generation==self.chain_generation and not self.listener.stop_event.is_set():self._ship_voice_chain_submitted(spoken_ids)\n                elif tag == 'chain_collecting':")
    inject("        terminal=None\n        try:", "        terminal=None\n        stopped_for_voice=set()\n        try:")
    inject("                stopped=self.repeats.stop(cid)\n                self.events", "                stopped=self.repeats.stop(cid)\n                if stopped:stopped_for_voice.add(cid)\n                self.events")
    inject("tuple((cid,'action',alias) for kind,cid,alias in plan if kind in ('action','confirm')))))", "tuple((cid,'repeat_stop' if kind=='repeat_stop' else 'action',alias) for kind,cid,alias in plan if kind in ('action','confirm') or (kind=='repeat_stop' and cid in stopped_for_voice)))))")
    inject("            if self.holds.stop(result['command']):\n                self.events.put(('command_execution_tone',None))", "            if self.holds.stop(result['command']):\n                self.events.put(('command_execution_tone',None))\n                self.events.put(('ship_voice_submitted',(result['command'],'hold_stop','')))")
    # Load an in-memory QA-only Whisper capture gate. Keep native file and runtime paths unchanged.
    wp=SOURCE/'whisper_preview.py'
    ws=wp.read_text(encoding='utf-8-sig')
    old="samples.put_nowait(bytes(indata))"
    assert ws.count(old)==1
    ws=ws.replace(old,"samples.put_nowait(bytes(len(indata)) if getattr(listener,'ship_audio_gate',False) else bytes(indata))",1)
    old="        listener.events.put((tag,value))"
    assert ws.count(old)==1
    ws=ws.replace(old,"        if getattr(listener,'ship_audio_gate',False) and tag in ('heard','fast_wake','wake_rejected'):return\n        listener.events.put((tag,value))",1)
    wm=types.ModuleType('whisper_preview');wm.__file__=str(wp)
    sys.modules['whisper_preview']=wm
    exec(compile(ws,str(wp),'exec'),wm.__dict__)
    inject("        kind = result.get('kind')\n        if whisper_live", "        kind = result.get('kind')\n        if kind == 'navigation':\n            self._show_wake_result('NAVIGATION COMMAND')\n            return\n        if whisper_live")
    mod=types.ModuleType('nexus_voice_impl')
    mod.__file__=str(path); sys.modules[mod.__name__]=mod
    exec(compile(source,str(path),'exec'),mod.__dict__)
    import serenity_modern_ui as ui
    if sound is not None: ui.play_ui_sound=sound
    ui.install_ui(mod.SerenityApp,mod)
    from ship_voice_ui import install
    install(mod.SerenityApp,mod)
    from navigation_live import install as install_navigation
    install_navigation(mod.SerenityApp)
    frame=mod.SerenityApp(parent)
    frame.pack(fill='both',expand=True)
    return frame

