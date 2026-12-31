import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"source"/"app"))
import flightdeck_setup_v60 as f
class StartupTests(unittest.TestCase):
    def test_first_run_and_saved_opt_out(self):
        with tempfile.TemporaryDirectory() as d:
            s=f.Setup(d,Path(d)/"bridge.py")
            self.assertEqual(f.resume_home_connection(s),("flightdeck-repair-consent",False))
            s.save(False,False)
            self.assertIsNone(f.resume_home_connection(s))
    def test_remote_preference_is_not_reconfigured(self):
        class Existing:
            def remote_enabled(self):return True
            def start(self,allow):return ("existing",allow)
        self.assertEqual(f.resume_home_connection(Existing()),("existing",False))
