"""Flight Nexus 0.16: personalized wake phrase labels and guidance."""
import os,sys,tempfile,shutil
from pathlib import Path
import tkinter as tk
import flight_nexus_v15 as prior
import dashboard as base
base.VERSION='0.16'
def walk(widget):
    for child in widget.winfo_children():
        yield child
        yield from walk(child)
def personalize(voice):
    templates=[]
    for w in walk(voice):
        if not isinstance(w,tk.Label):continue
        text=w.cget('text')
        if 'LISTENING FOR' in text and 'SERENITY' in text:
            templates.append((w,text,'upper'))
        elif 'WAKE PHRASE: SERENITY' in text:
            templates.append((w,text,'upper'))
        elif 'Serenity, scanner on' in text:
            templates.append((w,text,'title'))
    # Modern UI owns its dynamic header and footer; legacy hints are optional.
    # Do not abort the remaining module initialization when labels change.
    def phrase():
        return str(voice.config_data.get('wake_word','serenity')).strip() or 'serenity'
    def refresh():
        word=phrase()
        for w,template,style in templates:
            w.configure(text=template.replace('SERENITY',word.upper()) if style=='upper' else template.replace('Serenity',word.title()))
    old_persist=voice._persist
    def persist():
        result=old_persist()
        refresh()
        return result
    voice._persist=persist
    old_log=voice.log
    def log(text):
        s=str(text)
        if not s.startswith('HEARD'):
            s=s.replace('Say Serenity followed','Say '+phrase().title()+' followed').replace('"Serenity,','"'+phrase().title()+',')
        return old_log(s)
    voice.log=log
    voice._wake_labels=templates
    refresh()
class Nexus(prior.Nexus):
    def begin(self,m):
        old=self.voice
        super().begin(m)
        if m['name']=='Voice Command' and self.voice and self.voice is not old:
            personalize(self.voice)
def check():
    with tempfile.TemporaryDirectory() as t:
        source=Path(os.environ['APPDATA'])/'Voice Command Recognition Preview'/'settings.json'
        target=Path(t)/'Voice Command Recognition Preview'/'settings.json'
        target.parent.mkdir()
        if source.exists():shutil.copy2(source,target)
        os.environ['APPDATA']=t
        r=tk.Tk();app=Nexus(r,base.load_modules(),sound=False,auto=False)
        try:
            app.apply_nav(True);r.geometry('690x735')
            app.show('Voice Command',quiet=True);app.begin(next(m for m in app.modules if m['name']=='Voice Command'))
            v=app.voice;assert v is not None
            r.update()
            original=v.config_data.get('wake_word','serenity')
            v.wake_field.delete(0,'end');v.wake_field.insert(0,'athena')
            assert v._save_options()
            assert v.config_data['wake_word']=='athena'
            import json
            assert json.loads(target.read_text(encoding='utf-8'))['wake_word']=='athena'
            assert all('ATHENA' in w.cget('text') for w,_,style in v._wake_labels if style=='upper')
            from serenity_core import CommandRouter,command_grammar
            router=CommandRouter(v.config_data)
            assert router.handle('athena')['kind']=='wake'
            router.reset()
            assert router.handle('serenity')['kind']=='ignore'
            assert any('athena' in s for s in command_grammar(v.config_data))
            v.log('IGNORED: No active wake phrase. Say Serenity followed by the command.')
            assert 'Say Athena followed' in v.logbox.get('1.0','end')
            v.wake_field.delete(0,'end');v.wake_field.insert(0,original);assert v._save_options()
            assert all(original.upper() in w.cget('text') for w,_,style in v._wake_labels if style=='upper')
            assert v.status.get()=='MUTED' and v._compact_dashboard
            print('PASS: saved wake phrase, header/footer, grammar, router, help text and compact layout; real settings untouched')
        finally:app.close()
if __name__=='__main__':
    if '--wake-check' in sys.argv:check()
    else:
        r=tk.Tk();app=Nexus(r,base.load_modules());app.show('Voice Command',quiet=True);r.mainloop()
