import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import causal_and_samples as cs
import numpy as np
from reverify_run116 import H25_FIVE_PAIRS, compute_h25_cluster_stop, r116
# monkeypatch: capture per-sample context by re-running samples_check internals
orig = cs.gate_s2_e4
log = []
def gate_dbg(var, j, side, ch, m, sd, kser):
    if var == "S2":
        atr_j = max(float(ch["atr_eff"][j]), 1e-9)
        body = side*float(ch["c"][j]-ch["o"][j])/atr_j
        rng_atr = float(ch["h"][j]-ch["l"][j])/atr_j
        d10 = abs(float(ch["c"][j]-ch["ma"][10][j]))/atr_j
        m6 = cs.m6f(kser, j, side)
        raw = [f"{p[0]}/{p[1]}" for p in H25_FIVE_PAIRS if sd[p]["fire_strong"][j] or sd[p]["fire_shallow"][j]]
        st = ""
        if raw:
            p = next(p for p in H25_FIVE_PAIRS if sd[p]["fire_strong"][j] or sd[p]["fire_shallow"][j])
            pk = int(sd[p]["pk_idx"][j]); s = compute_h25_cluster_stop(ch, p[0], p[1], side, pk if pk>=0 else j-5, j)
            st = s["dist_box_atr"]
        log.append(dict(j=j, raw=raw, mask_strong=bool(m["strong"][j]), mask_shallow=bool(m["shallow"][j]), body=round(body,2), m6=m6, rng=round(rng_atr,2), d10=round(d10,2), stop_box_atr=st))
    return orig(var, j, side, ch, m, sd, kser)
cs.gate_s2_e4 = gate_dbg
import builtins
_p = builtins.print
def pr(*a, **k):
    if a and isinstance(a[0], dict) and "sample" in a[0]:
        _p(a[0]["sample"], a[0]["tf"], "S2=", a[0]["S2"])
        for r in log:
            if r["raw"]: _p("   ", r)
        log.clear()
builtins.print = pr
cs.samples_check()
