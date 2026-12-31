"""Build from separately authorized normalized mission JSON, not a scraped dump."""
import argparse, json, shutil
from pathlib import Path
root = Path(__file__).resolve().parent
p = argparse.ArgumentParser()
p.add_argument("--catalog", type=Path, required=True)
p.add_argument("--output", type=Path, default=root / "dist")
a = p.parse_args()
data = json.loads(a.catalog.read_text(encoding="utf-8"))
if not isinstance(data, list): p.error("Catalog must be a JSON array")
for i, row in enumerate(data):
    if not isinstance(row, dict) or not all(isinstance(row.get(x), str) for x in ("id","name","meta","rank")) or not isinstance(row.get("groups"), list):
        p.error(f"Invalid mission record {i}")
    for group in row["groups"]:
        if not isinstance(group, dict) or not isinstance(group.get("rewards"), list): p.error(f"Invalid reward group in row {i}")
        for reward in group["rewards"]:
            if not isinstance(reward, dict) or not all(isinstance(reward.get(x),str) for x in ("id","name")): p.error(f"Invalid reward in row {i}")
a.output.mkdir(parents=True, exist_ok=True)
shutil.copytree(root / "site", a.output, dirs_exist_ok=True)
(a.output / "data-payouts-v13.js").write_text("globalThis.MISSIONS=" + json.dumps(data, ensure_ascii=True, separators=(",",":")) + ";\n", encoding="utf-8")
print(f"Built {len(data)} normalized records")
