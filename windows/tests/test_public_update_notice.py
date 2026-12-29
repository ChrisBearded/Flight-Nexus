import ast
import pathlib
import types
import unittest
from public_update_notice import UpdateController, VerifiedRelease, version
from public_update_card import attach_update_notice

V = VerifiedRelease("v0.28.0", "a"*64, 1024)
W = VerifiedRelease("v0.29.0", "b"*64, 2048)

class Scheduler:
    def __init__(self):
        self.jobs = {}
        self.i = 0
    def after(self, ms, fn):
        self.i += 1; self.jobs[self.i] = (ms, fn); return self.i
    def after_cancel(self, ident):
        self.jobs.pop(ident, None)
    def run(self, ident):
        _,fn=self.jobs.pop(ident); fn()

class Fixture:
    def __init__(self):
        self.scheduler = Scheduler()
        self.version = "v0.28.0-beta.43"
        self.available = V
        self.calls = []
        self.output = []
        self.work = []
        self.approve = True
        self.fail = False
        self.c = UpdateController(self.scheduler, lambda:self.version, self.check,
                                  self.consent, self.stage,
                                  lambda *x:self.output.append(x),
                                  worker=lambda fn:self.work.append(fn))
        self.c.start()
    def check(self):
        self.calls.append("check")
        if isinstance(self.available,Exception): raise self.available
        return self.available
    def consent(self, release):
        self.calls.append(("consent", release.tag))
        return self.approve
    def stage(self, release):
        self.calls.append(("stage", release.tag))
        if self.fail:raise RuntimeError("private provider error")
        return True
    def poll(self):
        self.scheduler.run(self.c._poll_id)
    def tick(self):
        self.scheduler.run(self.c._check_id)
    def finish(self):
        self.work.pop(0)(); self.poll()
    def discover(self):
        self.tick(); self.finish()

class Tests(unittest.TestCase):
    def test_stable_comparison(self):
        self.assertGreater(version("v0.28.0"),version("0.28.0-beta.43"))
        self.assertLess(version("v0.27.9"),version("0.28.0-beta.43"))
        for invalid in ["v00.28.0","v1.0","v1.0.0+zzz","v1.0.0\n"]:
            with self.assertRaises(ValueError):version(invalid)
    def test_nonblocking(self):
        f=Fixture();f.tick()
        self.assertEqual(f.calls,[])
        self.assertEqual(f.c.busy,"check")
        f.poll(); self.assertEqual(f.calls,[])
        f.finish()
        self.assertEqual(f.c.state,"available")
    def test_later_and_offline(self):
        f=Fixture();f.discover();f.c.later()
        self.assertEqual(f.c.state,"deferred")
        f.available=RuntimeError("private token")
        f.discover()
        self.assertEqual(f.c.state,"deferred")
        f.available=None;f.discover()
        self.assertEqual(f.c.state,"deferred")
        f.available=V;f.discover()
        self.assertEqual(f.c.state,"deferred")
        self.assertNotIn("token",str(f.output))
    def test_update_now_explicit_manual(self):
        f=Fixture();f.discover()
        f.approve=False
        self.assertFalse(f.c.update_now())
        self.assertEqual(f.c.state,"available")
        self.assertEqual(f.work,[])
        f.approve=True
        self.assertTrue(f.c.update_now())
        self.assertEqual(f.c.state,"staging")
        self.assertFalse(f.c.update_now())
        self.assertNotIn(("stage",V.tag),f.calls)
        f.finish()
        self.assertEqual(f.c.state,"staged")
        self.assertFalse(f.c.update_now())
        f.version=V.tag;f.poll()
        self.assertEqual(f.c.state,"hidden")
        self.assertIsNone(f.c.release)
    def test_staging_error_retry(self):
        f=Fixture();f.discover();f.fail=True;f.c.update_now();f.finish()
        self.assertEqual(f.c.state,"error")
        self.assertNotIn("private provider error",str(f.output))
        f.fail=False;f.c.update_now();f.finish()
        self.assertEqual(f.c.state,"staged")
    def test_metadata_defense_and_downgrade(self):
        f=Fixture()
        for r in [VerifiedRelease("v0.28.0-beta.44","a"*64,10),
                  VerifiedRelease("v0.28.0","a"*64,10,channel="owner"),
                  VerifiedRelease("v0.28.0","xxx",10),
                  VerifiedRelease("v0.27.0","a"*64,10),
                  VerifiedRelease("v0.29.0","a"*64,10,platform="android")]:
            f.available=r;f.discover();self.assertEqual(f.c.state,"hidden")
        f.available=V;f.discover();f.c.later()
        f.available=W;f.discover()
        self.assertEqual(f.c.state,"available")
        self.assertEqual(f.c.release,W)
        f.available=V;f.discover()
        self.assertEqual(f.c.release,W)
    def test_shutdown(self):
        f=Fixture();f.tick();f.c.stop()
        self.assertEqual(f.scheduler.jobs,{})
        f.work.pop(0)()
        self.assertEqual(f.output,[])
    def test_stale_modal_consent(self):
        f=Fixture();f.discover()
        def consent(_):
            f.available=W;f.discover();return True
        f.c.consent=consent
        self.assertFalse(f.c.update_now())
        self.assertEqual(f.c.release,W)
        self.assertEqual(f.c.state,"available")
        self.assertEqual(f.work,[])

