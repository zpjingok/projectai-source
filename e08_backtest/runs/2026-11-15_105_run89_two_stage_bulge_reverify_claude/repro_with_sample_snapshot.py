"""Run 105: reproduce Run 89 with the STR-V2-0012 sample set as it was when Run 89 ran.

Run 89 pins the market-data cutoff but reads the live sample folder; since then ZPJ added 8 samples,
deleted 2 and a bulk rewrite touched ~330 files (11-12 ~16:00 UTC). This rebuilds each sample from
`samples/revisions/` = latest revision with updated_at <= SNAPSHOT_UTC, writes copies to
./samples_snapshot/ (read-only use of ZPJ's files), points the byte-identical copy `run89_copy.py`
at it, and writes outputs to ./repro_snapshot/.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SAMPLES = ROOT / "strategy-research-v2" / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume" / "系统记录" / "samples"
SNAPSHOT_UTC = sys.argv[1] if len(sys.argv) > 1 else "2026-11-12T09:56:59"  # Run 89 results.json mtime 01:56 PST

snap = HERE / "samples_snapshot"
snap.mkdir(exist_ok=True)
for old in snap.glob("S-*.json"):
    old.unlink()
best: dict[str, tuple[str, Path]] = {}
for f in sorted((SAMPLES / "revisions").glob("S-*.r*.json")):
    d = json.loads(f.read_text(encoding="utf-8"))
    sid = f.name.split(".")[0]
    u = str(d.get("updated_at") or "")
    if u and u <= SNAPSHOT_UTC and (sid not in best or u >= best[sid][0]):
        best[sid] = (u, f)
for sid, (_, f) in best.items():
    (snap / f"{sid}.json").write_bytes(f.read_bytes())
print("snapshot samples:", len(best), "deleted in snapshot:",
      sum(1 for _, f in best.values() if json.loads(f.read_text(encoding="utf-8")).get("deleted")))

spec = importlib.util.spec_from_file_location("r89copy", HERE / "run89_copy.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
m.r87.SAMPLES_0012_DIR = snap
out = HERE / "repro_snapshot"
out.mkdir(exist_ok=True)
m.RUN_DIR = out
m.main()
