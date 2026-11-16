"""Run 106 wrapper: run the byte-identical copy of a Run 99 script with a chosen recognizer version and
(optionally) the sample set as it was at a given UTC time.

usage: run_variant.py <script: self_check|calib> <recognizer file> <out subdir> <snapshot UTC or 'now'>

- Pre-imports `s_kbar_recognizers_v2` from <recognizer file> so the script's own import picks that version.
- 'now' = read ZPJ's sample folders as they are; otherwise each STR-V2-0010 / 0013 sample is taken from
  samples/revisions/ = latest revision with updated_at <= snapshot (read-only).
- Outputs go to <out subdir> (script's OUT is patched); nothing is written outside this run folder.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
script, rec_file, out_sub, snap = sys.argv[1:5]
out = HERE / out_sub
out.mkdir(exist_ok=True)
shutil.copy2(HERE / rec_file, out / "s_kbar_recognizers_v2.py")  # the script hashes OUT/s_kbar_recognizers_v2.py

spec = importlib.util.spec_from_file_location("s_kbar_recognizers_v2", out / "s_kbar_recognizers_v2.py")
rec = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rec)
sys.modules["s_kbar_recognizers_v2"] = rec
print("recognizer", rec_file, hashlib.sha256((out / "s_kbar_recognizers_v2.py").read_bytes()).hexdigest()[:12], flush=True)

sc = importlib.util.spec_from_file_location("run99_self_check", HERE / "run99_self_check.py")
m = importlib.util.module_from_spec(sc)
sys.modules["run99_self_check"] = m
sc.loader.exec_module(m)
assert sys.modules["s_kbar_recognizers_v2"] is rec

if snap != "now":
    orig_load_chart, underlying = m.load_chart, m.underlying

    def load_study_samples(strategy_id: str, candle_key: str):
        folder = next((ROOT / "strategy-research-v2").glob(strategy_id + "_*"))
        idx = json.loads((folder / "系统记录" / "samples" / "current-index.json").read_text())
        best = {}
        for f in sorted((folder / "系统记录" / "samples" / "revisions").glob("S-*.r*.json")):
            d = json.loads(f.read_text())
            u = str(d.get("updated_at") or "")
            sid = f.name.split(".")[0]
            if u and u <= snap and (sid not in best or u >= best[sid][0]):
                best[sid] = (u, d)
        order = [r["sample_path"].split("/")[-1].split(".")[0] for r in idx["samples"]]
        order += sorted(set(best) - set(order))
        cache, out_rows = {}, []
        for sid in order:
            if sid not in best:
                continue
            s = best[sid][1]
            if s.get("deleted"):
                continue
            ch = orig_load_chart(s, cache)
            box = s[candle_key]
            a = int(np.searchsorted(ch["t"], box["start_time"]))
            e = int(np.searchsorted(ch["t"], box["end_time"]))
            tags = list((s.get("research_meta") or {}).get("groups") or [])
            out_rows.append({
                "full_id": f"{strategy_id}/{s['id']}", "id": s["id"], "revision": s.get("revision", 1),
                "contract": s["contract_id"], "tf": s["timeframe"], "direction": s["direction"],
                "d": 1 if s["direction"] == "long" else -1, "underlying": underlying(s["contract_id"]),
                "chart_path": s["snapshot_path"], "chart_sha": ch["sha"], "a": a, "e": e, "n": e - a + 1,
                "start": int(ch["t"][a]), "end": int(ch["t"][e]), "tags": tags,
                **{k: v for k, v in _extra(s, ch, a, e).items()},
            })
        print(strategy_id, "snapshot samples", len(out_rows), flush=True)
        return out_rows, cache

    # the original loader (run99_self_check.py 102-136) adds exactly these two fields after "tags"
    import inspect
    src = inspect.getsource(m.load_study_samples)
    assert '"note": s.get("note") or "",\n            "_ch": ch,\n        })' in src, src

    def _extra(s, ch, a, e):
        return {"note": s.get("note") or "", "_ch": ch}

    m.load_study_samples = load_study_samples

if script == "self_check":
    m.OUT = out
    m.main()
elif script == "calib":
    shutil.copy2(HERE / "s_kbar_recognizers_v2_round1_frozen.py", out / "s_kbar_recognizers_v2_round1_frozen.py")
    shutil.copy2(HERE / "s_kbar_recognizers_v2_round2_frozen.py", out / "s_kbar_recognizers_v2_round2_frozen.py")
    shutil.copy2(HERE / "s_kbar_recognizers_v2_final_frozen.py", out / "s_kbar_recognizers_v2_final_frozen.py")
    for fn in ("kbar_strend_round1_key.json", "kbar_strend_round1_labels.json", "kbar_strend_round2_key.json", "kbar_strend_round2_labels.json"):
        shutil.copy2(HERE / fn, out / fn)
    cs = importlib.util.spec_from_file_location("run99_round1_calibration", HERE / "run99_round1_calibration.py")
    c = importlib.util.module_from_spec(cs)
    cs.loader.exec_module(c)
    assert sys.modules["s_kbar_recognizers_v2"] is rec, sys.modules["s_kbar_recognizers_v2"]
    if snap != "now":
        c.load_study_samples = m.load_study_samples
    c.OUT = out
    c.main()