class TkSidebar(unittest.TestCase):
    def test_actual_beta43_nav_methods_with_isolated_widgets(self):
        import tkinter as tk
        source=pathlib.Path(__file__).resolve().parents[1]/"source"/"app"
        # Load function bodies only from frozen Beta43 source. Never import or
        # start Flight Nexus; no game, user data, network, settings, or hardware.
        methods={}
        for file, method in [("flight_nexus_v12.py","apply_nav"),("updates_hotfixes_preview.py","_fit_footer")]:
            tree=ast.parse((source/file).read_text(encoding="utf-8-sig"))
            node=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==method)
            exec(compile(ast.Module(body=[node],type_ignores=[]),str(source/file),"exec"),methods)
        try:
            r=tk.Tk()
        except tk.TclError as exc:
            self.skipTest("Tk display unavailable: "+str(exc))
        r.withdraw()
        app=types.SimpleNamespace(root=r,nav_compact=False,closing=False)
        app.nav_side=tk.Frame(r,width=225,height=480)
        app.nav_side.pack(side="left")
        app.nav_side.pack_propagate(False)
        app.outer=tk.Frame(r);app.outer.pack(side="right")
        app.nav_toggle=tk.Button(app.nav_side,text="<")
        app.nav_toggle.place(relx=1,rely=.5,anchor="e",width=22,height=56)
        app.nav={}; app.nav_items=[]
        for name,side in [("Settings","bottom"),("Updates & Hotfixes","bottom"),("Overview","top"),("Tools","top")]:
            b=tk.Button(app.nav_side,text=name)
            app.nav[name]=b;app.nav_items.append((b,dict(side=side,fill="x",padx=10,pady=3)))
        app.apply_nav=types.MethodType(methods["apply_nav"],app)
        app._footer_original=[(w,dict(info),w.cget("font"),w.cget("pady")) for w,info in app.nav_items]
        app._footer_short=None
        app._fit_footer=types.MethodType(methods["_fit_footer"],app)
        app.apply_nav(False)
        palette=types.SimpleNamespace(PANEL="#142330",EDGE="#456777",CYAN="#77ffff",TEXT="#ffffff",HOVER="#203e50")
        calls=[]
        try:
            c=attach_update_notice(app,palette,current=lambda:"0.28.0-beta.43",check=lambda:V,
                                   consent=lambda _:(calls.append("consent") or True),
                                   stage=lambda _:(calls.append("stage") or True))
            c.release=V;c._display("available")
            r.update_idletasks()
            self.assertEqual(len(app.nav_items),4)
            panels=[x for x in app.nav_side.pack_slaves() if isinstance(x,tk.Frame)]
            self.assertEqual(len(panels),1)
            panel=panels[0]
            self.assertEqual(panel.pack_info()["side"],"bottom")
            labels=[w.cget("text") for w in panel.winfo_children() if isinstance(w,tk.Label)]
            self.assertIn("Update available",labels)
            buttons=[w for child in panel.winfo_children() if isinstance(child,tk.Frame)
                       for w in child.winfo_children() if isinstance(w,tk.Button)]
            next(w for w in buttons if w.cget("text")=="Later").invoke()
            self.assertEqual(c.state,"deferred")
            self.assertEqual(calls,[])
            app.apply_nav(True)
            self.assertEqual(app.nav_side.pack_slaves(),[])
            self.assertIn("•",app.nav_toggle.cget("text"))
            app.apply_nav(False)
            self.assertIn(panel,app.nav_side.pack_slaves())
            # Force the exact Beta43 short-footer branch, independent of
            # withdrawn window geometry (no visible user-facing window).
            app.nav_side.winfo_height=lambda:480
            app._fit_footer()
            self.assertTrue(app._footer_short)
            self.assertIn(panel,app.nav_side.pack_slaves())
            self.assertNotIn("detail", [str(x) for x in panel.pack_slaves()])
            short_labels=[w.cget("text") for w in panel.pack_slaves() if isinstance(w,tk.Label)]
            self.assertEqual(short_labels,["Update available · 0.28.0"])
            app.nav_side.winfo_height=lambda:800
            app._fit_footer()
            self.assertFalse(app._footer_short)
            self.assertEqual(len([w for w in panel.pack_slaves() if isinstance(w,tk.Label)]),2)
            c.release=None;c._display("hidden")
            self.assertNotIn(panel,app.nav_side.pack_slaves())
            self.assertEqual(len(app.nav_items),4)
            c.stop()
        finally:r.destroy()

if __name__=="__main__":unittest.main()

