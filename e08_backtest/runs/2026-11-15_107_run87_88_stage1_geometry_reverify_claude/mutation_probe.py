"""Run 107 probe: do Run 87 stage-1 measures use any bar after the point where they are known?

Signal-anchored mutation check (sample set = snapshot used for the exact repro, snap87/samples_0012).
Plain truncation cannot be used: stage1() scans only to n-3, so a series cut at conf never finds its end.
Instead every bar after the cut is rescaled by a random factor (0.85-1.15); length stays the same.
- positives: cut = J (ZPJ judgment bar), recompute sample_stage1(E1);
- controls: up to N_BG random crosses from the same combos, cut = conf, recompute stage1(E1).
Every field must be identical to the full-series value.
Deliberate-bug control: the same comparison for a planted measure that reads vf[conf+1]; it must differ.
Output: mutation_probe.json
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
N_BG = int(sys.argv[1]) if len(sys.argv) > 1 else 400

p = HERE / "run87_copy.py"
assert hashlib.sha256(p.read_bytes()).hexdigest()[:12] == "c1a9ef2dd6ce"
spec = importlib.util.spec_from_file_location("r87copy", p)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
SNAP = HERE / "snap87" / "samples_0012"

FIELDS = m.MEASURES + ["tc", "te", "conf", "base", "base_er", "base_netz", "base_ncross"]
POS_FIELDS = FIELDS + ["A4_type", "A4_d", "g_at_J_pos", "J"]
_RAW: dict = {}


def raw_bars(cid, tf):
    if (cid, tf) not in _RAW:
        res = m.data_adapter.bars(ROOT, cid.replace("tianqin:", ""), tf, limit=0, contract_id=cid, copy_result=False)
        _RAW[(cid, tf)] = m._filter_bars(list(res.get("bars") or []), tf)
    return _RAW[(cid, tf)]


def mutate(bars, cut, seed):
    """bars[:cut+1] untouched; every later bar scaled by its own random factor in [0.85, 1.15]."""
    rg = np.random.default_rng(seed)
    out = list(bars[: cut + 1])
    for b in bars[cut + 1:]:
        k = float(rg.uniform(0.85, 1.15))
        nb = dict(b)
        for key in ("open", "high", "low", "close"):
            assert key in nb, list(nb)
            nb[key] = float(nb[key]) * k
        out.append(nb)
    return out


def same(a, b):
    if isinstance(a, float) and isinstance(b, float):
        return (math.isnan(a) and math.isnan(b)) or a == b
    return a == b


def planted(pv, st):
    c = st["conf"]
    return float(pv.vf[c + 1]) if c + 1 < pv.n else float("nan")


pos_raw = []
for fp in sorted(SNAP.glob("S-*.json")):
    d = json.loads(fp.read_text(encoding="utf-8"))
    if d.get("deleted") or d.get("main_judgment_time") is None or d.get("direction") not in ("long", "short"):
        continue
    segs = d.get("ma_segments") or []
    fp_ = [int(x["period"]) for x in segs if x.get("semantic_role") == "pullback_end_evidence"]
    sp_ = [int(x["period"]) for x in segs if x.get("semantic_role") == "trend_context"]
    if not fp_ or not sp_ or min(sp_) <= max(fp_):
        continue
    pos_raw.append({"id": f"STR-V2-0012/{d['id']}", "cid": d["contract_id"], "tf_raw": d["timeframe"],
                    "tf": m.native_tf(d["timeframe"]), "side": 1 if d["direction"] == "long" else -1,
                    "jt": int(d["main_judgment_time"]), "f": max(fp_), "s": min(sp_)})

per: dict = {}
for q in pos_raw:
    per.setdefault((q["cid"], q["tf"]), set()).update({q["f"], q["s"]})

res = {"positives": {"checked": 0, "field_comparisons": 0, "mismatches": [], "planted_differs": 0, "planted_checked": 0},
       "controls": {"checked": 0, "field_comparisons": 0, "mismatches": [], "planted_differs": 0, "planted_checked": 0}}
rng = np.random.default_rng(107)
combos = {}
for q in pos_raw:
    ser = m.load_series(q["cid"], q["tf"], per[(q["cid"], q["tf"])])
    if ser is None:
        continue
    J = m.find_bar(ser, q["jt"], exact=(q["tf_raw"] == q["tf"]))
    if J is None:
        continue
    pv = m.PairView(ser, q["f"], q["s"], q["side"])
    st, why = m.sample_stage1(pv, J, "E1")
    if st is None:
        continue
    combos.setdefault((q["cid"], q["tf"], q["f"], q["s"], q["side"]), []).append(J)
    bars = raw_bars(q["cid"], q["tf"])
    assert len(bars) == ser["n"]
    tser = m.build_series(mutate(bars, J, J), per[(q["cid"], q["tf"])])
    tpv = m.PairView(tser, q["f"], q["s"], q["side"])
    st2, why2 = m.sample_stage1(tpv, J, "E1")
    R = res["positives"]
    R["checked"] += 1
    if st2 is None:
        R["mismatches"].append({"id": q["id"], "why": why2})
        continue
    for k in POS_FIELDS:
        R["field_comparisons"] += 1
        if not same(st.get(k), st2.get(k)):
            R["mismatches"].append({"id": q["id"], "field": k, "full": st.get(k), "trunc": st2.get(k)})
    # planted bug: truncate at conf, compare vf[conf+1]-based measure
    c = st["conf"]
    if c + 1 < ser["n"]:
        cser = m.build_series(mutate(bars, c, c), per[(q["cid"], q["tf"])])
        cpv = m.PairView(cser, q["f"], q["s"], q["side"])
        R["planted_checked"] += 1
        if not same(planted(pv, st), planted(cpv, st)):
            R["planted_differs"] += 1
print("positives", res["positives"]["checked"], len(res["positives"]["mismatches"]), flush=True)

# controls: random crosses from the same combos
pool = []
for combo in sorted(combos, key=str):
    cid, tf, f, s, side = combo
    ser = m.load_series(cid, tf, {f, s})
    pv = m.PairView(ser, f, s, side)
    for tc in pv.crosses():
        pool.append((combo, int(tc)))
pick = rng.choice(len(pool), min(N_BG, len(pool)), replace=False)
for i in sorted(pick):
    combo, tc = pool[i]
    cid, tf, f, s, side = combo
    ser = m.load_series(cid, tf, {f, s})
    pv = m.PairView(ser, f, s, side)
    st, why = pv.stage1(tc, "E1")
    if st is None:
        continue
    bars = raw_bars(cid, tf)
    c = st["conf"]
    tser = m.build_series(mutate(bars, c, c + 1), per.get((cid, tf), {f, s}) | {f, s})
    tpv = m.PairView(tser, f, s, side)
    st2, why2 = tpv.stage1(tc, "E1")
    R = res["controls"]
    R["checked"] += 1
    if st2 is None:
        R["mismatches"].append({"combo": str(combo), "tc": tc, "why": why2})
        continue
    for k in FIELDS:
        R["field_comparisons"] += 1
        if not same(st.get(k), st2.get(k)):
            R["mismatches"].append({"combo": str(combo), "tc": tc, "field": k, "full": st.get(k), "trunc": st2.get(k)})
    if c + 1 < ser["n"]:
        R["planted_checked"] += 1
        if not same(planted(pv, st), planted(tpv, st)):
            R["planted_differs"] += 1
print("controls", res["controls"]["checked"], len(res["controls"]["mismatches"]), flush=True)
for k in res:
    res[k]["n_mismatches"] = len(res[k]["mismatches"])
    res[k]["mismatches"] = res[k]["mismatches"][:50]
(HERE / "mutation_probe.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print(json.dumps({k: {kk: v for kk, v in r.items() if kk != "mismatches"} for k, r in res.items()}))
