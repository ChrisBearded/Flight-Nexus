import importlib.util, json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
SOURCE=HERE.parent/"source"/"app"
spec=importlib.util.spec_from_file_location("bridge_runtime",SOURCE/"bridge_runtime.py")
runtime=importlib.util.module_from_spec(spec);spec.loader.exec_module(runtime)
sys.modules["bridge_runtime"]=runtime
spec=importlib.util.spec_from_file_location("setup_test",SOURCE/"flightdeck_setup_v60.py")
setup=importlib.util.module_from_spec(spec);spec.loader.exec_module(setup)

def fake_core(root):
    (root/"Lib").mkdir(parents=True)
    (root/"DLLs").mkdir()
    (root/"python.exe").write_bytes(b"exe")
    (root/"python314.dll").write_bytes(b"dll")
    (root/"Lib"/"os.py").write_bytes(b"stdlib")
    (root/"Lib"/"site-packages").mkdir()
    (root/"Lib"/"site-packages"/"not-core.py").write_bytes(b"release only")

class BridgeTests(unittest.TestCase):
    def test_two_versions_and_tamper(self):
        with tempfile.TemporaryDirectory(dir=HERE) as d:
            d=Path(d);a=d/"a";b=d/"b";fake_core(a);fake_core(b)
            (b/"Lib"/"site-packages"/"not-core.py").write_bytes(b"new release")
            stable=d/"stable"
            x=runtime.prepare_bridge_runtime(a/"python.exe",stable)
            y=runtime.prepare_bridge_runtime(b/"python.exe",stable)
            self.assertEqual(x,y)
            self.assertFalse((x.parent/"Lib"/"site-packages").exists())
            (b/"Lib"/"os.py").write_bytes(b"new core")
            z=runtime.prepare_bridge_runtime(b/"python.exe",stable)
            self.assertNotEqual(x,z)
            for injected in ("__pycache__", "site-packages"):
                extra=x.parent/"Lib"/injected
                extra.mkdir()
                (extra/"injected.pth").write_bytes(b"untrusted")
                with self.assertRaisesRegex(ValueError,"verification"):
                    runtime.prepare_bridge_runtime(a/"python.exe",stable)
                (extra/"injected.pth").unlink();extra.rmdir()
            (x.parent/"Lib"/"os.py").write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError,"verification"):
                runtime.prepare_bridge_runtime(a/"python.exe",stable)
    def test_same_firewall_identity_through_setup(self):
        with tempfile.TemporaryDirectory(dir=HERE) as d:
            d=Path(d);stable=d/"stable";home=setup.Home(1,"Wi-Fi","192.168.1.4",24,"Private")
            seen=[];spawns=[]
            class Child:
                def poll(self):return None
            for version in ("first","second"):
                root=d/version;core=root/"runtime";fake_core(core)
                (root/"app").mkdir();(root/"app"/"bridge_runtime_entry.py").write_text("# fixture")
                (root/"android-secure-test").mkdir()
                bridge=root/"android-secure-test"/"secure_bridge_manual_v60.py";bridge.write_text("# fixture")
                def ready(h,p,e):seen.append(e);return True
                def spawn(argv,**kw):spawns.append(argv);return Child()
                s=setup.Setup(d/"profile",bridge,8769,exe=core/"python.exe",
                    detect=lambda:home,ready=ready,busy=lambda _:False,spawn=spawn,
                    runtime_prepare=lambda exe:runtime.prepare_bridge_runtime(exe,stable))
                s.presence=lambda started:(True,0,0);s.save=lambda *a:None
                self.assertIn("ready",s.start(remote=False))
                self.assertEqual(spawns[-1][1:5],["-I","-S","-B","-u"])
                self.assertEqual(spawns[-1][0],str(seen[-1]))
            self.assertEqual(seen[0],seen[1])
            self.assertEqual(setup.rule_name(home,8769,seen[0]),setup.rule_name(home,8769,seen[1]))
            script=setup.firewall_script(home,8769,seen[0])
            self.assertIn("-LocalPort 8769",setup.firewall_script(home,8769,seen[0],True))
            self.assertIn(str(seen[0].resolve()).replace("'","''"),script)
    def test_block_policy_not_bypassed(self):
        home=setup.Home(1,"Wi-Fi","192.168.1.4",24,"Private")
        with patch.object(setup,"ps",return_value="BLOCKED"):
            with self.assertRaisesRegex(ValueError,"block rule"):
                setup.firewall_ready(home,8769,Path(sys.executable))
if __name__=="__main__":unittest.main(verbosity=2)
