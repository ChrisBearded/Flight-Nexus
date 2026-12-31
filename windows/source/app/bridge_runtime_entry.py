"""Run only the bundled Flight Deck bridge with this release's dependencies."""
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parent.parent
BRIDGE = ROOT / "android-secure-test" / "secure_bridge_manual_v60.py"
if not BRIDGE.is_file():
    raise SystemExit("Flight Deck bridge is missing from this installation.")
# -I isolates Python from user/environment import paths. Add only the bundled
# release dependencies, after the interpreter's standard library.
sys.path.extend(str(p) for p in (
    BRIDGE.parent,
    ROOT / "runtime" / "Lib" / "site-packages",
    ROOT / "companion-deps",
))
sys.argv[0] = str(BRIDGE)
runpy.run_path(str(BRIDGE), run_name="__main__")

