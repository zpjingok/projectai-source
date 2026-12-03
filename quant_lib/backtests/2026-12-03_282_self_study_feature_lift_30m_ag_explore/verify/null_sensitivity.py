#!/usr/bin/env python3
"""Sensitivity: run282 null uses an INDEPENDENT circular shift per symbol (destroys cross-symbol label correlation).
Alternative null: one COMMON fractional shift u for all symbols (k_s = u*len_s, approx same calendar shift),
which preserves cross-symbol co-movement. Also: H1 (2025) extreme-decile test with the same common-shift null.
Reuses run282 build_symbol_block (feature+label code already audited/replicated)."""
import sys, json, importlib.util, calendar
from pathlib import Path
import numpy as np
ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research"); sys.path.insert(0, str(ROOT))
RUN = ROOT / "quant_lib/backtests/2026-12-03_282_self_study_feature_lift_30m_ag_explore"
spec = importlib.util.spec_from_file_location("r282", RUN / "run282_feature_lift.py")
r = importlib.util.module_from_spec(spec); spec.loader.exec_module(r)
OUT = Path(__file__).resolve().parent
START = calendar.timegm((2025, 1, 1, 0, 0, 0))
costs = r.load_costs()
nf = 30; NP = 2000
rng = np.random.default_rng(7)
P = {}
for code, _n, _t in r.UNIVERSE_INSTRUMENTS:
    t, o, h, l, c, yrs = r.load_symbol(code); assert t.min() >= START
    ci = costs[code]
    b = r.build_symbol_block(o, h, l, c, yrs, ci["cost_ticks_1t"] * ci["tick"], ci["cost_ticks_2t"] * ci["tick"])
    rows = {}
    for sd, X, L, v in ((1, b["XL"], b["LL"], b["validL"]), (-1, b["XS"], b["LS"], b["validS"])):
        idx = np.where(v)[0]
        rows[sd] = (idx, b["half"][idx], X[idx], L["yA"][idx])
    Xall = np.vstack([rows[s][2] for s in (1, -1)]); hall = np.concatenate([rows[s][1] for s in (1, -1)])
    edges = np.quantile(Xall[hall == 1], np.linspace(0, 1, 11)[1:-1], axis=0)
    P[code] = {}
    for sd in (1, -1):
        idx, hf, X, y = rows[sd]
        dec = np.stack([np.searchsorted(edges[:, f], X[:, f], side="right") for f in range(nf)], 1)
        for hh in (1, 2):
            m = hf == hh
            order = np.argsort(idx[m])
            P[code][(sd, hh)] = (y[m][order], dec[m][order], y[m].mean())


def lift_stats(hh, sel_bins, shifts=None):
    """sel_bins: array (nf,) bin per feature. shifts: dict code->k or None. Returns lift per feature."""
    O = np.zeros(nf); E = np.zeros(nf)
    for code in P:
        for sd in (1, -1):
            y, dec, br = P[code][(sd, hh)]
            yy = y if shifts is None else np.roll(y, shifts[code])
            M = dec == sel_bins[None, :]
            O += yy @ M; E += br * M.sum(0)
    return O / E

# H1 selection (as run282)
l1_lo = lift_stats(1, np.zeros(nf, int)); l1_hi = lift_stats(1, np.full(nf, 9))
sel = np.where(l1_lo > l1_hi, 0, 9)
obs2 = lift_stats(2, sel)
res = {"obs_h2": obs2.round(4).tolist()}
lens2 = {c: min(len(P[c][(1, 2)][0]), len(P[c][(-1, 2)][0])) for c in P}
lens1 = {c: min(len(P[c][(1, 1)][0]), len(P[c][(-1, 1)][0])) for c in P}
nullI = np.zeros((NP, nf)); nullC = np.zeros((NP, nf))
nullC1lo = np.zeros((NP, nf)); nullC1hi = np.zeros((NP, nf))
for p in range(NP):
    kI = {c: int(rng.integers(100, lens2[c] - 100)) for c in P}
    u = rng.uniform(0.05, 0.95)
    kC = {c: int(u * lens2[c]) for c in P}
    kC1 = {c: int(u * lens1[c]) for c in P}
    nullI[p] = lift_stats(2, sel, kI); nullC[p] = lift_stats(2, sel, kC)
    nullC1lo[p] = lift_stats(1, np.zeros(nf, int), kC1); nullC1hi[p] = lift_stats(1, np.full(nf, 9), kC1)


def bh(p, q=0.10):
    o = np.argsort(p); k = 0
    for i, f in enumerate(o, 1):
        if p[f] <= q * i / len(p): k = i
    ok = np.zeros(len(p), bool); ok[o[:k]] = True; return ok

pI = (1 + (nullI >= obs2).sum(0)) / (1 + NP); pC = (1 + (nullC >= obs2).sum(0)) / (1 + NP)
bhI, bhC = bh(pI), bh(pC)
RJ = json.loads((RUN / "run282_result.json").read_text())
rep = {x["feature"]: x for x in RJ["features"]}
tiers = {}
for f, fn in enumerate(r.FEATURE_30_NAMES):
    ns = rep[fn]["n_sym_lift_gt1_full"]
    tiers[fn] = {"lift_h2": round(obs2[f], 4), "p_indep": round(pI[f], 4), "p_common": round(pC[f], 4), "bh_indep": bool(bhI[f]), "bh_common": bool(bhC[f]),
                 "null95_indep": round(np.percentile(nullI[:, f], 95), 4), "null95_common": round(np.percentile(nullC[:, f], 95), 4),
                 "watch_common": bool(obs2[f] >= 1.1 and bhC[f] and ns >= 10), "p_reported": rep[fn]["p_perm"]}
# H1 two-sided test for extremes
h1_ext = {}
n_sig_h1 = 0
for f, fn in enumerate(r.FEATURE_30_NAMES):
    for nm, obs, nul in (("d1", l1_lo[f], nullC1lo[:, f]), ("d10", l1_hi[f], nullC1hi[:, f])):
        p2 = min(1.0, 2 * min((1 + (nul >= obs).sum()) / (1 + NP), (1 + (nul <= obs).sum()) / (1 + NP)))
        h1_ext[f"{fn}_{nm}"] = (round(obs, 4), round(p2, 4)); n_sig_h1 += int(p2 < 0.05)
res.update({"tiers": tiers, "n_bh_indep": int(bhI.sum()), "n_bh_common": int(bhC.sum()),
            "n_watch_common": sum(v["watch_common"] for v in tiers.values()), "h1_extremes_two_sided": h1_ext,
            "n_h1_extremes_p_lt_0.05_of_60": n_sig_h1})
(OUT / "null_sensitivity_out.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=float))
print("n_bh indep/common:", res["n_bh_indep"], res["n_bh_common"], "watch_common:", res["n_watch_common"])
for fn in ("F05_vel_ma60", "F27_signed_er_10", "F20_deduct_vac_60", "F17_deduct_vac_10", "F02_vel_ma10"):
    print(fn, tiers[fn])
print("H1 extremes with two-sided p<0.05 (of 60):", n_sig_h1)
print({k: v for k, v in h1_ext.items() if v[1] < 0.05})
