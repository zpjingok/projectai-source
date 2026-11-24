"""Run 107: reproduce Run 87 / Run 88 with ZPJ's sample sets as they were when each run ran.

usage: repro.py <87|88> <snapshot UTC | now> <out subdir>

Both runs pin the market-data cutoff (2026-11-11 15:00) but read the live sample folders (STR-V2-0012,
and for Run 87 also STR-V2-0015). Each sample is rebuilt from `samples/revisions/` = latest revision with
updated_at <= snapshot (read-only use of ZPJ's files) into <out>/samples_0012/ and <out>/samples_0015/,
then the byte-identical copy (run87_copy.py / run88_copy.py) is pointed at them with RUN_DIR
patched to <out>. Run 88 imports Run 87's original run.py by path (sha c1a9ef2dd6ce, same bytes as the copy).
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
which, snap, out_sub = sys.argv[1:4]
out = HERE / out_sub
(out / "figs").mkdir(parents=True, exist_ok=True)


def build(study_glob: str, dest: Path) -> Path:
    base = next((ROOT / "strategy-research-v2").glob(study_glob)) / "系统记录" / "samples"
    if snap == "now":
        return base
    dest.mkdir(exist_ok=True)
    for old in dest.glob("S-*.json"):
        old.unlink()
    best: dict[str, tuple[str, Path]] = {}
    for f in sorted((base / "revisions").glob("S-*.r*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        u = str(d.get("updated_at") or "")
        sid = f.name.split(".")[0]
        if u and u <= snap and (sid not in best or u >= best[sid][0]):
            best[sid] = (u, f)
    for sid, (_, f) in best.items():
        (dest / f"{sid}.json").write_bytes(f.read_bytes())
    print(study_glob, "snapshot", len(best), flush=True)
    return dest


s12 = build("STR-V2-0012_*", out / "samples_0012")
s15 = build("STR-V2-0015_*", out / "samples_0015")

if which == "87":
    p = HERE / "run87_copy.py"
    assert hashlib.sha256(p.read_bytes()).hexdigest()[:12] == "c1a9ef2dd6ce"
    spec = importlib.util.spec_from_file_location("r87copy", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.SAMPLES_0012_DIR, m.SAMPLES_0015_DIR, m.RUN_DIR = s12, s15, out
    m.main()
else:
    p = HERE / "run88_copy.py"
    assert hashlib.sha256(p.read_bytes()).hexdigest()[:12] == "e7f78f14b70e"
    assert hashlib.sha256(Path(
        ROOT / "e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity/run.py").read_bytes()).hexdigest()[:12] == "c1a9ef2dd6ce"
    spec = importlib.util.spec_from_file_location("r88copy", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.r87.SAMPLES_0012_DIR, m.r87.SAMPLES_0015_DIR = s12, s15
    m.RUN_DIR = out
    m.main()
